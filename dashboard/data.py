"""
Capa de datos del dashboard (Fase 6).

Lee la base de datos SQLite del backend en MODO SOLO LECTURA (SQLite rechaza cualquier
escritura) y devuelve DataFrames de pandas. Si la base de datos o una tabla todavia no
existen (el backend aun no ha recibido eventos) se devuelven tablas vacias con las
columnas esperadas, para que la interfaz no falle.

Todas las horas estan en UTC, tal y como las guarda el backend.
"""

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd

COLUMNS = {
    "events": ["id", "timestamp", "source_ip", "event_type", "severity", "username", "port"],
    "alerts": ["id", "rule", "severity", "source_ip", "first_event_at", "last_event_at",
               "event_count", "usernames", "created_at", "status"],
    "action_log": ["id", "alert_id", "playbook", "action_type", "params", "status", "detail", "executed_at"],
    "incidents": ["id", "alert_id", "playbook", "summary", "created_at"],
}
MAX_ROWS = 20000
# Consultas fijas (sin texto dinamico): las filas mas recientes de cada tabla.
QUERIES = {
    "events": "SELECT id, timestamp, source_ip, event_type, severity, username, port "
              "FROM events ORDER BY timestamp DESC LIMIT 20000",
    "alerts": "SELECT id, rule, severity, source_ip, first_event_at, last_event_at, event_count, usernames, "
              "created_at, status FROM alerts ORDER BY id DESC LIMIT 20000",
    "action_log": "SELECT id, alert_id, playbook, action_type, params, status, detail, executed_at "
                  "FROM action_log ORDER BY id DESC LIMIT 20000",
    "incidents": "SELECT id, alert_id, playbook, summary, created_at FROM incidents ORDER BY id DESC LIMIT 20000",
}


def connect_readonly(path: str) -> sqlite3.Connection | None:
    """Abre la base de datos solo para leer; None si el fichero no existe."""
    if not Path(path).is_file():
        return None
    return sqlite3.connect(f"file:{Path(path).resolve().as_posix()}?mode=ro", uri=True, timeout=5)


def to_datetime(series: pd.Series) -> pd.Series:
    """Texto ISO 8601 -> fecha y hora en UTC (los valores no validos quedan como NaT)."""
    return pd.to_datetime(series, utc=True, format="ISO8601", errors="coerce")


def load_table(path: str, table: str) -> pd.DataFrame:
    """Las filas mas recientes de una tabla (hasta MAX_ROWS), o una tabla vacia si no se puede leer."""
    columns = COLUMNS[table]
    conn = connect_readonly(path)
    if conn is None:
        return pd.DataFrame(columns=columns)
    try:
        return pd.read_sql_query(QUERIES[table], conn)
    except (sqlite3.Error, pd.errors.DatabaseError):
        return pd.DataFrame(columns=columns)
    finally:
        conn.close()


def filter_window(df: pd.DataFrame, column: str, hours: int | None, now: datetime | None = None) -> pd.DataFrame:
    """Deja solo las filas de las ultimas `hours` horas (None = todas)."""
    if hours is None or df.empty:
        return df
    limit = (now or datetime.now(UTC)) - timedelta(hours=hours)
    return df[to_datetime(df[column]) >= limit]


def events_per_minute(events: pd.DataFrame) -> pd.DataFrame:
    """Eventos por minuto y por tipo (columnas = tipos), listo para un grafico de barras."""
    if events.empty:
        return pd.DataFrame()
    stamp = to_datetime(events["timestamp"]).dt.floor("min")
    table = events.assign(minute=stamp).dropna(subset=["minute"])
    return table.pivot_table(index="minute", columns="event_type", values="id", aggfunc="count", fill_value=0)


def response_seconds(alerts: pd.DataFrame, actions: pd.DataFrame) -> pd.Series:
    """
    Por alerta: segundos desde el primer fallo de la rafaga hasta la primera accion ejecutada.
    Incluye lo que tarda el atacante y el retraso de Filebeat, no solo el del sistema.
    """
    if alerts.empty or actions.empty:
        return pd.Series(dtype=float)
    first_action = to_datetime(actions["executed_at"]).groupby(actions["alert_id"]).min()
    start = to_datetime(alerts.set_index("id")["first_event_at"])
    joined = pd.concat([start.rename("start"), first_action.rename("action")], axis=1).dropna()
    return (joined["action"] - joined["start"]).dt.total_seconds().clip(lower=0)


def blocks(actions: pd.DataFrame, now: datetime | None = None) -> pd.DataFrame:
    """
    Acciones block_ip con su estado y el tiempo restante. En la Fase 4 el bloqueo es una
    SIMULACION (estado 'simulated'); el bloqueo real llega en la Fase 5.
    """
    columns = ["ip", "estado", "ejecutado", "duracion_min", "caduca", "restante_min", "alerta"]
    rows = actions[actions["action_type"] == "block_ip"] if not actions.empty else actions
    if rows.empty:
        return pd.DataFrame(columns=columns)
    now = now or datetime.now(UTC)
    out = []
    for _, row in rows.iterrows():
        try:
            params = json.loads(row["params"])
        except (TypeError, ValueError):
            params = {}
        started = to_datetime(pd.Series([row["executed_at"]])).iloc[0]
        minutes = params.get("duration_minutes", 60)
        minutes = minutes if isinstance(minutes, int) else 60
        expires = started + timedelta(minutes=minutes) if pd.notna(started) else pd.NaT
        remaining = (expires - now).total_seconds() / 60 if pd.notna(expires) else float("nan")
        if row["status"] == "skipped":
            state = "Omitido (IP protegida)"
        elif row["status"] == "failed":
            state = "Fallido"
        elif row["status"] == "done":
            state = "Bloqueada" if remaining > 0 else "Caducada"
        else:  # simulated
            state = "Simulado (vigente)" if remaining > 0 else "Simulado (caducado)"
        out.append({
            "ip": params.get("ip", ""), "estado": state, "ejecutado": started, "duracion_min": minutes,
            "caduca": expires, "restante_min": round(max(remaining, 0), 1) if pd.notna(remaining) else None,
            "alerta": row["alert_id"],
        })
    return pd.DataFrame(out, columns=columns)
