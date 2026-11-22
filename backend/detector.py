"""
Motor de deteccion (Fase 3): fuerza bruta SSH y reglas de privilegios por evento.

Regla `ssh_brute_force`: se genera una alerta cuando una misma IP acumula
THRESHOLD intentos fallidos (ssh_failed_login) dentro de una ventana de
WINDOW segundos. Por defecto, 5 fallos en 60 segundos (ambos valores se pueden
cambiar con las variables de entorno BRUTE_FORCE_THRESHOLD y
BRUTE_FORCE_WINDOW_SECONDS).

Decisiones de diseno:
  - Solo cuenta ssh_failed_login: es un evento por intento fallido. ssh_invalid_user
    se escribe ademas del primer 'Failed password' de un usuario inexistente, asi que
    contarlo duplicaria ese intento.
  - La ventana se mide con la hora de los eventos (la del log), no con el reloj
    del servidor: el resultado es el mismo si los eventos llegan con retraso o
    se reprocesan.
  - La ventana incluye ambos extremos: 5 fallos separados exactamente 60 s cuentan.
  - Un ataque sostenido genera UNA alerta, que se va actualizando mientras la IP
    siga fallando dentro de la ventana; si para y vuelve mas tarde, nueva alerta.
  - Solo se cuentan eventos ya guardados en `events`, de modo que un reenvio
    duplicado (que no se guarda) no cuenta dos veces.

Reglas por evento (DEC-018): `sudo_repeated_failures` (sudo avisa de N contrasenas
incorrectas) y `su_failed` (un `su` fallido). No hay ventana ni umbral propios: una linea
del log basta para crear la alerta, y cada evento guardado crea la suya. Son eventos
locales, sin IP: la alerta usa source_ip = "local" y el usuario va en `usernames`.

Regla de correlacion `ssh_login_after_failures` (DEC-019): un login correcto (ssh_login_success)
desde una IP que acumulaba al menos LOGIN_AFTER_FAILURES_THRESHOLD fallos (ssh_failed_login)
en los LOGIN_AFTER_FAILURES_WINDOW_SECONDS anteriores. Severidad critical. Una alerta por IP y
ventana. La alerta no bloquea: la sesion ya esta abierta.
"""

import json
import logging
import os
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

log = logging.getLogger("mini-soar")

RULE_ID = "ssh_brute_force"
ALERT_SEVERITY = "high"
COUNTED_EVENT_TYPE = "ssh_failed_login"

# Reglas por evento: tipo de evento normalizado -> (regla, severidad de la alerta).
EVENT_RULES = {
    "sudo_failed_attempts": ("sudo_repeated_failures", "medium"),
    "su_failed": ("su_failed", "medium"),
}
LOCAL_SOURCE = "local"

LOGIN_RULE_ID = "ssh_login_after_failures"
LOGIN_ALERT_SEVERITY = "critical"
LOGIN_SUCCESS_EVENT_TYPE = "ssh_login_success"


def _int_env(name: str, default: int) -> int:
    """Lee un entero positivo de una variable de entorno; si no es valido, usa el valor por defecto."""
    try:
        value = int(os.getenv(name, ""))
    except ValueError:
        return default
    return value if value >= 1 else default


def threshold() -> int:
    return _int_env("BRUTE_FORCE_THRESHOLD", 5)


def window_seconds() -> int:
    return _int_env("BRUTE_FORCE_WINDOW_SECONDS", 60)


def login_failures_threshold() -> int:
    return _int_env("LOGIN_AFTER_FAILURES_THRESHOLD", 3)


def login_window_seconds() -> int:
    return _int_env("LOGIN_AFTER_FAILURES_WINDOW_SECONDS", 300)


def init_schema(conn: sqlite3.Connection) -> None:
    """Crea la tabla de alertas y el indice que usa la regla (idempotente)."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            rule TEXT NOT NULL,
            severity TEXT NOT NULL,
            source_ip TEXT NOT NULL,
            first_event_at TEXT NOT NULL,
            last_event_at TEXT NOT NULL,
            event_count INTEGER NOT NULL,
            usernames TEXT NOT NULL,
            created_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'new'
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_events_ip_type ON events(source_ip, event_type)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_alerts_rule_ip ON alerts(rule, source_ip)")


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


def evaluate(conn: sqlite3.Connection, norm: dict[str, Any]) -> int | None:
    """
    Evalua un evento normalizado YA guardado en `events` contra la regla.

    Devuelve el id de la alerta si se crea una NUEVA; devuelve None si no hay alerta
    o si solo se ha actualizado una existente. No hace commit: lo hace quien llama.
    """
    if norm["event_type"] in EVENT_RULES:
        return _alert_on_event(conn, norm)
    if norm["event_type"] == LOGIN_SUCCESS_EVENT_TYPE:
        return _alert_on_login_after_failures(conn, norm)
    if norm["event_type"] != COUNTED_EVENT_TYPE:
        return None

    ip = norm["source_ip"]
    now = _parse(norm["timestamp"])
    start = now - timedelta(seconds=window_seconds())
    limit = threshold()

    # Alerta ya abierta para esta IP: el ataque continua, se actualiza en lugar de crear otra.
    last = conn.execute(
        "SELECT id, last_event_at FROM alerts WHERE rule = ? AND source_ip = ? ORDER BY id DESC LIMIT 1",
        (RULE_ID, ip),
    ).fetchone()
    if last is not None and _parse(last[1]) >= start:
        if now > _parse(last[1]):
            conn.execute(
                "UPDATE alerts SET last_event_at = ?, event_count = event_count + 1 WHERE id = ?",
                (norm["timestamp"], last[0]),
            )
        return None

    # Prefiltro por fecha (los textos ISO de un mismo dia se ordenan bien); el recorte exacto se hace con datetime.
    rows = conn.execute(
        "SELECT timestamp, username FROM events WHERE source_ip = ? AND event_type = ? AND timestamp >= ?",
        (ip, COUNTED_EVENT_TYPE, start.date().isoformat()),
    ).fetchall()
    in_window = sorted((_parse(ts), user) for ts, user in rows if start <= _parse(ts) <= now)
    if len(in_window) < limit:
        return None

    usernames = sorted({user for _, user in in_window if user})
    cur = conn.execute(
        "INSERT INTO alerts (rule, severity, source_ip, first_event_at, last_event_at, "
        "event_count, usernames, created_at, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'new')",
        (
            RULE_ID, ALERT_SEVERITY, ip,
            in_window[0][0].isoformat(), norm["timestamp"], len(in_window),
            json.dumps(usernames, ensure_ascii=False), datetime.now(UTC).isoformat(),
        ),
    )
    log.warning("ALERTA %s: %d fallos desde %s en %d s", RULE_ID, len(in_window), ip, window_seconds())
    return cur.lastrowid


def _alert_on_login_after_failures(conn: sqlite3.Connection, norm: dict[str, Any]) -> int | None:
    """Correlacion: login correcto precedido de fallos recientes desde la misma IP."""
    ip = norm["source_ip"]
    now = _parse(norm["timestamp"])
    start = now - timedelta(seconds=login_window_seconds())

    # Ya avisado para esta IP dentro de la ventana: no se repite.
    last = conn.execute(
        "SELECT last_event_at FROM alerts WHERE rule = ? AND source_ip = ? ORDER BY id DESC LIMIT 1",
        (LOGIN_RULE_ID, ip),
    ).fetchone()
    if last is not None and _parse(last[0]) >= start:
        return None

    rows = conn.execute(
        "SELECT timestamp FROM events WHERE source_ip = ? AND event_type = ? AND timestamp >= ?",
        (ip, COUNTED_EVENT_TYPE, start.date().isoformat()),
    ).fetchall()
    failures = sorted(_parse(ts) for (ts,) in rows if start <= _parse(ts) <= now)
    if len(failures) < login_failures_threshold():
        return None

    usernames = [norm["username"]] if norm.get("username") else []
    cur = conn.execute(
        "INSERT INTO alerts (rule, severity, source_ip, first_event_at, last_event_at, "
        "event_count, usernames, created_at, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'new')",
        (
            LOGIN_RULE_ID, LOGIN_ALERT_SEVERITY, ip, failures[0].isoformat(), norm["timestamp"],
            len(failures), json.dumps(usernames, ensure_ascii=False), datetime.now(UTC).isoformat(),
        ),
    )
    log.warning("ALERTA %s: login correcto de %s tras %d fallos desde %s", LOGIN_RULE_ID,
                norm.get("username"), len(failures), ip)
    return cur.lastrowid


def _alert_on_event(conn: sqlite3.Connection, norm: dict[str, Any]) -> int:
    """Regla por evento: crea una alerta por cada evento local de privilegios guardado."""
    rule, severity = EVENT_RULES[norm["event_type"]]
    usernames = [norm["username"]] if norm.get("username") else []
    cur = conn.execute(
        "INSERT INTO alerts (rule, severity, source_ip, first_event_at, last_event_at, "
        "event_count, usernames, created_at, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'new')",
        (
            rule, severity, LOCAL_SOURCE, norm["timestamp"], norm["timestamp"],
            int(norm.get("attempts", 1)), json.dumps(usernames, ensure_ascii=False), datetime.now(UTC).isoformat(),
        ),
    )
    log.warning("ALERTA %s: usuario %s (%s)", rule, norm.get("username"), norm["event_type"])
    return cur.lastrowid
