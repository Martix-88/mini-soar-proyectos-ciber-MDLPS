"""
Mini-SOAR backend: punto de entrada de la API.

Flujo actual (Fases 1-2):
  /ingest recibe el evento de Filebeat (via ingest/forwarder.py)
    -> lo guarda en bruto en raw_events (registro de auditoria, idempotente)
    -> lo normaliza (normalizer.py) y, si es un evento SSH de interes, lo guarda en events

    -> el motor de deteccion (detector.py, Fase 3) evalua el evento normalizado y puede crear una alerta
    -> si se crea una alerta, el motor de orquestacion (orchestrator.py, Fase 4) ejecuta sus playbooks

Pendiente en fases posteriores:
  - Fase 5: Telegram real (el bloqueo real de IP ya existe: ver blocks.py y /agent/blocks)
"""

import hashlib
import hmac
import json
import logging
import os
import sqlite3
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

import blocks
import detector
import orchestrator
from normalizer import normalize

log = logging.getLogger("mini-soar")

# La base de datos puede venir de una version anterior del esquema: init_db() anade
# lo que falte (SQLite no permite anadir UNIQUE con ALTER, por eso hay un indice aparte).
_TABLE_INFO = {
    "events": "PRAGMA table_info(events)",
    "raw_events": "PRAGMA table_info(raw_events)",
}
_MIGRATIONS = [
    ("events", "username", "ALTER TABLE events ADD COLUMN username TEXT"),
    ("events", "port", "ALTER TABLE events ADD COLUMN port INTEGER"),
    ("events", "host", "ALTER TABLE events ADD COLUMN host TEXT"),
    ("events", "raw_event_id", "ALTER TABLE events ADD COLUMN raw_event_id INTEGER"),
    ("raw_events", "processed",
     "ALTER TABLE raw_events ADD COLUMN processed INTEGER NOT NULL DEFAULT 0"),
]


def get_db_path() -> str:
    return os.getenv("DATABASE_PATH", "./db/soar.db")


def get_connection() -> sqlite3.Connection:
    return sqlite3.connect(get_db_path(), timeout=10)


def _insert_event(conn: sqlite3.Connection, norm: dict[str, Any], message: str, raw_event_id: int) -> bool:
    """Guarda el evento normalizado y lo pasa al motor de deteccion. Devuelve True si se ha guardado."""
    # INSERT OR IGNORE + indice unico en raw_event_id: un evento en bruto genera como mucho un evento normalizado.
    cur = conn.execute(
        "INSERT OR IGNORE INTO events "
        "(timestamp, source_ip, event_type, severity, raw_data, username, port, host, raw_event_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            norm["timestamp"], norm["source_ip"], norm["event_type"], norm["severity"],
            message, norm["username"], norm["port"], norm["host"], raw_event_id,
        ),
    )
    inserted = cur.rowcount == 1
    if inserted:
        # Un fallo del motor de deteccion NUNCA debe perder el evento ni hacer fallar la peticion.
        alert_id = None
        try:
            alert_id = detector.evaluate(conn, norm)
        except Exception:
            log.exception("Error en el motor de deteccion; el evento se conserva sin evaluar")
        if alert_id is not None:
            try:
                orchestrator.run(conn, alert_id)
            except Exception:
                log.exception("Error en el motor de orquestacion; la alerta %s se conserva", alert_id)
    return inserted


def backfill(conn: sqlite3.Connection) -> int:
    """Normaliza los raw_events pendientes (processed = 0). Devuelve cuantos procesa."""
    rows = conn.execute("SELECT id, raw_data FROM raw_events WHERE processed = 0 ORDER BY id").fetchall()
    done = 0
    for raw_id, raw in rows:
        try:
            event = json.loads(raw)
        except ValueError:  # JSON corrupto: no tiene arreglo, se marca como procesado
            event = None
        try:
            norm = normalize(event) if isinstance(event, dict) else None
        except Exception:
            log.exception("No se pudo normalizar el raw_event %s; se reintentara al reiniciar", raw_id)
            continue
        if norm is not None:
            _insert_event(conn, norm, event["message"], raw_id)
        conn.execute("UPDATE raw_events SET processed = 1 WHERE id = ?", (raw_id,))
        done += 1
    conn.commit()
    return done


def init_db() -> None:
    """Crea o actualiza las tablas y normaliza lo que quedara pendiente."""
    os.makedirs(os.path.dirname(os.path.abspath(get_db_path())), exist_ok=True)
    conn = get_connection()
    try:
        # Eventos normalizados (los que consume el motor de deteccion).
        conn.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT,
                source_ip TEXT,
                event_type TEXT,
                severity TEXT,
                raw_data TEXT,
                username TEXT,
                port INTEGER,
                host TEXT,
                raw_event_id INTEGER
            )
        """)
        # Eventos tal y como llegan de Filebeat (registro de auditoria).
        # event_key UNIQUE hace /ingest idempotente: reenviar un evento no lo duplica.
        # processed = 0 indica que aun no se ha intentado normalizar.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS raw_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_key TEXT NOT NULL UNIQUE,
                received_at TEXT NOT NULL,
                raw_data TEXT NOT NULL,
                processed INTEGER NOT NULL DEFAULT 0
            )
        """)
        for table, column, ddl in _MIGRATIONS:
            existing = {row[1] for row in conn.execute(_TABLE_INFO[table])}
            if column not in existing:
                conn.execute(ddl)
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_events_raw_event_id ON events(raw_event_id)")
        detector.init_schema(conn)  # tabla alerts (Fase 3)
        orchestrator.init_schema(conn)  # tablas incidents y action_log (Fase 4)
        blocks.init_schema(conn)  # tabla blocks (Fase 5)
        conn.commit()
        pending = backfill(conn)
        if pending:
            log.info("Normalizados %d eventos que estaban pendientes", pending)
    finally:
        conn.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Mini-SOAR Backend", lifespan=lifespan)


def event_key(event: dict[str, Any]) -> str:
    """
    Clave unica de un evento de Filebeat.

    Normal: huella del fichero + desplazamiento (offset) de la linea, que es unico
    por linea. Si el evento no trae esos campos (u otra estructura), se usa un hash
    del JSON con las claves ordenadas, para no depender del orden en que lleguen.
    """
    log_info = event.get("log")
    if isinstance(log_info, dict):
        file_info = log_info.get("file")
        fingerprint = file_info.get("fingerprint") if isinstance(file_info, dict) else None
        offset = log_info.get("offset")
        if isinstance(fingerprint, str) and fingerprint and isinstance(offset, int):
            return f"{fingerprint}:{offset}"
    canonical = json.dumps(event, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@app.get("/health")
def health():
    """Comprobacion rapida de que el backend esta vivo."""
    return {"status": "ok"}


@app.post("/ingest")
def ingest(event: dict[str, Any]):
    """
    Recibe un evento de Filebeat (un objeto JSON), lo guarda en bruto y lo normaliza.

    Devuelve stored=false si ya lo habia recibido (duplicado) y normalized=true si
    ha generado un evento normalizado. Un fallo del normalizador NUNCA hace fallar la
    peticion (el reenviador reintentaria sin fin): el evento queda en bruto con
    processed=0 y se normaliza al reiniciar.
    """
    try:
        norm = normalize(event)
        processed = 1
    except Exception:
        log.exception("Error normalizando un evento; se guarda en bruto")
        norm = None
        processed = 0
    raw = json.dumps(event, separators=(",", ":"), ensure_ascii=False)
    conn = get_connection()
    try:
        cur = conn.execute(
            "INSERT OR IGNORE INTO raw_events (event_key, received_at, raw_data, processed) "
            "VALUES (?, ?, ?, ?)",
            (event_key(event), datetime.now(UTC).isoformat(), raw, processed),
        )
        stored = cur.rowcount == 1
        normalized = False
        if stored and norm is not None:
            _insert_event(conn, norm, event["message"], cur.lastrowid)
            normalized = True
        conn.commit()  # raw_events y events en la misma transaccion
    finally:
        conn.close()
    return {"received": True, "stored": stored, "normalized": normalized}


# ----------------------------------------------------------------------------
# API del agente de bloqueo (Fase 5). El agente corre en el host, aplica iptables y
# avisa del resultado. Si AGENT_TOKEN esta definido, exige la cabecera X-Agent-Token.
# ----------------------------------------------------------------------------

class BlockUpdate(BaseModel):
    status: str
    detail: str | None = None


def _check_agent_token(token: str | None) -> None:
    expected = os.getenv("AGENT_TOKEN", "")
    if expected and not hmac.compare_digest(expected, token or ""):
        raise HTTPException(status_code=401, detail="token de agente invalido")


def _notify_block(info: dict[str, Any], status: str, detail: str | None) -> None:
    """Avisa por Telegram de un cambio de estado del bloqueo. Nunca lanza excepciones."""
    token, chat_id = os.getenv("TELEGRAM_BOT_TOKEN", ""), os.getenv("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        return
    try:
        orchestrator._send_telegram(token, chat_id, blocks.telegram_text(info, status, detail))
    except Exception:  # el mensaje de _send_telegram nunca incluye el token
        log.exception("No se pudo avisar por Telegram del bloqueo %s", info.get("id"))


@app.get("/agent/blocks")
def agent_list_blocks(x_agent_token: str | None = Header(default=None)):
    """Bloqueos pendientes y activos, para que el agente los aplique o retire."""
    _check_agent_token(x_agent_token)
    conn = get_connection()
    try:
        return {"blocks": blocks.list_open(conn)}
    finally:
        conn.close()


@app.post("/agent/blocks/{block_id}")
def agent_update_block(block_id: int, update: BlockUpdate, x_agent_token: str | None = Header(default=None)):
    """El agente comunica el resultado: active, expired o failed."""
    _check_agent_token(x_agent_token)
    conn = get_connection()
    try:
        try:
            blocks.transition(conn, block_id, update.status, update.detail)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        conn.commit()
        info = blocks.get(conn, block_id)
    finally:
        conn.close()
    _notify_block(info, update.status, update.detail)  # despues de guardar: un fallo aqui no deshace nada
    return {"ok": True}
