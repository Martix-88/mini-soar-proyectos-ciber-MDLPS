"""Reglas de privilegios por evento (DEC-018): fallos de sudo y su."""

import itertools
import json
import sqlite3
import textwrap
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
import orchestrator
from normalizer import normalize

# Lineas REALES capturadas en el WSL de la alumna el 22/11/2026 (sudo con 3 contrasenas incorrectas, su fallido).
SUDO_PAM = "2026-11-22T19:37:34.964330+01:00 LAPTOP-9KFP87S2 sudo: pam_unix(sudo:auth): authentication failure; logname= uid=1000 euid=0 tty=/dev/pts/4 ruser=marta rhost=  user=marta"
SUDO_FAILED = "2026-11-22T19:37:43.016166+01:00 LAPTOP-9KFP87S2 sudo:    marta : 3 incorrect password attempts ; TTY=pts/4 ; PWD=/mnt/c/Universidad/ProyectosIV/mini-soar ; USER=root ; COMMAND=/usr/bin/true"
# Segunda captura real (22/11/2026 19:59): esta vez sudo NO escribio el campo PWD=.
SUDO_FAILED_NO_PWD = "2026-11-22T19:59:17.773282+01:00 LAPTOP-9KFP87S2 sudo:    marta : 3 incorrect password attempts ; TTY=pts/4 ; USER=root ; COMMAND=- -c true"
SUDO_OK = "2026-11-22T19:37:55.800156+01:00 LAPTOP-9KFP87S2 sudo:    marta : TTY=pts/4 ; PWD=/mnt/c/Universidad/ProyectosIV/mini-soar ; USER=root ; COMMAND=/usr/bin/true"
SUDO_SESSION = "2026-11-22T19:37:55.800888+01:00 LAPTOP-9KFP87S2 sudo: pam_unix(sudo:session): session opened for user root(uid=0) by (uid=1000)"
SU_PAM = "2026-11-22T19:38:10.406963+01:00 LAPTOP-9KFP87S2 su: pam_unix(su-l:auth): authentication failure; logname= uid=1000 euid=0 tty=/dev/pts/4 ruser=marta rhost=  user=root"
SU_FAILED = "2026-11-22T19:38:12.174931+01:00 LAPTOP-9KFP87S2 su[812]: FAILED SU (to root) marta on pts/4"
SUDO_GREP = "2026-11-22T19:38:24.601077+01:00 LAPTOP-9KFP87S2 sudo:    marta : TTY=pts/4 ; PWD=/mnt/c/Universidad/ProyectosIV/mini-soar ; USER=root ; COMMAND=/usr/bin/grep -E sudo|su\\\\[|su: /var/log/auth.log"
# Un usuario NO puede fabricar un fallo metiendo el texto en un comando (COMMAND= lo escribe el).
SUDO_FORGED_NO_PWD = "2026-11-22T19:40:00.000000+01:00 LAPTOP-9KFP87S2 sudo:    marta : TTY=pts/4 ; USER=root ; COMMAND=/usr/bin/echo x : 3 incorrect password attempts ; TTY=pts/9 ; USER=root ; COMMAND="
SUDO_FORGED = "2026-11-22T19:40:00.000000+01:00 LAPTOP-9KFP87S2 sudo:    marta : TTY=pts/4 ; PWD=/tmp ; USER=root ; COMMAND=/usr/bin/echo x : 3 incorrect password attempts ; TTY=pts/9 ; PWD=/ ; USER=root ; COMMAND="
SU_FORGED = "2026-11-22T19:40:01.000000+01:00 LAPTOP-9KFP87S2 sudo:    marta : TTY=pts/4 ; PWD=/tmp ; USER=root ; COMMAND=/usr/bin/echo FAILED SU (to root) marta on pts/4"

_offsets = itertools.count(1)


def ev(message):
    return {"message": message, "log": {"offset": next(_offsets), "file": {"fingerprint": "fp"}}}


# ---------------------------------------------------------------- normalizador

def test_sudo_with_incorrect_passwords_is_normalized():
    n = normalize({"message": SUDO_FAILED})
    assert n == {
        "timestamp": "2026-11-22T18:37:43.016166+00:00",
        "source_ip": None,
        "event_type": "sudo_failed_attempts",
        "severity": "low",
        "username": "marta",
        "port": None,
        "host": "LAPTOP-9KFP87S2",
        "pid": None,
        "attempts": 3,
        "tty": "pts/4",
        "target_user": "root",
    }


def test_sudo_failure_without_pwd_field_is_normalized():
    n = normalize({"message": SUDO_FAILED_NO_PWD})
    assert n["event_type"] == "sudo_failed_attempts" and n["username"] == "marta"
    assert n["attempts"] == 3 and n["tty"] == "pts/4" and n["target_user"] == "root"


def test_failed_su_is_normalized():
    n = normalize({"message": SU_FAILED})
    assert n["event_type"] == "su_failed" and n["username"] == "marta" and n["source_ip"] is None
    assert n["pid"] == 812 and n["target_user"] == "root" and n["tty"] == "pts/4" and n["attempts"] == 1


@pytest.mark.parametrize("line", [SUDO_PAM, SUDO_OK, SUDO_SESSION, SU_PAM, SUDO_GREP])
def test_normal_sudo_and_pam_lines_are_ignored(line):
    assert normalize({"message": line}) is None


@pytest.mark.parametrize("line", [SUDO_FORGED, SUDO_FORGED_NO_PWD, SU_FORGED])
def test_text_inside_a_command_cannot_forge_an_event(line):
    assert normalize({"message": line}) is None


def test_ssh_lines_are_not_affected():
    n = normalize({"message": "2026-11-22T19:00:00+01:00 H sshd[1]: Failed password for root from 10.0.0.5 port 22 ssh2"})
    assert n["event_type"] == "ssh_failed_login" and n["source_ip"] == "10.0.0.5"


# ---------------------------------------------------------------- detector y orquestador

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


def test_one_failed_sudo_creates_one_medium_alert(client, db_path):
    assert client.post("/ingest", json=ev(SUDO_FAILED)).json()["normalized"] is True
    assert query(db_path, "SELECT rule, severity, source_ip, event_count, usernames FROM alerts") == [
        ("sudo_repeated_failures", "medium", "local", 3, '["marta"]')
    ]
    assert query(db_path, "SELECT event_type, source_ip, username FROM events") == [
        ("sudo_failed_attempts", None, "marta")
    ]


def test_failed_su_creates_its_own_alert(client, db_path):
    client.post("/ingest", json=ev(SU_FAILED))
    assert query(db_path, "SELECT rule, severity, source_ip, event_count FROM alerts") == [
        ("su_failed", "medium", "local", 1)
    ]


def test_resending_the_same_event_does_not_duplicate_the_alert(client, db_path):
    event = ev(SUDO_FAILED)
    client.post("/ingest", json=event)
    assert client.post("/ingest", json=event).json()["stored"] is False
    assert query(db_path, "SELECT COUNT(*) FROM alerts") == [(1,)]


def test_every_new_event_is_its_own_alert(client, db_path):
    for _ in range(3):
        client.post("/ingest", json=ev(SUDO_FAILED))
    assert query(db_path, "SELECT COUNT(*) FROM alerts") == [(3,)]


def test_normal_sudo_activity_creates_no_alert(client, db_path):
    for line in (SUDO_PAM, SUDO_OK, SUDO_SESSION, SU_PAM, SUDO_GREP, SUDO_FORGED, SU_FORGED):
        client.post("/ingest", json=ev(line))
    assert query(db_path, "SELECT COUNT(*) FROM alerts") == [(0,)]


def test_local_events_do_not_feed_the_ssh_brute_force_rule(client, db_path):
    for _ in range(8):
        client.post("/ingest", json=ev(SUDO_FAILED))
    assert query(db_path, "SELECT COUNT(*) FROM alerts WHERE rule = 'ssh_brute_force'") == [(0,)]


BLOCK = """
name: block_ssh_bruteforce
trigger:
  rule: ssh_brute_force
actions:
  - type: block_ip
    ip: "{{ alert.source_ip }}"
    duration_minutes: 60
"""
NOTIFY_SUDO = """
name: notify_sudo_failures
trigger:
  rule: sudo_repeated_failures
conditions:
  min_severity: medium
actions:
  - type: notify_telegram
    message: "sudo: {{ alert.usernames }} {{ alert.event_count }}"
"""
RECORD = """
name: record_incident
trigger:
  rule: "*"
actions:
  - type: record_incident
"""


def test_sudo_alert_notifies_and_records_but_never_blocks(client, db_path, pb_dir):
    for name, text in [("block.yml", BLOCK), ("notify.yml", NOTIFY_SUDO), ("record.yml", RECORD)]:
        (pb_dir / name).write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")
    client.post("/ingest", json=ev(SUDO_FAILED))
    rows = query(db_path, "SELECT action_type, status FROM action_log ORDER BY id")
    assert sorted(rows) == [("notify_telegram", "simulated"), ("record_incident", "done")]
    assert query(db_path, "SELECT COUNT(*) FROM blocks") == [(0,)]


# ---------------------------------------------------------------- playbooks del repositorio

REPO_PLAYBOOKS = Path(__file__).resolve().parents[2] / "playbooks"


@pytest.mark.skipif(not REPO_PLAYBOOKS.is_dir(), reason="la carpeta playbooks/ no esta montada")
def test_repository_playbooks_are_valid_and_target_the_new_rules():
    playbooks, errors = orchestrator.load_playbooks(REPO_PLAYBOOKS)
    assert errors == []
    by_name = {p["name"]: p for p in playbooks}
    assert by_name["notify_sudo_failures"]["rule"] == "sudo_repeated_failures"
    assert by_name["notify_su_failures"]["rule"] == "su_failed"
    assert all(a["type"] != "block_ip" for n in ("notify_sudo_failures", "notify_su_failures")
               for a in by_name[n]["actions"])
    alert = {"id": 1, "rule": "sudo_repeated_failures", "severity": "medium", "source_ip": "local",
             "first_event_at": "2026-11-22T18:37:43+00:00", "last_event_at": "x", "event_count": 3,
             "usernames": json.dumps(["marta"])}
    action = by_name["notify_sudo_failures"]["actions"][0]
    message = orchestrator.render(action["params"]["message"], alert)
    assert "marta" in message and "3" in message and len(message) < 500
