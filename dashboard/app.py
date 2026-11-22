"""
Mini-SOAR dashboard (Fase 6).

Muestra el estado del sistema leyendo la base de datos del backend en modo solo lectura:
resumen, linea temporal de eventos, alertas e incidentes, playbooks ejecutados y bloqueos.
Las horas se muestran en UTC. El bloqueo real lo aplica el agente del host (Fase 5); los bloqueos
simulados, omitidos o fallidos tambien se listan.
"""

import os

import pandas as pd
import streamlit as st

import charts
import data

DATABASE_PATH = os.getenv("DATABASE_PATH", "./db/soar.db")
WINDOWS = {"Última hora": 1, "Últimas 24 horas": 24, "Últimos 7 días": 168, "Todo el histórico": None}

st.set_page_config(page_title="Mini-SOAR Dashboard", page_icon="🛡️", layout="wide")

SEVERITY_COLORS = charts.SEVERITY_COLORS
CSS = """
<style>
.chip { display: inline-block; margin: 0 .5rem .5rem 0; padding: .2rem .8rem; border: 2px solid;
        border-radius: 999px; font-size: .9rem; }
</style>
"""


def is_dark() -> bool:
    """Tema oscuro de Streamlit (si la version no lo informa, se usa el claro)."""
    try:
        return st.context.theme.type == "dark"
    except (AttributeError, RuntimeError):
        return False


def severity_chips(counts: dict[str, int]) -> None:
    """Una pastilla por severidad: icono + nombre + numero, con el borde del color de la severidad."""
    chips = "".join(
        f'<span class="chip" style="border-color:{SEVERITY_COLORS[name]}">'
        f'{data.SEVERITY_ICONS[name]} {name} <b>{counts[name]}</b></span>'
        for name in data.SEVERITY_ORDER
    )
    st.markdown(CSS + chips, unsafe_allow_html=True)


@st.cache_data(ttl=5, show_spinner=False)
def cached_table(path: str, table: str) -> pd.DataFrame:
    return data.load_table(path, table)


def show(df: pd.DataFrame, empty_message: str) -> None:
    if df.empty:
        st.info(empty_message)
    else:
        st.dataframe(df, hide_index=True)


def response_block(alerts: pd.DataFrame, actions: pd.DataFrame) -> None:
    """Tiempos de respuesta: lo que tarda el sistema, el recorrido completo y el detalle por alerta."""
    system = data.system_seconds(alerts, actions)
    total = data.response_seconds(alerts, actions)
    with st.container(border=True):
        st.subheader("Tiempo de respuesta")
        a, b, c, d = st.columns(4)
        a.metric("Alerta → acción (mediana)", data.format_seconds(system.median()),
                 help="Segundos desde que se crea la alerta hasta su primera acción. Mide solo el tiempo del "
                      "orquestador; no incluye al atacante ni a Filebeat.")
        b.metric("Alerta → acción (máx.)", data.format_seconds(system.max()),
                 help="El peor caso del periodo para el mismo tiempo.")
        c.metric("Fallo → acción (mediana)", data.format_seconds(total.median()),
                 help="Segundos desde el primer fallo de la ráfaga hasta la primera acción. Incluye lo que tarda "
                      "el atacante y el retraso de Filebeat, y se alarga si el backend está parado.")
        d.metric("Fallo → acción (media)", data.format_seconds(total.mean()),
                 help="Media del mismo tiempo. Un solo valor extremo (por ejemplo, una avería) la distorsiona; "
                      "compárala con la mediana.")
        with st.expander("Ver por alerta"):
            show(data.response_table(alerts, actions), "No hay alertas en este periodo.")


def render(path: str, hours: int | None) -> None:
    events = data.filter_window(cached_table(path, "events"), "timestamp", hours)
    alerts = data.filter_window(cached_table(path, "alerts"), "created_at", hours)
    actions = data.filter_window(cached_table(path, "action_log"), "executed_at", hours)
    incidents = data.filter_window(cached_table(path, "incidents"), "created_at", hours)
    real_blocks = data.filter_window(cached_table(path, "blocks"), "requested_at", hours)

    columns = st.columns(4)
    for column, (label, value) in zip(
        columns,
        [("Eventos", len(events)), ("Alertas", len(alerts)), ("Incidentes", len(incidents)),
         ("Acciones ejecutadas", len(actions))],
        strict=True,
    ):
        with column.container(border=True):
            st.metric(label, value)
    severity_chips(data.severity_counts(alerts))
    response_block(alerts, actions)

    tab_summary, tab_timeline, tab_alerts, tab_playbooks, tab_blocks = st.tabs(
        ["Resumen", "Línea temporal", "Alertas e incidentes", "Playbooks ejecutados", "IPs bloqueadas"]
    )
    with tab_summary:
        left, right = st.columns([3, 4])
        with left:
            st.subheader("🚨 Alertas por regla")
            by_rule = data.alerts_by_rule(alerts)
            if by_rule.empty:
                st.info("No hay alertas en este periodo.")
            else:
                st.altair_chart(charts.rules_chart(by_rule))
        with right:
            st.subheader("🕒 Últimas alertas")
            show(data.alert_table(alerts).head(8), "No hay alertas en este periodo.")
    with tab_timeline:
        freq = data.timeline_freq(events)
        per_minute = data.events_per_minute_long(events, freq)
        if per_minute.empty:
            st.info("No hay eventos en este periodo.")
        else:
            unit = {"min": "minuto", "h": "hora", "D": "día"}[freq]
            st.subheader(f"📈 Eventos por {unit} y tipo")
            st.altair_chart(charts.timeline_chart(per_minute, is_dark(), freq))
        st.subheader("Últimos eventos")
        show(events.head(50), "No hay eventos en este periodo.")
    with tab_alerts:
        st.subheader("🚨 Alertas")
        show(data.alert_table(alerts), "No hay alertas en este periodo.")
        st.subheader("📁 Incidentes registrados")
        show(incidents, "No hay incidentes en este periodo.")
    with tab_playbooks:
        st.subheader("⚡ Acciones de los playbooks")
        st.caption("Estados: done = hecha · simulated = simulada (sin agente) · "
                   "skipped = omitida · failed = fallida. En block_ip, done = bloqueo solicitado al agente.")
        show(data.action_table(actions), "Ningún playbook se ha ejecutado en este periodo.")
    with tab_blocks:
        st.subheader("🔒 Bloqueos de IP")
        table = data.block_table(actions, real_blocks)
        state = table["estado"].astype(str)
        a, b, c = st.columns(3)
        a.metric("Bloqueadas ahora", int((state == "Bloqueada").sum()))
        b.metric("Retiradas", int((state == "Retirada").sum()))
        c.metric("Fallidas", int(state.str.startswith("Fallido").sum()))
        st.caption("El bloqueo real lo aplica el agente del host con iptables y se retira solo al caducar. "
                   "Omitido = IP protegida (nunca se bloquea).")
        if state.str.startswith("Simulado").any():
            st.warning("Hay bloqueos en modo simulación (sin agente): no impiden ninguna conexión.")
        show(table, "No hay bloqueos en este periodo.")


def main() -> None:
    st.title("🛡️ Mini-SOAR — Panel de control")
    st.caption("Estado del sistema a partir de la base de datos del backend (solo lectura). Horas en UTC.")

    with st.sidebar:
        st.header("Opciones")
        window = st.radio("Periodo", list(WINDOWS), index=3)
        auto = st.checkbox("Actualizar cada 10 s", value=False)
        if st.button("Actualizar ahora"):
            st.cache_data.clear()

    if not os.path.exists(DATABASE_PATH):
        st.warning(f"Todavía no existe la base de datos en {DATABASE_PATH}. "
                   "Se creará en cuanto arranque el backend.")
        return

    body = st.fragment(run_every="10s")(render) if auto else render
    body(DATABASE_PATH, WINDOWS[window])


main()
