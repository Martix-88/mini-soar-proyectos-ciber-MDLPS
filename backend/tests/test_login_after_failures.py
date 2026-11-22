"""Regla de correlacion `ssh_login_after_failures` (DEC-019): login correcto tras fallos desde la misma IP."""

import itertools
import json
import sqlite3
import textwrap
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
import orchestrator
from normalizer import normalize

HOST = "LAPTOP-9KFP87S2"
BASE = datetime.fromisoformat("2026-11-22T20:30:00+01:00")
_offsets = itertools.count(1)


def line(seconds, body, pid=1213):
    """Linea de auth.log (formato de Ubuntu) `seconds` segundos despues de BASE."""
    stamp = (BASE + timedelta(seconds=seconds)).isoformat(timespec="microseconds")
    return f"{stamp} {HOST} sshd[{pid}]: {body}"


def failed(seconds, ip="10.99.0.2", user="marta"):
    return line(seconds, f"Failed password for {user} from {ip} port 5000 ssh2")


# Linea REAL capturada el 22/11/2026 (login correcto de marta desde 10.99.0.2); `accepted()` genera el mismo formato.
REAL_ACCEPTED = "2026-11-22T20:28:58.239798+01:00 LAPTOP-9KFP87S2 sshd[1848]: Accepted password for marta from 10.99.0.2 port 34395 ssh2"


def accepted(seconds, ip="10.99.0.2", user="marta"):
    return line(seconds, f"Accepted password for {user} from {ip} port 5001 ssh2")


def ev(message, offset=None):
    return {"message": message, "log": {"offset": offset or next(_offsets), "file": {"fingerprint": "fp"}}}


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "db" / "soar.db"
    monkeypatch.setenv("DATABASE_PATH", str(path))
    return path


@pytest.fixture
def pb_dir(tmp_path, monkeypatch):
    d = tmp_path / "playbooks"
    d.mkdir()
    monkeypatch.setenv("PLAYBOOKS_DIR", str(d))
    return d


@pytest.fixture
def client(db_path, pb_dir):
    with TestClient(main.app) as c:
        yield c


def query(db_path, sql):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


def send(client, *messages):
    for m in messages:
        assert client.post("/ingest", json=ev(m)).status_code == 200


LOGIN_ALERTS = "SELECT rule, severity, source_ip, event_count, usernames FROM alerts WHERE rule = 'ssh_login_after_failures'"


def test_accepted_line_is_normalized_as_login_success():
    n = normalize({"message": accepted(0)})
    assert n["event_type"] == "ssh_login_success" and n["source_ip"] == "10.99.0.2" and n["username"] == "marta"


def test_real_accepted_line_is_normalized():
    n = normalize({"message": REAL_ACCEPTED})
    assert (n["event_type"], n["source_ip"], n["username"], n["port"]) == ("ssh_login_success", "10.99.0.2", "marta", 34395)
    assert n["timestamp"] == "2026-11-22T19:28:58.239798+00:00"


def test_login_after_three_failures_creates_a_critical_alert(client, db_path):
    send(client, failed(0), failed(2), failed(4), accepted(20))
    assert query(db_path, LOGIN_ALERTS) == [("ssh_login_after_failures", "critical", "10.99.0.2", 3, '["marta"]')]
    first, last = query(db_path, "SELECT first_event_at, last_event_at FROM alerts WHERE rule = 'ssh_login_after_failures'")[0]
    assert first.startswith("2026-11-22T19:30:00")
    assert last.startswith("2026-11-22T19:30:20")


def test_too_few_failures_do_not_alert(client, db_path):
    send(client, failed(0), failed(2), accepted(20))
    assert query(db_path, LOGIN_ALERTS) == []


def test_failures_outside_the_window_do_not_count(client, db_path):
    send(client, failed(0), failed(1), failed(2), accepted(2 + 301))
    assert query(db_path, LOGIN_ALERTS) == []


def test_failures_exactly_at_the_window_edge_count(client, db_path):
    send(client, failed(0), failed(1), failed(2), accepted(300))
    assert len(query(db_path, LOGIN_ALERTS)) == 1


def test_login_without_failures_is_silent(client, db_path):
    send(client, accepted(0))
    assert query(db_path, "SELECT COUNT(*) FROM alerts") == [(0,)]


def test_failures_from_another_ip_do_not_count(client, db_path):
    send(client, failed(0, ip="10.99.0.3"), failed(1, ip="10.99.0.3"), failed(2, ip="10.99.0.3"), accepted(20))
    assert query(db_path, LOGIN_ALERTS) == []


def test_a_second_login_in_the_same_window_does_not_repeat_the_alert(client, db_path):
    send(client, failed(0), failed(1), failed(2), accepted(10), accepted(30))
    assert len(query(db_path, LOGIN_ALERTS)) == 1


def test_resending_the_same_login_does_not_duplicate_the_alert(client, db_path):
    send(client, failed(0), failed(1), failed(2))
    for _ in range(3):
        client.post("/ingest", json=ev(accepted(10), offset=999))
    assert len(query(db_path, LOGIN_ALERTS)) == 1


def test_threshold_can_be_changed_with_an_environment_variable(client, db_path, monkeypatch):
    monkeypatch.setenv("LOGIN_AFTER_FAILURES_THRESHOLD", "2")
    send(client, failed(0), failed(1), accepted(10))
    assert len(query(db_path, LOGIN_ALERTS)) == 1


def test_brute_force_and_login_alerts_are_independent(client, db_path):
    send(client, *[failed(i) for i in range(5)], accepted(30))
    assert query(db_path, "SELECT rule FROM alerts ORDER BY id") == [
        ("ssh_brute_force",), ("ssh_login_after_failures",)
    ]


BLOCK = """
name: block_ssh_bruteforce
trigger:
  rule: ssh_brute_force
actions:
  - type: block_ip
    ip: "{{ alert.source_ip }}"
    duration_minutes: 60
"""
NOTIFY = """
name: notify_login_after_failures
trigger:
  rule: ssh_login_after_failures
conditions:
  min_severity: critical
actions:
  - type: notify_telegram
    message: "intrusion: {{ alert.usernames }} {{ alert.event_count }}"
"""
RECORD = """
name: record_incident
trigger:
  rule: "*"
actions:
  - type: record_incident
"""


def test_the_alert_notifies_and_records_but_never_blocks(client, db_path, pb_dir):
    for name, text in [("block.yml", BLOCK), ("notify.yml", NOTIFY), ("record.yml", RECORD)]:
        (pb_dir / name).write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")
    send(client, failed(0), failed(1), failed(2), accepted(10))
    assert sorted(query(db_path, "SELECT action_type, status FROM action_log")) == [
        ("notify_telegram", "simulated"), ("record_incident", "done")
    ]
    assert query(db_path, "SELECT COUNT(*) FROM blocks") == [(0,)]


REPO_PLAYBOOKS = Path(__file__).resolve().parents[2] / "playbooks"


@pytest.mark.skipif(not REPO_PLAYBOOKS.is_dir(), reason="la carpeta playbooks/ no esta montada")
def test_repository_playbook_is_valid_and_does_not_block():
    playbooks, errors = orchestrator.load_playbooks(REPO_PLAYBOOKS)
    assert errors == []
    pb = {p["name"]: p for p in playbooks}["notify_login_after_failures"]
    assert pb["rule"] == "ssh_login_after_failures"
    assert all(a["type"] != "block_ip" for a in pb["actions"])
    alert = {"id": 1, "rule": "ssh_login_after_failures", "severity": "critical", "source_ip": "10.99.0.2",
             "first_event_at": "2026-11-22T19:30:00+00:00", "last_event_at": "x", "event_count": 3,
             "usernames": json.dumps(["marta"])}
    message = orchestrator.render(pb["actions"][0]["params"]["message"], alert)
    assert "marta" in message and "10.99.0.2" in message and len(message) < 500
