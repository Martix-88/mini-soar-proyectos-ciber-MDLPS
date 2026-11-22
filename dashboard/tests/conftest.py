"""Base de datos de prueba con el mismo esquema que crea el backend (backend/main.py, detector.py, orchestrator.py)."""

import json
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

SCHEMA = """
CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT, source_ip TEXT, event_type TEXT,
    severity TEXT, raw_data TEXT, username TEXT, port INTEGER, host TEXT, raw_event_id INTEGER);
CREATE TABLE alerts (id INTEGER PRIMARY KEY AUTOINCREMENT, rule TEXT NOT NULL, severity TEXT NOT NULL,
    source_ip TEXT NOT NULL, first_event_at TEXT NOT NULL, last_event_at TEXT NOT NULL, event_count INTEGER NOT NULL,
    usernames TEXT NOT NULL, created_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'new');
CREATE TABLE action_log (id INTEGER PRIMARY KEY AUTOINCREMENT, alert_id INTEGER NOT NULL, playbook TEXT NOT NULL,
    action_type TEXT NOT NULL, params TEXT NOT NULL, status TEXT NOT NULL, detail TEXT NOT NULL,
    executed_at TEXT NOT NULL);
CREATE TABLE incidents (id INTEGER PRIMARY KEY AUTOINCREMENT, alert_id INTEGER NOT NULL, playbook TEXT NOT NULL,
    summary TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE blocks (id INTEGER PRIMARY KEY AUTOINCREMENT, alert_id INTEGER, ip TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL, status TEXT NOT NULL, requested_at TEXT NOT NULL, applied_at TEXT,
    expires_at TEXT, released_at TEXT, detail TEXT);
"""


def iso(moment: datetime) -> str:
    return moment.isoformat()


@pytest.fixture
def now():
    return datetime.now(UTC)


@pytest.fixture
def db_file(tmp_path, now):
    """Un ataque de 5 fallos hace 10 minutos, una alerta, tres acciones, un incidente y un evento antiguo."""
    path = tmp_path / "soar.db"
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    start = now - timedelta(minutes=10)
    for i in range(5):
        conn.execute(
            "INSERT INTO events (timestamp, source_ip, event_type, severity, username, port) "
            "VALUES (?, '203.0.113.9', 'ssh_failed_login', 'low', 'root', 5000)",
            (iso(start + timedelta(seconds=i * 5)),),
        )
    conn.execute(
        "INSERT INTO events (timestamp, source_ip, event_type, severity, username, port) "
        "VALUES (?, '203.0.113.9', 'ssh_invalid_user', 'low', 'root', 5000)", (iso(start - timedelta(days=30)),)
    )
    conn.execute(
        "INSERT INTO alerts (rule, severity, source_ip, first_event_at, last_event_at, event_count, usernames, "
        "created_at) VALUES ('ssh_brute_force', 'high', '203.0.113.9', ?, ?, 5, '[\"root\"]', ?)",
        (iso(start), iso(start + timedelta(seconds=20)), iso(start + timedelta(seconds=30))),
    )
    block = json.dumps({"ip": "203.0.113.9", "duration_minutes": 60})
    for playbook, kind, params, status in [
        ("block_ssh_bruteforce", "block_ip", block, "simulated"),
        ("notify_high_severity", "notify_telegram", json.dumps({"message": "hola"}), "simulated"),
        ("record_incident", "record_incident", "{}", "done"),
    ]:
        conn.execute(
            "INSERT INTO action_log (alert_id, playbook, action_type, params, status, detail, executed_at) "
            "VALUES (1, ?, ?, ?, ?, 'detalle', ?)",
            (playbook, kind, params, status, iso(start + timedelta(seconds=40))),
        )
    conn.execute("INSERT INTO incidents (alert_id, playbook, summary, created_at) VALUES (1, 'record_incident', "
                 "'resumen', ?)", (iso(start + timedelta(seconds=40)),))
    conn.commit()
    conn.close()
    return path


@pytest.fixture
def db_with_blocks(db_file, now):
    """db_file mas cuatro bloqueos reales: uno activo, uno retirado, uno pendiente y uno fallido."""

    def minutes(n):
        return iso(now + timedelta(minutes=n))

    rows = [
        ("203.0.113.20", 60, "active", minutes(-5), minutes(-5), minutes(55), None, None),
        ("203.0.113.21", 2, "expired", minutes(-30), minutes(-30), minutes(-28), minutes(-28), None),
        ("203.0.113.22", 60, "pending", minutes(0), None, None, None, None),
        ("203.0.113.23", 60, "failed", minutes(-60), None, None, minutes(-60), "iptables: sin permiso"),
    ]
    conn = sqlite3.connect(db_file)
    conn.executemany(
        "INSERT INTO blocks (alert_id, ip, duration_minutes, status, requested_at, applied_at, expires_at, "
        "released_at, detail) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    conn.commit()
    conn.close()
    return db_file
