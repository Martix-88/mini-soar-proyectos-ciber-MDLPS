import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

import main

# Eventos reales capturados con Filebeat 9.5.4 (claves en distinto orden, como en el fichero real).
EVENT_A = json.loads(
    '{"@timestamp":"2026-10-19T13:42:17.134Z","@metadata":{"beat":"filebeat","type":"_doc","version":"9.5.4"},'
    '"log":{"offset":2311,"file":{"path":"/var/log/auth.log","device_id":"2080","inode":"3340",'
    '"fingerprint":"c9d098e6ea8224f8b3fa8b8d40a57834252586c17844a184119b1bfecbab81bc"}},'
    '"message":"2026-10-19T15:42:14.485364+02:00 LAPTOP-9KFP87S2 marta: MINISOAR_TEST_4",'
    '"input":{"type":"filestream"},"ecs":{"version":"8.0.0"},"host":{"name":"74bec72ef211"}}'
)
EVENT_B = json.loads(
    '{"@timestamp":"2026-10-19T13:46:21.136Z","@metadata":{"beat":"filebeat","type":"_doc","version":"9.5.4"},'
    '"message":"2026-10-19T15:46:14.144960+02:00 LAPTOP-9KFP87S2 marta: MINISOAR_TEST_4",'
    '"input":{"type":"filestream"},"ecs":{"version":"8.0.0"},"host":{"name":"74bec72ef211"},'
    '"log":{"offset":2383,"file":{"fingerprint":"c9d098e6ea8224f8b3fa8b8d40a57834252586c17844a184119b1bfecbab81bc",'
    '"path":"/var/log/auth.log","device_id":"2080","inode":"3340"}}}'
)


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "db" / "soar.db"
    monkeypatch.setenv("DATABASE_PATH", str(path))
    return path


@pytest.fixture
def client(db_path):
    with TestClient(main.app) as c:
        yield c


def count_raw(db_path):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute("SELECT COUNT(*) FROM raw_events").fetchone()[0]
    finally:
        conn.close()


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_startup_creates_tables_and_missing_folder(client, db_path):
    conn = sqlite3.connect(db_path)
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    conn.close()
    assert {"events", "raw_events"} <= names


def test_ingest_stores_real_event(client, db_path):
    r = client.post("/ingest", json=EVENT_A)
    assert r.status_code == 200
    assert r.json() == {"received": True, "stored": True, "normalized": False}
    conn = sqlite3.connect(db_path)
    key, raw = conn.execute("SELECT event_key, raw_data FROM raw_events").fetchone()
    conn.close()
    assert key.endswith(":2311")
    assert json.loads(raw) == EVENT_A  # el contenido se conserva integro


def test_duplicate_is_not_stored_twice(client, db_path):
    assert client.post("/ingest", json=EVENT_A).json()["stored"] is True
    assert client.post("/ingest", json=EVENT_A).json()["stored"] is False
    assert count_raw(db_path) == 1


def test_different_lines_are_both_stored(client, db_path):
    assert client.post("/ingest", json=EVENT_A).json()["stored"] is True
    assert client.post("/ingest", json=EVENT_B).json()["stored"] is True
    assert count_raw(db_path) == 2


def test_fallback_key_ignores_key_order(client, db_path):
    one = {"message": "x", "host": {"name": "h"}}
    two = {"host": {"name": "h"}, "message": "x"}
    assert client.post("/ingest", json=one).json()["stored"] is True
    assert client.post("/ingest", json=two).json()["stored"] is False
    assert count_raw(db_path) == 1


@pytest.mark.parametrize(
    "weird",
    [
        {"log": "texto"},
        {"log": {"file": "texto", "offset": 5}},
        {"log": {"file": {"fingerprint": 123}, "offset": "5"}},
        {"log": {"file": {"fingerprint": "abc"}, "offset": None}},
        {},
    ],
)
def test_odd_shapes_do_not_crash(client, weird):
    r = client.post("/ingest", json=weird)
    assert r.status_code == 200
    assert r.json()["stored"] is True


@pytest.mark.parametrize("bad", [[1, 2], "texto", 5, None])
def test_non_object_body_is_rejected(client, db_path, bad):
    assert client.post("/ingest", json=bad).status_code == 422
    assert count_raw(db_path) == 0


def test_invalid_json_is_rejected(client, db_path):
    r = client.post("/ingest", content=b"{no es json", headers={"content-type": "application/json"})
    assert r.status_code == 422
    assert count_raw(db_path) == 0


def test_data_and_dedup_survive_restart(db_path):
    with TestClient(main.app) as c1:
        assert c1.post("/ingest", json=EVENT_A).json()["stored"] is True
    with TestClient(main.app) as c2:  # nuevo arranque sobre la misma base de datos
        assert c2.post("/ingest", json=EVENT_A).json()["stored"] is False
    assert count_raw(db_path) == 1


# ---------------- Fase 2: normalizacion al ingerir ----------------

def ssh_event(offset, line):
    return {
        "message": line,
        "log": {"offset": offset, "file": {"fingerprint": "fp-ssh"}},
    }


FAILED = "2026-10-21T18:43:15.323030+02:00 LAPTOP-9KFP87S2 sshd[1213]: Failed password for invalid user usuario_falso from 127.0.0.1 port 53728 ssh2"
PAM = "2026-10-21T18:43:13.460741+02:00 LAPTOP-9KFP87S2 sshd[1213]: pam_unix(sshd:auth): authentication failure; logname= uid=0 euid=0 tty=ssh ruser= rhost=127.0.0.1"


def rows(db_path, sql):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


def test_sshd_failed_login_creates_normalized_event(client, db_path):
    r = client.post("/ingest", json=ssh_event(10, FAILED))
    assert r.json() == {"received": True, "stored": True, "normalized": True}
    ev = rows(db_path, "SELECT timestamp, source_ip, event_type, severity, username, port, host, raw_data FROM events")
    assert ev == [(
        "2026-10-21T16:43:15.323030+00:00", "127.0.0.1", "ssh_failed_login", "low",
        "usuario_falso", 53728, "LAPTOP-9KFP87S2", FAILED,
    )]


def test_non_interesting_line_is_raw_only(client, db_path):
    r = client.post("/ingest", json=ssh_event(20, PAM))
    assert r.json() == {"received": True, "stored": True, "normalized": False}
    assert rows(db_path, "SELECT COUNT(*) FROM events") == [(0,)]
    assert rows(db_path, "SELECT processed FROM raw_events") == [(1,)]


def test_duplicate_does_not_duplicate_normalized_event(client, db_path):
    client.post("/ingest", json=ssh_event(10, FAILED))
    r = client.post("/ingest", json=ssh_event(10, FAILED))
    assert r.json() == {"received": True, "stored": False, "normalized": False}
    assert rows(db_path, "SELECT COUNT(*) FROM events") == [(1,)]


def test_normalizer_crash_does_not_fail_request_and_is_recovered(db_path, monkeypatch):
    def boom(_event):
        raise RuntimeError("fallo simulado")

    with TestClient(main.app) as c:
        monkeypatch.setattr(main, "normalize", boom)
        r = c.post("/ingest", json=ssh_event(10, FAILED))
        assert r.status_code == 200 and r.json()["stored"] is True
    assert rows(db_path, "SELECT processed FROM raw_events") == [(0,)]
    monkeypatch.undo()
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    with TestClient(main.app):  # al reiniciar se normaliza lo pendiente
        pass
    assert rows(db_path, "SELECT COUNT(*) FROM events") == [(1,)]
    assert rows(db_path, "SELECT processed FROM raw_events") == [(1,)]


def test_migration_from_old_schema_and_backfill(db_path):
    """Base de datos creada con la version anterior (la que tiene la alumna): se migra y se normaliza lo ya recibido."""
    db_path.parent.mkdir(parents=True)
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT, source_ip TEXT, event_type TEXT, severity TEXT, raw_data TEXT)")
    conn.execute("CREATE TABLE raw_events (id INTEGER PRIMARY KEY AUTOINCREMENT, event_key TEXT NOT NULL UNIQUE, received_at TEXT NOT NULL, raw_data TEXT NOT NULL)")
    for i, line in enumerate([FAILED, PAM], start=1):
        conn.execute("INSERT INTO raw_events (event_key, received_at, raw_data) VALUES (?, 'x', ?)",
                     (f"k{i}", json.dumps(ssh_event(i, line))))
    conn.execute("INSERT INTO raw_events (event_key, received_at, raw_data) VALUES ('k3', 'x', 'no es json')")
    conn.commit()
    conn.close()

    with TestClient(main.app):
        pass
    assert rows(db_path, "SELECT COUNT(*) FROM events") == [(1,)]
    assert rows(db_path, "SELECT username, raw_event_id FROM events") == [("usuario_falso", 1)]
    assert rows(db_path, "SELECT COUNT(*) FROM raw_events WHERE processed = 0") == [(0,)]
    with TestClient(main.app):  # segundo arranque: no duplica nada
        pass
    assert rows(db_path, "SELECT COUNT(*) FROM events") == [(1,)]