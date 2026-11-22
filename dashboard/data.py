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
    "blocks": ["id", "alert_id", "ip", "duration_minutes", "status", "requested_at", "applied_at",
               "expires_at", "released_at", "detail"],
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
    "blocks": "SELECT id, alert_id, ip, duration_minutes, status, requested_at, applied_at, expires_at, "
              "released_at, detail FROM blocks ORDER BY id DESC LIMIT 20000",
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


def events_per_minute(events: pd.DataFrame, freq: str = "min") -> pd.DataFrame:
    """Eventos por minuto (o por `freq`) y por tipo (columnas = tipos), listo para un grafico de barras."""
    if events.empty:
        return pd.DataFrame()
    stamp = to_datetime(events["timestamp"]).dt.floor(freq)
    table = events.assign(minute=stamp).dropna(subset=["minute"])
    return table.pivot_table(index="minute", columns="event_type", values="id", aggfunc="count", fill_value=0)


def timeline_freq(events: pd.DataFrame) -> str:
    """Granularidad de la linea temporal segun el periodo cubierto: minuto (hasta 3 h), hora (hasta 3 dias) o dia."""
    if events.empty:
        return "min"
    stamps = to_datetime(events["timestamp"]).dropna()
    if stamps.empty:
        return "min"
    span = stamps.max() - stamps.min()
    if span <= timedelta(hours=3):
        return "min"
    return "h" if span <= timedelta(days=3) else "D"


def events_per_minute_long(events: pd.DataFrame, freq: str = "min") -> pd.DataFrame:
    """Los mismos recuentos en formato largo (minute, tipo, eventos), listo para un grafico con eje en UTC."""
    per_minute = events_per_minute(events, freq)
    if per_minute.empty:
        return pd.DataFrame(columns=["minute", "tipo", "eventos"])
    return per_minute.reset_index().melt(id_vars="minute", var_name="tipo", value_name="eventos")


def _first_action(actions: pd.DataFrame) -> pd.Series:
    """Hora de la primera accion de cada alerta (indice = id de la alerta)."""
    if actions.empty:
        return pd.Series(dtype="datetime64[ns, UTC]")
    return to_datetime(actions["executed_at"]).groupby(actions["alert_id"]).min()


def _seconds_between(start: pd.Series, end: pd.Series) -> pd.Series:
    joined = pd.concat([start.rename("start"), end.rename("end")], axis=1).dropna()
    return (joined["end"] - joined["start"]).dt.total_seconds().clip(lower=0)


def response_seconds(alerts: pd.DataFrame, actions: pd.DataFrame) -> pd.Series:
    """
    Por alerta: segundos desde el primer fallo de la rafaga hasta la primera accion ejecutada.
    Incluye lo que tarda el atacante y el retraso de Filebeat, y se alarga si el backend esta parado.
    """
    if alerts.empty:
        return pd.Series(dtype=float)
    return _seconds_between(to_datetime(alerts.set_index("id")["first_event_at"]), _first_action(actions))


def system_seconds(alerts: pd.DataFrame, actions: pd.DataFrame) -> pd.Series:
    """Por alerta: segundos desde que se crea la alerta hasta su primera accion (solo el orquestador)."""
    if alerts.empty:
        return pd.Series(dtype=float)
    return _seconds_between(to_datetime(alerts.set_index("id")["created_at"]), _first_action(actions))


RESPONSE_COLUMNS = ["Alerta", "Primer fallo (UTC)", "Alerta creada (UTC)", "Primera acción (UTC)",
                    "Primer fallo → acción (s)", "Alerta → acción (s)"]


def response_table(alerts: pd.DataFrame, actions: pd.DataFrame) -> pd.DataFrame:
    """Una fila por alerta con sus horas y los dos tiempos de respuesta, la mas reciente primero."""
    if alerts.empty:
        return pd.DataFrame(columns=RESPONSE_COLUMNS)
    base = alerts.set_index("id").sort_index(ascending=False)
    first_action = _first_action(actions).reindex(base.index)

    def stamp(series: pd.Series) -> pd.Series:
        return to_datetime(series).dt.strftime("%Y-%m-%d %H:%M:%S")

    table = pd.DataFrame({
        "Alerta": base.index,
        "Primer fallo (UTC)": stamp(base["first_event_at"]).to_numpy(),
        "Alerta creada (UTC)": stamp(base["created_at"]).to_numpy(),
        "Primera acción (UTC)": stamp(first_action).to_numpy(),
        "Primer fallo → acción (s)": response_seconds(alerts, actions).reindex(base.index).round(3).to_numpy(),
        "Alerta → acción (s)": system_seconds(alerts, actions).reindex(base.index).round(3).to_numpy(),
    })
    return table


def format_seconds(value: float | None) -> str:
    """Segundos legibles: milisegundos si es menos de 1 s; guion si no hay dato."""
    if value is None or pd.isna(value):
        return "—"
    if value < 1:
        return f"{value * 1000:.0f} ms"
    if value < 100:
        return f"{value:.1f} s"
    return f"{value:.0f} s"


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


BLOCK_COLUMNS = ["ip", "estado", "ejecutado", "duracion_min", "caduca", "restante_min", "alerta"]


def real_blocks(table: pd.DataFrame, now: datetime | None = None) -> pd.DataFrame:
    """
    Bloqueos reales (tabla `blocks` del backend; los aplica el agente del host con iptables).
    Estados: pending (el agente aun no lo ha aplicado), active, expired (retirado) y failed.
    """
    if table.empty:
        return pd.DataFrame(columns=BLOCK_COLUMNS)
    now = now or datetime.now(UTC)
    out = []
    for _, row in table.iterrows():
        moments = {
            name: to_datetime(pd.Series([row[name]])).iloc[0] for name in ("requested_at", "applied_at", "expires_at")
        }
        expires = moments["expires_at"]
        remaining = (expires - now).total_seconds() / 60 if pd.notna(expires) else float("nan")
        status = row["status"]
        if status == "pending":
            state = "Pendiente (esperando al agente)"
        elif status == "active":
            state = "Bloqueada" if remaining > 0 else "Caducada (pendiente de retirar)"
        elif status == "expired":
            state = "Retirada"
        elif status == "failed":
            state = "Fallido (revisar el agente)"
        else:
            state = str(status)
        started = moments["applied_at"] if pd.notna(moments["applied_at"]) else moments["requested_at"]
        out.append({
            "ip": row["ip"], "estado": state, "ejecutado": started, "duracion_min": row["duration_minutes"],
            "caduca": expires,
            "restante_min": round(max(remaining, 0), 1) if status == "active" and pd.notna(remaining) else None,
            "alerta": row["alert_id"],
        })
    return pd.DataFrame(out, columns=BLOCK_COLUMNS)


def block_table(actions: pd.DataFrame, real: pd.DataFrame, now: datetime | None = None) -> pd.DataFrame:
    """
    Todos los bloqueos en una sola tabla: los reales (tabla `blocks`) y las acciones block_ip que
    no llegaron a bloquear (simuladas, omitidas por IP protegida o fallidas). Las acciones 'done' se
    descartan porque solo significan "peticion registrada": su estado real esta en la tabla `blocks`.
    """
    pending_actions = actions[actions["status"] != "done"] if not actions.empty else actions
    rows = real_blocks(real, now).to_dict("records") + blocks(pending_actions, now).to_dict("records")
    table = pd.DataFrame(rows, columns=BLOCK_COLUMNS)
    if table.empty:
        return table
    return table.sort_values("ejecutado", ascending=False, na_position="last").reset_index(drop=True)


# ---------------------------------------------------------------- presentacion (iconos y tablas legibles)

SEVERITY_ORDER = ["info", "low", "medium", "high", "critical"]
SEVERITY_ICONS = {"info": "⚪", "low": "🔵", "medium": "🟡", "high": "🟠", "critical": "🔴"}
STATUS_ICONS = {"done": "✅", "simulated": "🧪", "skipped": "⏭️", "failed": "❌"}


def severity_counts(alerts: pd.DataFrame) -> dict[str, int]:
    """Alertas por severidad, con las cinco severidades siempre presentes (en orden de menor a mayor)."""
    counts = alerts["severity"].value_counts().to_dict() if not alerts.empty else {}
    return {name: int(counts.get(name, 0)) for name in SEVERITY_ORDER}


def alerts_by_rule(alerts: pd.DataFrame) -> pd.DataFrame:
    """Numero de alertas por regla y severidad (columnas: regla, severidad, alertas), mas frecuentes primero."""
    if alerts.empty:
        return pd.DataFrame(columns=["regla", "severidad", "alertas"])
    grouped = alerts.groupby(["rule", "severity"]).size().reset_index(name="alertas")
    grouped.columns = ["regla", "severidad", "alertas"]
    return grouped.sort_values(["alertas", "regla"], ascending=[False, True]).reset_index(drop=True)


def _usernames(value: object) -> str:
    try:
        names = json.loads(value)
    except (TypeError, ValueError):
        return "" if value is None else str(value)
    return ", ".join(str(n) for n in names) if isinstance(names, list) else str(value)


def alert_table(alerts: pd.DataFrame) -> pd.DataFrame:
    """Alertas listas para leer: severidad con icono, origen 'local' destacado, usuarios sin JSON."""
    columns = ["Alerta", "Creada (UTC)", "Severidad", "Regla", "Origen", "Eventos", "Usuarios"]
    if alerts.empty:
        return pd.DataFrame(columns=columns)
    base = alerts.sort_values("id", ascending=False)
    return pd.DataFrame({
        "Alerta": base["id"].to_numpy(),
        "Creada (UTC)": to_datetime(base["created_at"]).dt.strftime("%Y-%m-%d %H:%M:%S").to_numpy(),
        "Severidad": [f"{SEVERITY_ICONS.get(s, '❔')} {s}" for s in base["severity"]],
        "Regla": base["rule"].to_numpy(),
        "Origen": ["🖥️ local" if ip == "local" else ip for ip in base["source_ip"]],
        "Eventos": base["event_count"].to_numpy(),
        "Usuarios": [_usernames(u) for u in base["usernames"]],
    })


def action_table(actions: pd.DataFrame) -> pd.DataFrame:
    """Acciones de los playbooks con un icono delante del estado."""
    if actions.empty:
        return actions
    shown = actions.copy()
    shown["status"] = [f"{STATUS_ICONS.get(s, '❔')} {s}" for s in shown["status"]]
    # El texto largo de `params` va al final para que el estado y la hora se vean sin desplazarse.
    first = [c for c in ("id", "alert_id", "playbook", "action_type", "status", "executed_at", "detail") if c in shown]
    return shown[first + [c for c in shown.columns if c not in first]]
