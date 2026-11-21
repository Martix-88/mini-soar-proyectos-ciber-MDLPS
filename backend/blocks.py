"""
Bloqueos de IP (Fase 5): el backend registra y valida; el agente del host aplica.

Un contenedor Docker en WSL2 no ve el firewall de la distro Ubuntu (comprobado el 21/11/2026),
asi que el backend NO ejecuta iptables. Registra la peticion en la tabla `blocks` y un agente
que corre en el host (agent/blocker.py) la lee por HTTP, la aplica con iptables y comunica el
resultado. Ver DEC-016.

Ciclo de vida de un bloqueo:
    pending -> active -> expired       (caso normal: el agente lo aplica y luego lo retira)
    pending -> failed                  (el agente no pudo aplicarlo)
    active  -> failed                  (el agente no pudo retirarlo: hay que revisarlo a mano)
"""

import ipaddress
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

MIN_MINUTES = 1
MAX_MINUTES = 10080
TRANSITIONS = {"pending": {"active", "failed"}, "active": {"expired", "failed"}}


def now() -> datetime:
    return datetime.now(UTC)


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS blocks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            alert_id INTEGER,
            ip TEXT NOT NULL,
            duration_minutes INTEGER NOT NULL,
            status TEXT NOT NULL,
            requested_at TEXT NOT NULL,
            applied_at TEXT,
            expires_at TEXT,
            released_at TEXT,
            detail TEXT
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_blocks_status ON blocks(status)")


def request_block(conn: sqlite3.Connection, alert_id: int | None, ip: str, minutes: int) -> tuple[str, str]:
    """Registra una peticion de bloqueo. Devuelve (estado, detalle) para action_log."""
    address = str(ipaddress.ip_address(ip))  # normaliza y valida
    if not isinstance(minutes, int) or not MIN_MINUTES <= minutes <= MAX_MINUTES:
        raise ValueError(f"duration_minutes debe ser un entero entre {MIN_MINUTES} y {MAX_MINUTES}")
    existing = conn.execute(
        "SELECT id FROM blocks WHERE ip = ? AND status IN ('pending', 'active')", (address,)
    ).fetchone()
    if existing:
        return "skipped", f"{address} ya tiene un bloqueo en curso (id {existing[0]})"
    cur = conn.execute(
        "INSERT INTO blocks (alert_id, ip, duration_minutes, status, requested_at) VALUES (?, ?, ?, 'pending', ?)",
        (alert_id, address, minutes, now().isoformat()),
    )
    return "done", f"bloqueo {cur.lastrowid} solicitado para {address} durante {minutes} min; lo aplica el agente"


def list_open(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Bloqueos que el agente debe conocer: pendientes y activos."""
    rows = conn.execute(
        "SELECT id, ip, duration_minutes, status, applied_at, expires_at FROM blocks "
        "WHERE status IN ('pending', 'active') ORDER BY id"
    ).fetchall()
    keys = ("id", "ip", "duration_minutes", "status", "applied_at", "expires_at")
    return [dict(zip(keys, row, strict=True)) for row in rows]


def transition(conn: sqlite3.Connection, block_id: int, new_status: str, detail: str | None = None) -> None:
    """Cambia el estado de un bloqueo segun TRANSITIONS. ValueError si no existe o no es valido."""
    row = conn.execute("SELECT status, duration_minutes FROM blocks WHERE id = ?", (block_id,)).fetchone()
    if row is None:
        raise LookupError(f"no existe el bloqueo {block_id}")
    status, minutes = row
    if new_status not in TRANSITIONS.get(status, set()):
        raise ValueError(f"transicion no permitida: {status} -> {new_status}")
    detail = (detail or "")[:300] or None
    moment = now()
    if new_status == "active":
        conn.execute(
            "UPDATE blocks SET status = 'active', applied_at = ?, expires_at = ?, detail = ? WHERE id = ?",
            (moment.isoformat(), (moment + timedelta(minutes=minutes)).isoformat(), detail, block_id),
        )
    elif new_status == "expired":
        conn.execute("UPDATE blocks SET status = 'expired', released_at = ?, detail = ? WHERE id = ?",
                     (moment.isoformat(), detail, block_id))
    else:
        conn.execute("UPDATE blocks SET status = 'failed', released_at = ?, detail = ? WHERE id = ?",
                     (moment.isoformat(), detail, block_id))


def get(conn: sqlite3.Connection, block_id: int) -> dict[str, Any]:
    """Un bloqueo por id (LookupError si no existe)."""
    row = conn.execute(
        "SELECT id, ip, duration_minutes, status, expires_at, alert_id FROM blocks WHERE id = ?", (block_id,)
    ).fetchone()
    if row is None:
        raise LookupError(f"no existe el bloqueo {block_id}")
    return dict(zip(("id", "ip", "duration_minutes", "status", "expires_at", "alert_id"), row, strict=True))


def telegram_text(block: dict[str, Any], status: str, detail: str | None = None) -> str:
    """Mensaje de Telegram para un cambio de estado (texto plano). Solo dice lo que ya ha ocurrido."""
    ip, minutes = block["ip"], block["duration_minutes"]
    if status == "active":
        try:
            until = datetime.fromisoformat(block["expires_at"]).strftime("%H:%M")
        except (TypeError, ValueError):
            until = "?"
        return f"🔒 Bloqueo aplicado\n🌐 {ip}\n⏳ {minutes} min (hasta las {until} UTC)\n🛡️ Soarcito la tiene vigilada."
    if status == "expired":
        return f"🔓 Bloqueo retirado\n🌐 {ip}\n✅ Ya puede volver a conectar. Portaos bien, ¿eh?"
    return f"⚠️ Fallo con el bloqueo de {ip}\n🔧 {(detail or 'sin detalle')[:200]}\n👀 Revisa el agente y el firewall."
