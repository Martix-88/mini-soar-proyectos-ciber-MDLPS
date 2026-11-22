"""
Graficos del dashboard (Fase 6).

El grafico de linea temporal se dibuja con Altair y escala UTC: asi el eje muestra las mismas
horas que las tablas y el aviso de la cabecera ("Horas en UTC"), con independencia de la zona
horaria del navegador. Con el grafico por defecto de Streamlit las horas salian en la hora local.
"""

import altair as alt
import pandas as pd

# Paleta categorica validada (claro y oscuro) en orden fijo; el color sigue al TIPO de evento, no a su rango.
LIGHT = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
DARK = ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#0ca30c", "#9085e9", "#e66767"]
EVENT_ORDER = ["ssh_failed_login", "ssh_invalid_user", "ssh_login_success", "sudo_failed_attempts", "su_failed"]
OTHER = "#8a8a85"

# Severidad = colores de ESTADO (siempre acompanados de icono y texto, nunca solo color).
SEVERITY_ORDER = ["info", "low", "medium", "high", "critical"]
SEVERITY_COLORS = {"info": "#8a8a85", "low": "#5598e7", "medium": "#fab219", "high": "#ec835a", "critical": "#d03b3b"}


def event_scale(types: list[str], dark: bool = False) -> alt.Scale:
    """Escala de color con una ranura fija por tipo de evento conocido; los desconocidos van detras."""
    palette = DARK if dark else LIGHT
    known = [t for t in EVENT_ORDER if t in types]
    extra = sorted(t for t in types if t not in EVENT_ORDER)
    domain = known + extra
    colors = []
    for t in domain:
        slot = EVENT_ORDER.index(t) if t in EVENT_ORDER else len(EVENT_ORDER) + extra.index(t)
        colors.append(palette[slot] if slot < len(palette) else OTHER)
    return alt.Scale(domain=domain, range=colors)


TIME_UNITS = {
    "min": ("utcyearmonthdatehoursminutes", "%H:%M", "%Y-%m-%d %H:%M", "Hora (UTC)"),
    "h": ("utcyearmonthdatehours", "%d/%m %H:%M", "%Y-%m-%d %H:00", "Hora (UTC)"),
    "D": ("utcyearmonthdate", "%d/%m", "%Y-%m-%d", "Día (UTC)"),
}


def timeline_chart(long: pd.DataFrame, dark: bool = False, freq: str = "min") -> alt.Chart:
    """Barras apiladas de eventos por minuto (u hora o dia, segun `freq`) y tipo; `long` viene de data.events_per_minute_long."""
    unit, axis_format, tip_format, title = TIME_UNITS.get(freq, TIME_UNITS["min"])
    return (
        alt.Chart(long)
        .mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3)
        .encode(
            x=alt.X(
                f"{unit}(minute):T",
                title=title,
                axis=alt.Axis(format=axis_format, labelAngle=0),
            ),
            y=alt.Y("eventos:Q", title="Eventos"),
            color=alt.Color("tipo:N", title="Tipo", scale=event_scale(sorted(long["tipo"].unique()), dark),
                            legend=alt.Legend(orient="bottom")),
            tooltip=[
                alt.Tooltip(f"{unit}(minute):T", title="Momento (UTC)", format=tip_format),
                alt.Tooltip("tipo:N", title="Tipo"),
                alt.Tooltip("eventos:Q", title="Eventos"),
            ],
        )
        .properties(height=320, width="container")
    )


def rules_chart(by_rule: pd.DataFrame) -> alt.LayerChart:
    """Barras horizontales de alertas por regla, coloreadas por severidad (con el numero al final de la barra)."""
    base = alt.Chart(by_rule).encode(
        y=alt.Y("regla:N", sort=alt.EncodingSortField("alertas", order="descending"), title=None,
                axis=alt.Axis(labelLimit=300, labelOverlap=False))
    )
    bars = base.mark_bar(cornerRadiusEnd=4, size=20).encode(
        x=alt.X("alertas:Q", title="Alertas", axis=alt.Axis(tickMinStep=1, format="d")),
        color=alt.Color(
            "severidad:N", title=None,
            scale=alt.Scale(domain=SEVERITY_ORDER, range=[SEVERITY_COLORS[s] for s in SEVERITY_ORDER]),
            legend=alt.Legend(orient="top", columns=3, symbolType="square"),
        ),
        tooltip=[alt.Tooltip("regla:N", title="Regla"), alt.Tooltip("severidad:N", title="Severidad"),
                 alt.Tooltip("alertas:Q", title="Alertas")],
    )
    labels = base.mark_text(align="left", dx=5).encode(x="alertas:Q", text="alertas:Q")
    return (bars + labels).properties(height=alt.Step(34), width="container", padding={"left": 5, "right": 24, "top": 5, "bottom": 5})
