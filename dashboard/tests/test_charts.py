"""Tests del grafico de linea temporal."""

import json

import pandas as pd

import charts
import data


def test_timeline_chart_uses_utc_time_units(db_file):
    long = data.events_per_minute_long(data.load_table(str(db_file), "events"))
    spec = json.dumps(charts.timeline_chart(long).to_dict())
    assert "utcyearmonthdatehoursminutes" in spec  # eje en UTC, no en la hora local del navegador
    assert "Hora (UTC)" in spec


def test_timeline_chart_accepts_an_empty_frame():
    empty = pd.DataFrame(columns=["minute", "tipo", "eventos"])
    assert charts.timeline_chart(empty).to_dict()
