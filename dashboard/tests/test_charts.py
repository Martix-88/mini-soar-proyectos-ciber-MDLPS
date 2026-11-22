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


def test_event_colors_follow_the_type_not_the_rank():
    all_types = ["ssh_failed_login", "ssh_invalid_user", "su_failed"]
    full = charts.event_scale(all_types).to_dict()
    only_su = charts.event_scale(["su_failed"]).to_dict()
    color_in_full = dict(zip(full["domain"], full["range"], strict=True))["su_failed"]
    assert only_su["range"] == [color_in_full]  # filtrar no repinta a los que quedan


def test_event_scale_uses_the_dark_palette_and_handles_unknown_types():
    dark = charts.event_scale(["ssh_failed_login"], dark=True).to_dict()["range"]
    assert dark == [charts.DARK[0]] and dark != [charts.LIGHT[0]]
    scale = charts.event_scale(["ssh_failed_login", "tipo_nuevo"]).to_dict()
    assert scale["domain"] == ["ssh_failed_login", "tipo_nuevo"] and len(scale["range"]) == 2


def test_rules_chart_colors_by_severity():
    by_rule = pd.DataFrame({"regla": ["su_failed", "ssh_brute_force"], "severidad": ["medium", "high"], "alertas": [2, 1]})
    spec = json.dumps(charts.rules_chart(by_rule).to_dict())
    assert charts.SEVERITY_COLORS["critical"] in spec and "severidad" in spec and "Alertas" in spec


def test_timeline_chart_switches_units_with_the_granularity():
    long = pd.DataFrame({"minute": pd.to_datetime(["2026-11-20T10:00:00Z"]), "tipo": ["a"], "eventos": [1]})
    assert '"timeUnit": "utcyearmonthdatehours"' in json.dumps(charts.timeline_chart(long, freq="h").to_dict())
    spec_day = json.dumps(charts.timeline_chart(long, freq="D").to_dict(), ensure_ascii=False)
    assert '"timeUnit": "utcyearmonthdate"' in spec_day and "Día (UTC)" in spec_day
