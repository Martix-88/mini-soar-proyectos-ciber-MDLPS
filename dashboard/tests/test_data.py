"""Tests de la capa de datos del dashboard."""

import json
import sqlite3
from datetime import timedelta

import pandas as pd
import pytest

import data


def test_missing_database_gives_empty_tables(tmp_path):
    for table, columns in data.COLUMNS.items():
        df = data.load_table(str(tmp_path / "no_existe.db"), table)
        assert df.empty and list(df.columns) == columns


def test_missing_table_gives_empty_table(tmp_path):
    path = tmp_path / "vacia.db"
    sqlite3.connect(path).close()
    assert data.load_table(str(path), "alerts").empty


def test_connection_is_read_only(db_file):
    conn = data.connect_readonly(str(db_file))
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM events")
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("INSERT INTO incidents (alert_id, playbook, summary, created_at) VALUES (1, 'x', 'x', 'x')")
    conn.close()


def test_load_table_returns_rows_with_expected_columns(db_file):
    events = data.load_table(str(db_file), "events")
    assert len(events) == 6 and list(events.columns) == data.COLUMNS["events"]
    assert events.iloc[0]["timestamp"] >= events.iloc[-1]["timestamp"]  # mas recientes primero


def test_filter_window_keeps_only_recent_rows(db_file, now):
    events = data.load_table(str(db_file), "events")
    assert len(data.filter_window(events, "timestamp", 1, now)) == 5  # el de hace 30 dias queda fuera
    assert len(data.filter_window(events, "timestamp", None, now)) == 6
    assert data.filter_window(events.iloc[0:0], "timestamp", 1, now).empty


def test_events_per_minute_counts_by_type(db_file):
    table = data.events_per_minute(data.load_table(str(db_file), "events"))
    assert int(table["ssh_failed_login"].sum()) == 5
    assert int(table["ssh_invalid_user"].sum()) == 1
    assert data.events_per_minute(pd.DataFrame(columns=data.COLUMNS["events"])).empty


def test_response_time_is_first_failure_to_first_action(db_file):
    alerts = data.load_table(str(db_file), "alerts")
    actions = data.load_table(str(db_file), "action_log")
    assert list(data.response_seconds(alerts, actions)) == [40.0]
    assert data.response_seconds(alerts.iloc[0:0], actions).empty


def test_system_time_is_alert_creation_to_first_action(db_file):
    alerts = data.load_table(str(db_file), "alerts")
    actions = data.load_table(str(db_file), "action_log")
    assert list(data.system_seconds(alerts, actions)) == [10.0]  # la alerta se creo a los 30 s y la accion fue a los 40 s
    assert data.system_seconds(alerts, actions.iloc[0:0]).empty


def test_response_table_has_one_row_per_alert(db_file):
    alerts = data.load_table(str(db_file), "alerts")
    actions = data.load_table(str(db_file), "action_log")
    table = data.response_table(alerts, actions)
    assert list(table.columns) == data.RESPONSE_COLUMNS and len(table) == 1
    row = table.iloc[0]
    assert row["Alerta"] == 1 and row["Primer fallo → acción (s)"] == 40.0 and row["Alerta → acción (s)"] == 10.0
    assert data.response_table(alerts.iloc[0:0], actions).empty


def test_response_table_keeps_alerts_without_actions(db_file):
    alerts = data.load_table(str(db_file), "alerts")
    table = data.response_table(alerts, data.load_table(str(db_file), "action_log").iloc[0:0])
    assert len(table) == 1 and pd.isna(table.iloc[0]["Alerta → acción (s)"])


def test_one_outlier_moves_the_mean_but_not_the_median():
    seconds = pd.Series([18.0, 20.0, 22.0, 508.0])
    assert seconds.mean() > 100 and seconds.median() == 21.0


def test_format_seconds():
    assert data.format_seconds(float("nan")) == "—" and data.format_seconds(None) == "—"
    assert data.format_seconds(0.07) == "70 ms"
    assert data.format_seconds(10.0) == "10.0 s"
    assert data.format_seconds(508.0) == "508 s"


def test_events_per_minute_long_has_one_row_per_minute_and_type(db_file):
    long = data.events_per_minute_long(data.load_table(str(db_file), "events"))
    assert list(long.columns) == ["minute", "tipo", "eventos"]
    assert int(long["eventos"].sum()) == 6
    assert data.events_per_minute_long(pd.DataFrame(columns=data.COLUMNS["events"])).empty


def test_blocks_are_marked_as_simulated_with_remaining_time(db_file, now):
    result = data.blocks(data.load_table(str(db_file), "action_log"), now)
    assert len(result) == 1  # solo la accion block_ip
    row = result.iloc[0]
    assert row["ip"] == "203.0.113.9" and row["estado"] == "Simulado (vigente)"
    assert 49 < row["restante_min"] < 51  # 60 min de bloqueo, ya han pasado unos 10


def test_expired_skipped_and_failed_blocks(db_file, now):
    actions = data.load_table(str(db_file), "action_log")
    later = now + timedelta(hours=2)
    assert data.blocks(actions, later).iloc[0]["estado"] == "Simulado (caducado)"
    for status, expected in [("skipped", "Omitido (IP protegida)"), ("failed", "Fallido")]:
        changed = actions.assign(status=status)
        assert data.blocks(changed, now).iloc[0]["estado"] == expected
    done = actions.assign(status="done")
    assert data.blocks(done, now).iloc[0]["estado"] == "Bloqueada"


def test_blocks_survive_corrupt_params(db_file, now):
    actions = data.load_table(str(db_file), "action_log")
    actions.loc[actions["action_type"] == "block_ip", "params"] = "no es json"
    row = data.blocks(actions, now).iloc[0]
    assert row["ip"] == "" and row["duracion_min"] == 60
    assert json.loads(actions.loc[actions["action_type"] == "record_incident", "params"].iloc[0]) == {}


def test_blocks_without_actions_is_empty():
    assert data.blocks(pd.DataFrame(columns=data.COLUMNS["action_log"])).empty


# ---------------------------------------------------------------- bloqueos reales (Fase 5)

def test_real_blocks_states_and_remaining_time(db_with_blocks, now):
    table = data.real_blocks(data.load_table(str(db_with_blocks), "blocks"), now).set_index("ip")
    assert table.loc["203.0.113.20", "estado"] == "Bloqueada" and 54 < table.loc["203.0.113.20", "restante_min"] < 56
    assert table.loc["203.0.113.21", "estado"] == "Retirada" and pd.isna(table.loc["203.0.113.21", "restante_min"])
    assert table.loc["203.0.113.22", "estado"] == "Pendiente (esperando al agente)"
    assert table.loc["203.0.113.23", "estado"] == "Fallido (revisar el agente)"


def test_active_block_past_its_expiry_is_not_shown_as_blocked(db_with_blocks, now):
    later = now + timedelta(hours=2)
    table = data.real_blocks(data.load_table(str(db_with_blocks), "blocks"), later).set_index("ip")
    assert table.loc["203.0.113.20", "estado"] == "Caducada (pendiente de retirar)"
    assert table.loc["203.0.113.20", "restante_min"] == 0


def test_block_table_merges_real_blocks_and_unapplied_actions(db_with_blocks, now):
    actions = data.load_table(str(db_with_blocks), "action_log")  # la accion block_ip es 'simulated'
    real = data.load_table(str(db_with_blocks), "blocks")
    table = data.block_table(actions, real, now)
    assert len(table) == 5 and list(table.columns) == data.BLOCK_COLUMNS
    assert sorted(table["estado"]) == sorted([
        "Bloqueada", "Retirada", "Pendiente (esperando al agente)", "Fallido (revisar el agente)",
        "Simulado (vigente)",
    ])


def test_done_actions_are_not_listed_twice(db_with_blocks, now):
    actions = data.load_table(str(db_with_blocks), "action_log")
    actions.loc[actions["action_type"] == "block_ip", "status"] = "done"
    real = data.load_table(str(db_with_blocks), "blocks")
    assert len(data.block_table(actions, real, now)) == 4  # solo los de la tabla blocks


def test_block_table_is_sorted_newest_first(db_with_blocks, now):
    real = data.load_table(str(db_with_blocks), "blocks")
    table = data.block_table(data.load_table(str(db_with_blocks), "action_log").iloc[0:0], real, now)
    assert list(table["ip"]) == ["203.0.113.22", "203.0.113.20", "203.0.113.21", "203.0.113.23"]


def test_block_table_without_data_is_empty():
    empty_actions = pd.DataFrame(columns=data.COLUMNS["action_log"])
    empty_blocks = pd.DataFrame(columns=data.COLUMNS["blocks"])
    assert data.block_table(empty_actions, empty_blocks).empty
    assert list(data.block_table(empty_actions, empty_blocks).columns) == data.BLOCK_COLUMNS
