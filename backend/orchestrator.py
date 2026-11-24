"""
Motor de orquestacion (Fase 4): alerta -> playbook -> acciones.

Cuando el detector crea una alerta, el motor carga los playbooks YAML de la carpeta
PLAYBOOKS_DIR (por defecto ./playbooks), busca los que encajan con la alerta y ejecuta
sus acciones en orden. Cada accion queda registrada en la tabla `action_log`, con el
playbook que la origino.

Formato de un playbook:

    name: block_ssh_bruteforce
    description: texto libre (opcional)
    trigger:
      rule: ssh_brute_force        # regla que dispara el playbook; "*" = cualquiera
    conditions:                    # opcional
      min_severity: high           # info < low < medium < high < critical
      min_event_count: 5
    actions:
      - type: block_ip
        ip: "{{ alert.source_ip }}"
        duration_minutes: 60

Decisiones de seguridad (ver DEC-013):
  - Lista cerrada de acciones (ACTIONS) y de parametros por accion: un playbook con una
    accion o un parametro desconocido se rechaza entero al cargarlo.
  - Nada de lo que viene de un log se interpreta como instruccion: las plantillas solo
    sustituyen campos de la alerta (ALERT_FIELDS), sin evaluar expresiones ni lanzar comandos.
  - YAML con yaml.safe_load y tamano maximo por fichero.
  - block_ip valida la IP y nunca actua sobre direcciones de loopback, sin especificar,
    multicast o de enlace local, ni sobre las de NEVER_BLOCK_IPS (lista separada por comas).
  - block_ip es SIMULADA salvo con BLOCK_MODE=agent: entonces registra el bloqueo (tabla
    `blocks`) y lo aplica el agente del host con iptables (Fase 5, DEC-016). notify_telegram
    envia el mensaje de verdad si hay TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID; si no, es simulada.
"""

import ipaddress
import json
import logging
import os
import re
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

import blocks

log = logging.getLogger("mini-soar")

SEVERITIES = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}
ALERT_FIELDS = {
    "id", "rule", "severity", "source_ip", "first_event_at", "last_event_at", "event_count", "usernames",
}
PLACEHOLDER_RE = re.compile(r"\{\{\s*alert\.([a-z_]+)\s*\}\}")
NAME_RE = re.compile(r"^[a-z0-9_]{1,64}$")
MAX_FILE_BYTES = 64 * 1024
MAX_ACTIONS = 20


class PlaybookError(ValueError):
    """Un playbook no cumple el formato."""


# ----------------------------------------------------------------------------
# Acciones. Cada una devuelve (estado, detalle); estados: done, simulated, skipped.
# Una excepcion se registra como 'failed'.
# ----------------------------------------------------------------------------

def _never_block() -> set[str]:
    raw = os.getenv("NEVER_BLOCK_IPS", "")
    return {part.strip() for part in raw.split(",") if part.strip()}


def _record_incident(conn: sqlite3.Connection, alert: dict[str, Any], playbook: str,
                     params: dict[str, Any]) -> tuple[str, str]:
    summary = params.get("summary") or (
        f"{alert['rule']} desde {alert['source_ip']} ({alert['event_count']} eventos)"
    )
    conn.execute(
        "INSERT INTO incidents (alert_id, playbook, summary, created_at) VALUES (?, ?, ?, ?)",
        (alert["id"], playbook, str(summary)[:500], datetime.now(UTC).isoformat()),
    )
    return "done", "incidente registrado"


def _block_ip(conn: sqlite3.Connection, alert: dict[str, Any], playbook: str,
              params: dict[str, Any]) -> tuple[str, str]:
    ip = ipaddress.ip_address(str(params["ip"]).strip())  # ValueError si no es una IP valida
    minutes = params.get("duration_minutes", 60)
    if not isinstance(minutes, int) or not 1 <= minutes <= 10080:
        raise ValueError("duration_minutes debe ser un entero entre 1 y 10080")
    if ip.is_loopback or ip.is_unspecified or ip.is_multicast or ip.is_link_local or str(ip) in _never_block():
        return "skipped", f"IP protegida, no se bloquea: {ip}"
    if os.getenv("BLOCK_MODE", "simulated") == "agent":
        # Bloqueo real: se registra y lo aplica el agente del host (ver blocks.py y DEC-016).
        return blocks.request_block(conn, alert.get("id"), str(ip), minutes)
    return "simulated", f"se bloquearia {ip} durante {minutes} min (BLOCK_MODE=agent activa el bloqueo real)"


TELEGRAM_TIMEOUT = 3  # segundos; la accion corre dentro de /ingest, no puede bloquearlo mucho


def _send_telegram(token: str, chat_id: str, text: str) -> None:
    """Envia un mensaje de texto plano (sin parse_mode: lo que venga del log no se interpreta)."""
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode()
    try:
        # B310 (esquemas de urlopen): falso positivo; la URL empieza siempre por el literal https://api.telegram.org/
        with urllib.request.urlopen(url, data=data, timeout=TELEGRAM_TIMEOUT) as resp:  # nosec B310
            if resp.status != 200:
                raise RuntimeError(f"Telegram respondio HTTP {resp.status}")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Telegram rechazo el mensaje: HTTP {exc.code}") from None  # sin URL: lleva el token
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"no se pudo contactar con Telegram: {type(exc).__name__}") from None


def _notify_telegram(conn: sqlite3.Connection, alert: dict[str, Any], playbook: str,
                     params: dict[str, Any]) -> tuple[str, str]:
    message = str(params["message"])[:500]
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        return "simulated", f"se enviaria a Telegram: {message} (sin TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID)"
    _send_telegram(token, chat_id, message)
    return "done", f"enviado a Telegram: {message}"


ACTIONS: dict[str, Callable[..., tuple[str, str]]] = {
    "record_incident": _record_incident,
    "block_ip": _block_ip,
    "notify_telegram": _notify_telegram,
}
ACTION_PARAMS: dict[str, dict[str, set[str]]] = {
    "record_incident": {"required": set(), "optional": {"summary"}},
    "block_ip": {"required": {"ip"}, "optional": {"duration_minutes"}},
    "notify_telegram": {"required": {"message"}, "optional": set()},
}


# ----------------------------------------------------------------------------
# Esquema de la base de datos
# ----------------------------------------------------------------------------

def init_schema(conn: sqlite3.Connection) -> None:
    """Crea las tablas de incidentes y de acciones ejecutadas (idempotente)."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS incidents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            alert_id INTEGER NOT NULL,
            playbook TEXT NOT NULL,
            summary TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS action_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            alert_id INTEGER NOT NULL,
            playbook TEXT NOT NULL,
            action_type TEXT NOT NULL,
            params TEXT NOT NULL,
            status TEXT NOT NULL,
            detail TEXT NOT NULL,
            executed_at TEXT NOT NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_action_log_alert ON action_log(alert_id, playbook)")


# ----------------------------------------------------------------------------
# Carga y validacion de playbooks
# ----------------------------------------------------------------------------

def playbooks_dir() -> Path:
    return Path(os.getenv("PLAYBOOKS_DIR", "./playbooks"))


def _check_templates(value: Any, where: str) -> None:
    if isinstance(value, str):
        for field in PLACEHOLDER_RE.findall(value):
            if field not in ALERT_FIELDS:
                raise PlaybookError(f"{where}: campo de alerta desconocido '{field}'")
        if "{{" in PLACEHOLDER_RE.sub("", value):
            raise PlaybookError(f"{where}: plantilla no valida (solo se admite {{{{ alert.campo }}}})")


def validate(doc: Any) -> dict[str, Any]:
    """Valida un playbook ya leido del YAML y lo devuelve normalizado. Lanza PlaybookError."""
    if not isinstance(doc, dict):
        raise PlaybookError("el fichero debe contener un diccionario")
    unknown = set(doc) - {"name", "description", "trigger", "conditions", "actions"}
    if unknown:
        raise PlaybookError(f"claves desconocidas: {sorted(unknown)}")

    name = doc.get("name")
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise PlaybookError("name es obligatorio y solo admite minusculas, digitos y '_' (maximo 64)")

    trigger = doc.get("trigger")
    if not isinstance(trigger, dict) or set(trigger) != {"rule"} or not isinstance(trigger["rule"], str):
        raise PlaybookError("trigger debe ser {rule: <texto>}")

    conditions = doc.get("conditions") or {}
    if not isinstance(conditions, dict) or set(conditions) - {"min_severity", "min_event_count"}:
        raise PlaybookError("conditions solo admite min_severity y min_event_count")
    if "min_severity" in conditions and conditions["min_severity"] not in SEVERITIES:
        raise PlaybookError(f"min_severity debe ser uno de {sorted(SEVERITIES, key=SEVERITIES.get)}")
    count = conditions.get("min_event_count", 1)
    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        raise PlaybookError("min_event_count debe ser un entero >= 1")

    actions = doc.get("actions")
    if not isinstance(actions, list) or not 1 <= len(actions) <= MAX_ACTIONS:
        raise PlaybookError(f"actions debe ser una lista de 1 a {MAX_ACTIONS} acciones")
    clean_actions = []
    for i, action in enumerate(actions, 1):
        where = f"accion {i}"
        if not isinstance(action, dict) or not isinstance(action.get("type"), str):
            raise PlaybookError(f"{where}: debe ser un diccionario con 'type'")
        kind = action["type"]
        if kind not in ACTIONS:
            raise PlaybookError(f"{where}: accion desconocida '{kind}' (permitidas: {sorted(ACTIONS)})")
        params = {k: v for k, v in action.items() if k != "type"}
        spec = ACTION_PARAMS[kind]
        if set(params) - spec["required"] - spec["optional"]:
            raise PlaybookError(f"{where}: parametros no permitidos para {kind}: "
                                f"{sorted(set(params) - spec['required'] - spec['optional'])}")
        if spec["required"] - set(params):
            raise PlaybookError(f"{where}: faltan parametros de {kind}: {sorted(spec['required'] - set(params))}")
        for key, value in params.items():
            if isinstance(value, bool) or not isinstance(value, (str, int)):
                raise PlaybookError(f"{where}: el parametro {key} debe ser texto o entero")
            _check_templates(value, f"{where}, {key}")
        clean_actions.append({"type": kind, "params": params})

    return {
        "name": name,
        "description": str(doc.get("description", "")),
        "rule": trigger["rule"],
        "min_severity": conditions.get("min_severity"),
        "min_event_count": count,
        "actions": clean_actions,
    }


def load_playbooks(directory: Path | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    """
    Lee todos los .yml/.yaml de la carpeta. Devuelve (playbooks validos, errores).
    Un playbook roto no impide cargar los demas ni hace fallar al sistema.
    """
    directory = directory or playbooks_dir()
    playbooks: list[dict[str, Any]] = []
    errors: list[str] = []
    if not directory.is_dir():
        return playbooks, [f"no existe la carpeta de playbooks: {directory}"]
    seen: set[str] = set()
    for path in sorted([*directory.glob("*.yml"), *directory.glob("*.yaml")]):
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                raise PlaybookError(f"fichero demasiado grande (maximo {MAX_FILE_BYTES} bytes)")
            playbook = validate(yaml.safe_load(path.read_text(encoding="utf-8")))
            if playbook["name"] in seen:
                raise PlaybookError(f"nombre repetido: {playbook['name']}")
            seen.add(playbook["name"])
            playbooks.append(playbook)
        except (PlaybookError, yaml.YAMLError, OSError, UnicodeDecodeError) as exc:
            errors.append(f"{path.name}: {exc}")
    return playbooks, errors


# ----------------------------------------------------------------------------
# Ejecucion
# ----------------------------------------------------------------------------

def matches(playbook: dict[str, Any], alert: dict[str, Any]) -> bool:
    if playbook["rule"] not in ("*", alert["rule"]):
        return False
    if playbook["min_severity"] is not None and SEVERITIES.get(alert["severity"], -1) < SEVERITIES[playbook["min_severity"]]:
        return False
    return alert["event_count"] >= playbook["min_event_count"]


def render(value: Any, alert: dict[str, Any]) -> Any:
    """Sustituye {{ alert.campo }} por el valor de la alerta; no evalua nada mas."""
    if not isinstance(value, str):
        return value

    def replace(match: re.Match) -> str:
        field = alert[match.group(1)]
        return ", ".join(field) if isinstance(field, list) else str(field)

    return PLACEHOLDER_RE.sub(replace, value)


def _load_alert(conn: sqlite3.Connection, alert_id: int) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT id, rule, severity, source_ip, first_event_at, last_event_at, event_count, usernames "
        "FROM alerts WHERE id = ?", (alert_id,),
    ).fetchone()
    if row is None:
        return None
    alert = dict(zip(("id", "rule", "severity", "source_ip", "first_event_at", "last_event_at",
                      "event_count", "usernames"), row, strict=True))
    try:
        alert["usernames"] = json.loads(alert["usernames"])
    except ValueError:
        alert["usernames"] = []
    return alert


def run(conn: sqlite3.Connection, alert_id: int) -> list[dict[str, Any]]:
    """
    Ejecuta los playbooks que encajan con la alerta. Devuelve un resumen de lo ejecutado.
    No hace commit (lo hace quien llama). Un playbook ya ejecutado para esta alerta no se repite.
    Si una accion falla, se registra como 'failed' y se continua con las siguientes.
    """
    alert = _load_alert(conn, alert_id)
    if alert is None:
        return []
    playbooks, errors = load_playbooks()
    for error in errors:
        log.error("Playbook no valido: %s", error)

    results = []
    for playbook in playbooks:
        if not matches(playbook, alert):
            continue
        if conn.execute("SELECT 1 FROM action_log WHERE alert_id = ? AND playbook = ? LIMIT 1",
                        (alert_id, playbook["name"])).fetchone():
            continue
        for action in playbook["actions"]:
            params = {k: render(v, alert) for k, v in action["params"].items()}
            try:
                status, detail = ACTIONS[action["type"]](conn, alert, playbook["name"], params)
            except Exception as exc:
                log.exception("Fallo la accion %s del playbook %s", action["type"], playbook["name"])
                status, detail = "failed", f"{type(exc).__name__}: {exc}"[:300]
            conn.execute(
                "INSERT INTO action_log (alert_id, playbook, action_type, params, status, detail, executed_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (alert_id, playbook["name"], action["type"], json.dumps(params, ensure_ascii=False),
                 status, detail, datetime.now(UTC).isoformat()),
            )
            results.append({"playbook": playbook["name"], "action": action["type"], "status": status})
    return results
