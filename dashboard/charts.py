"""
Graficos del dashboard (Fase 6).

El grafico de linea temporal se dibuja con Altair y escala UTC: asi el eje muestra las mismas
horas que las tablas y el aviso de la cabecera ("Horas en UTC"), con independencia de la zona
horaria del navegador. Con el grafico por defecto de Streamlit las horas salian en la hora local.
"""

import altair as alt
import pandas as pd


def timeline_chart(long: pd.DataFrame) -> alt.Chart:
    """Barras apiladas de eventos por minuto y tipo; `long` viene de data.events_per_minute_long."""
    return (
        alt.Chart(long)
        .mark_bar()
        .encode(
            x=alt.X(
                "utcyearmonthdatehoursminutes(minute):T",
                title="Hora (UTC)",
                axis=alt.Axis(format="%H:%M", labelAngle=0),
            ),
            y=alt.Y("eventos:Q", title="Eventos"),
            color=alt.Color("tipo:N", title="Tipo"),
            tooltip=[
                alt.Tooltip("utcyearmonthdatehoursminutes(minute):T", title="Minuto (UTC)", format="%Y-%m-%d %H:%M"),
                alt.Tooltip("tipo:N", title="Tipo"),
                alt.Tooltip("eventos:Q", title="Eventos"),
            ],
        )
        .properties(height=320, width="container")
    )
