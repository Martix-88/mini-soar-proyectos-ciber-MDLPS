"""Tests de la regla de fuerza bruta SSH (Fase 3): 5 fallos de una IP en 60 s."""

import itertools
import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import main

BASE = datetime(2026, 11, 3, 10, 0, 0, tzinfo=timezone(timedelta(hours=1)))  # hora local del log (+01:00)
_offsets = itertools.count(1)


def line(seconds, body):
    stamp = (BASE + timedelta(seconds=seconds)).isoformat()  # sin microsegundos: isoformat omite la fraccion
    return f"{stamp} LAPTOP sshd[1]: {body}"


def event(message):
    """Evento de Filebeat con huella y offset unicos, como los reales."""
    return {"message": message, "log": {"offset": next(_offsets), "file": {"fingerprint": "fp"}}}


def failed(seconds, ip="10.0.0.5", user="root"):
    return event(line(seconds, f"Failed password for {user} from {ip} port 5000 ssh2"))


def invalid_user(seconds, ip="10.0.0.5", user="nadie"):
    return event(line(seconds, f"Invalid user {user} from {ip} port 5000"))


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "db" / "soar.db"
    monkeypatch.setenv("DATABASE_PATH", str(path))
    return path


@pytest.fixture
def client(db_path):
    with TestClient(main.app) as c:
        yield c


def send(client, events):
    for e in events:
        assert client.post("/ingest", json=e).status_code == 200


def alerts(db_path):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(
            "SELECT rule, severity, source_ip, first_event_at, last_event_at, event_count, usernames, status "
            "FROM alerts ORDER BY id"
        ).fetchall()
    finally:
        conn.close()


def test_four_failures_do_not_alert(client, db_path):
    send(client, [failed(i * 10) for i in range(4)])
    assert alerts(db_path) == []


def test_five_failures_in_window_create_one_alert(client, db_path):
    send(client, [failed(0, user="root"), failed(10, user="admin"), failed(20), failed(30), failed(40)])
    rows = alerts(db_path)
    assert len(rows) == 1
    rule, severity, ip, first, last, count, users, status = rows[0]
    assert (rule, severity, ip, count, status) == ("ssh_brute_force", "high", "10.0.0.5", 5, "new")
    assert first == "2026-11-03T09:00:00+00:00"  # 10:00 (+01:00) -> UTC
    assert last == "2026-11-03T09:00:40+00:00"
    assert json.loads(users) == ["admin", "root"]


def test_window_includes_both_ends(client, db_path):
    send(client, [failed(0), failed(15), failed(30), failed(45), failed(60)])  # 5 fallos, justo 60 s
    assert len(alerts(db_path)) == 1


def test_failures_spread_over_the_window_do_not_alert(client, db_path):
    send(client, [failed(i * 20) for i in range(5)])  # 0, 20, 40, 60, 80: nunca 5 en 60 s
    assert alerts(db_path) == []


def test_sustained_attack_is_one_alert_that_grows(client, db_path):
    send(client, [failed(i * 5) for i in range(8)])
    rows = alerts(db_path)
    assert len(rows) == 1
    assert rows[0][5] == 8  # event_count
    assert rows[0][4] == "2026-11-03T09:00:35+00:00"  # last_event_at


def test_new_burst_after_a_pause_is_a_new_alert(client, db_path):
    first = [failed(i) for i in range(5)]
    second = [failed(300 + i) for i in range(5)]  # 5 minutos despues
    send(client, first + second)
    assert len(alerts(db_path)) == 2


def test_each_ip_is_counted_separately(client, db_path):
    send(client, [failed(i, ip="10.0.0.1") for i in range(3)] + [failed(i, ip="10.0.0.2") for i in range(3)])
    assert alerts(db_path) == []


def test_two_ips_attacking_make_two_alerts(client, db_path):
    send(client, [failed(i, ip="10.0.0.1") for i in range(5)] + [failed(i, ip="10.0.0.2") for i in range(5)])
    assert sorted(r[2] for r in alerts(db_path)) == ["10.0.0.1", "10.0.0.2"]


def test_invalid_user_events_are_not_counted(client, db_path):
    """Un usuario inexistente genera 'Invalid user' ademas de 'Failed password': contarlos duplicaria el intento."""
    send(client, [failed(i) for i in range(4)] + [invalid_user(10 + i) for i in range(3)])
    assert alerts(db_path) == []


def test_resent_event_is_not_counted_twice(client, db_path):
    events = [failed(i) for i in range(4)]
    send(client, events)
    send(client, [events[0], events[1]])  # reenvio de duplicados
    assert alerts(db_path) == []


def test_threshold_and_window_can_be_configured(client, db_path, monkeypatch):
    monkeypatch.setenv("BRUTE_FORCE_THRESHOLD", "3")
    monkeypatch.setenv("BRUTE_FORCE_WINDOW_SECONDS", "10")
    send(client, [failed(0), failed(4), failed(8)])
    assert len(alerts(db_path)) == 1


@pytest.mark.parametrize("bad", ["abc", "0", "-3", ""])
def test_invalid_configuration_falls_back_to_defaults(client, db_path, monkeypatch, bad):
    monkeypatch.setenv("BRUTE_FORCE_THRESHOLD", bad)
    monkeypatch.setenv("BRUTE_FORCE_WINDOW_SECONDS", bad)
    send(client, [failed(i) for i in range(4)])
    assert alerts(db_path) == []
    send(client, [failed(10)])
    assert len(alerts(db_path)) == 1


def test_backfill_also_runs_the_detector(client, db_path):
    """Eventos en bruto pendientes (processed = 0) se evaluan igual al normalizarlos al arrancar."""
    conn = sqlite3.connect(db_path)
    for i in range(5):
        e = failed(i)
        conn.execute(
            "INSERT INTO raw_events (event_key, received_at, raw_data, processed) VALUES (?, ?, ?, 0)",
            (f"k{i}", "2026-11-03T09:00:00+00:00", json.dumps(e)),
        )
    conn.commit()
    assert main.backfill(conn) == 5
    conn.close()
    assert len(alerts(db_path)) == 1


def test_detector_failure_does_not_lose_the_event(client, db_path, monkeypatch):
    def boom(conn, norm):
        raise RuntimeError("fallo simulado")

    monkeypatch.setattr(main.detector, "evaluate", boom)
    r = client.post("/ingest", json=failed(0))
    assert r.status_code == 200
    assert r.json()["normalized"] is True
    conn = sqlite3.connect(db_path)
    assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1
    conn.close()


def test_alerts_table_is_created_on_an_existing_database(db_path):
    """Una base de datos de la entrega anterior (sin alerts) se actualiza sola al arrancar."""
    db_path.parent.mkdir(parents=True)
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE raw_events (id INTEGER PRIMARY KEY AUTOINCREMENT, event_key TEXT NOT NULL UNIQUE, "
                 "received_at TEXT NOT NULL, raw_data TEXT NOT NULL, processed INTEGER NOT NULL DEFAULT 0)")
    conn.commit()
    conn.close()
    with TestClient(main.app):
        pass
    conn = sqlite3.connect(db_path)
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    conn.close()
    assert "alerts" in names
