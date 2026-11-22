"""Tests de la interfaz del dashboard con el simulador de Streamlit (AppTest)."""

from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")


@pytest.fixture(autouse=True)
def clear_cache():
    st.cache_data.clear()
    yield
    st.cache_data.clear()


def run_app(monkeypatch, db_path):
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    return AppTest.from_file(APP, default_timeout=30).run()


def metrics(at):
    return {m.label: m.value for m in at.metric}


def test_without_database_shows_a_warning(monkeypatch, tmp_path):
    at = run_app(monkeypatch, tmp_path / "no_existe.db")
    assert not at.exception
    assert any("Todavía no existe la base de datos" in w.value for w in at.warning)


def test_empty_database_does_not_fail(monkeypatch, tmp_path):
    import sqlite3

    path = tmp_path / "vacia.db"
    sqlite3.connect(path).close()
    at = run_app(monkeypatch, path)
    assert not at.exception
    assert metrics(at)["Eventos"] == "0" and metrics(at)["Alerta → acción (mediana)"] == "—"


def test_metrics_and_tabs_with_data(monkeypatch, db_file):
    at = run_app(monkeypatch, db_file)
    assert not at.exception
    values = metrics(at)
    assert values["Eventos"] == "6" and values["Alertas"] == "1"
    assert values["Incidentes"] == "1" and values["Acciones ejecutadas"] == "3"
    assert values["Alerta → acción (mediana)"] == "10.0 s" and values["Alerta → acción (máx.)"] == "10.0 s"
    assert values["Fallo → acción (mediana)"] == "40.0 s"
    assert values["Fallo → acción (media)"] == "40.0 s"
    assert "Respuesta media" not in values
    assert [t.label for t in at.tabs] == [
        "Resumen", "Línea temporal", "Alertas e incidentes", "Playbooks ejecutados", "IPs bloqueadas"
    ]
    assert any("simulación" in w.value for w in at.warning)  # avisa de que el bloqueo es simulado


def test_period_selector_filters_old_events(monkeypatch, db_file):
    at = run_app(monkeypatch, db_file)
    at.radio[0].set_value("Última hora").run()
    assert not at.exception
    assert metrics(at)["Eventos"] == "5"  # el evento de hace 30 dias queda fuera


def test_auto_refresh_option_renders(monkeypatch, db_file):
    at = run_app(monkeypatch, db_file)
    at.checkbox[0].check().run()
    assert not at.exception
    assert metrics(at)["Alertas"] == "1"


def test_blocks_tab_counts_real_blocks(monkeypatch, db_with_blocks):
    at = run_app(monkeypatch, db_with_blocks)
    assert not at.exception
    values = metrics(at)
    assert values["Bloqueadas ahora"] == "1" and values["Retiradas"] == "1" and values["Fallidas"] == "1"


def test_blocks_tab_without_blocks_table_does_not_fail(monkeypatch, db_file):
    import sqlite3

    conn = sqlite3.connect(db_file)
    conn.execute("DROP TABLE blocks")  # base de datos anterior a la Fase 5
    conn.commit()
    conn.close()
    at = run_app(monkeypatch, db_file)
    assert not at.exception
    assert metrics(at)["Bloqueadas ahora"] == "0"


def test_severity_chips_and_summary_with_new_rules(monkeypatch, db_file):
    import sqlite3
    from datetime import UTC, datetime

    conn = sqlite3.connect(db_file)
    stamp = datetime.now(UTC).isoformat()
    for rule, severity, ip in [("su_failed", "medium", "local"), ("ssh_login_after_failures", "critical", "10.99.0.2")]:
        conn.execute(
            "INSERT INTO alerts (rule, severity, source_ip, first_event_at, last_event_at, event_count, usernames, "
            "created_at) VALUES (?, ?, ?, ?, ?, 1, '[\"marta\"]', ?)", (rule, severity, ip, stamp, stamp, stamp),
        )
    conn.commit()
    conn.close()
    at = run_app(monkeypatch, db_file)
    assert not at.exception
    chips = " ".join(m.value for m in at.markdown)
    assert "🔴 critical <b>1</b>" in chips and "🟠 high <b>1</b>" in chips and "🟡 medium <b>1</b>" in chips
    assert metrics(at)["Alertas"] == "3"
