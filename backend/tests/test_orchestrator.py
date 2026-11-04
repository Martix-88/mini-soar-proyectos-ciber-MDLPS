"""Tests del motor de orquestacion (Fase 4): carga de playbooks, condiciones y acciones."""

import itertools
import json
import sqlite3
import textwrap
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
import orchestrator

BASE = datetime(2026, 11, 3, 10, 0, 0, tzinfo=timezone(timedelta(hours=1)))
_offsets = itertools.count(1)

BLOCK = """
name: block_ssh_bruteforce
trigger:
  rule: ssh_brute_force
conditions:
  min_severity: high
actions:
  - type: block_ip
    ip: "{{ alert.source_ip }}"
    duration_minutes: 60
"""
NOTIFY = """
name: notify_high_severity
trigger:
  rule: "*"
conditions:
  min_severity: high
actions:
  - type: notify_telegram
    message: "Alerta {{ alert.rule }}: {{ alert.event_count }} eventos desde {{ alert.source_ip }} ({{ alert.usernames }})"
"""
RECORD = """
name: record_incident
trigger:
  rule: "*"
actions:
  - type: record_incident
"""


def write(directory: Path, name: str, text: str) -> None:
    (directory / name).write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")


def failed(seconds, ip="10.0.0.5", user="root"):
    stamp = (BASE + timedelta(seconds=seconds)).isoformat()
    return {
        "message": f"{stamp} LAPTOP sshd[1]: Failed password for {user} from {ip} port 5000 ssh2",
        "log": {"offset": next(_offsets), "file": {"fingerprint": "fp"}},
    }


@pytest.fixture
def pb_dir(tmp_path, monkeypatch):
    d = tmp_path / "playbooks"
    d.mkdir()
    monkeypatch.setenv("PLAYBOOKS_DIR", str(d))
    return d


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "db" / "soar.db"
    monkeypatch.setenv("DATABASE_PATH", str(path))
    return path


@pytest.fixture
def client(db_path, pb_dir):
    with TestClient(main.app) as c:
        yield c


def attack(client, ip="10.0.0.5", start=0, n=5):
    for i in range(n):
        assert client.post("/ingest", json=failed(start + i, ip=ip)).status_code == 200


def query(db_path, sql):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


# ---------------------------------------------------------------- carga y validacion

def test_valid_playbooks_load(pb_dir):
    write(pb_dir, "a.yml", BLOCK)
    write(pb_dir, "b.yaml", RECORD)
    playbooks, errors = orchestrator.load_playbooks(pb_dir)
    assert errors == []
    assert [p["name"] for p in playbooks] == ["block_ssh_bruteforce", "record_incident"]


def test_missing_directory_is_reported_not_fatal(tmp_path):
    playbooks, errors = orchestrator.load_playbooks(tmp_path / "no_existe")
    assert playbooks == [] and len(errors) == 1


@pytest.mark.parametrize(
    "text, fragment",
    [
        ("- esto es una lista", "diccionario"),
        ("name: x\ntrigger: {rule: r}\nactions: []\n", "actions"),
        ("name: X Y\ntrigger: {rule: r}\nactions: [{type: record_incident}]\n", "name"),
        ("name: x\ntrigger: {rule: r}\nactions: [{type: borrar_disco}]\n", "desconocida"),
        ("name: x\ntrigger: {rule: r}\nactions: [{type: record_incident, comando: ls}]\n", "no permitidos"),
        ("name: x\ntrigger: {rule: r}\nactions: [{type: block_ip}]\n", "faltan"),
        ("name: x\ntrigger: {rule: r}\nconditions: {min_severity: enorme}\nactions: [{type: record_incident}]\n",
         "min_severity"),
        ("name: x\ntrigger: {rule: r}\nconditions: {min_event_count: 0}\nactions: [{type: record_incident}]\n",
         "min_event_count"),
        ("name: x\ntrigger: {rule: r}\nactions: [{type: block_ip, ip: '{{ alert.password }}'}]\n", "desconocido"),
        ("name: x\ntrigger: {rule: r}\nactions: [{type: block_ip, ip: '{{ __import__(1) }}'}]\n", "plantilla"),
        ("name: x\ntrigger: {rule: r}\nextra: 1\nactions: [{type: record_incident}]\n", "claves desconocidas"),
        ("name: [unclosed\n", ""),
    ],
)
def test_invalid_playbooks_are_rejected(pb_dir, text, fragment):
    write(pb_dir, "mal.yml", text)
    playbooks, errors = orchestrator.load_playbooks(pb_dir)
    assert playbooks == []
    assert len(errors) == 1 and fragment in errors[0]


def test_one_broken_playbook_does_not_block_the_others(pb_dir):
    write(pb_dir, "a_mal.yml", "name: x\nactions: 5\n")
    write(pb_dir, "b_bien.yml", RECORD)
    playbooks, errors = orchestrator.load_playbooks(pb_dir)
    assert [p["name"] for p in playbooks] == ["record_incident"]
    assert len(errors) == 1


def test_duplicate_names_are_rejected(pb_dir):
    write(pb_dir, "a.yml", RECORD)
    write(pb_dir, "b.yml", RECORD)
    playbooks, errors = orchestrator.load_playbooks(pb_dir)
    assert len(playbooks) == 1 and "repetido" in errors[0]


def test_unsafe_yaml_tags_are_not_executed(pb_dir, tmp_path):
    """Una etiqueta !!python/... no debe ejecutar nada: se comprueba que no se crea la carpeta que pediria."""
    marker = tmp_path / "ejecutado"
    write(pb_dir, "evil.yml", f"name: !!python/object/apply:os.mkdir ['{marker}']\n")
    playbooks, errors = orchestrator.load_playbooks(pb_dir)
    assert playbooks == [] and len(errors) == 1
    assert not marker.exists()


def test_oversized_file_is_rejected(pb_dir):
    (pb_dir / "grande.yml").write_text("name: x\n" + "#" * (orchestrator.MAX_FILE_BYTES + 1), encoding="utf-8")
    playbooks, errors = orchestrator.load_playbooks(pb_dir)
    assert playbooks == [] and "grande" in errors[0]


# ---------------------------------------------------------------- flujo completo

def test_attack_runs_all_matching_playbooks(client, db_path, pb_dir):
    write(pb_dir, "block.yml", BLOCK)
    write(pb_dir, "notify.yml", NOTIFY)
    write(pb_dir, "record.yml", RECORD)
    attack(client)
    rows = query(db_path, "SELECT playbook, action_type, status FROM action_log ORDER BY id")
    assert sorted(rows) == [
        ("block_ssh_bruteforce", "block_ip", "simulated"),
        ("notify_high_severity", "notify_telegram", "simulated"),
        ("record_incident", "record_incident", "done"),
    ]
    incidents = query(db_path, "SELECT alert_id, playbook, summary FROM incidents")
    assert incidents == [(1, "record_incident", "ssh_brute_force desde 10.0.0.5 (5 eventos)")]


def test_templates_are_filled_from_the_alert(client, db_path, pb_dir):
    write(pb_dir, "block.yml", BLOCK)
    write(pb_dir, "notify.yml", NOTIFY)
    attack(client, ip="203.0.113.9")
    params = dict(query(db_path, "SELECT action_type, params FROM action_log"))
    assert json.loads(params["block_ip"])["ip"] == "203.0.113.9"
    assert "5 eventos desde 203.0.113.9 (root)" in json.loads(params["notify_telegram"])["message"]


def test_no_attack_no_actions(client, db_path, pb_dir):
    write(pb_dir, "record.yml", RECORD)
    attack(client, n=4)
    assert query(db_path, "SELECT COUNT(*) FROM action_log") == [(0,)]


def test_sustained_attack_runs_playbooks_once(client, db_path, pb_dir):
    write(pb_dir, "record.yml", RECORD)
    attack(client, n=9)
    assert query(db_path, "SELECT COUNT(*) FROM incidents") == [(1,)]


def test_new_attack_after_a_pause_runs_again(client, db_path, pb_dir):
    write(pb_dir, "record.yml", RECORD)
    attack(client, start=0)
    attack(client, start=600)
    assert query(db_path, "SELECT COUNT(*) FROM incidents") == [(2,)]


def test_conditions_filter_playbooks(client, db_path, pb_dir):
    write(pb_dir, "critico.yml", """
        name: only_critical
        trigger: {rule: ssh_brute_force}
        conditions: {min_severity: critical}
        actions: [{type: record_incident}]
    """)
    write(pb_dir, "otra_regla.yml", """
        name: other_rule
        trigger: {rule: port_scan}
        actions: [{type: record_incident}]
    """)
    write(pb_dir, "muchos.yml", """
        name: many_events
        trigger: {rule: ssh_brute_force}
        conditions: {min_event_count: 50}
        actions: [{type: record_incident}]
    """)
    attack(client)
    assert query(db_path, "SELECT COUNT(*) FROM action_log") == [(0,)]


def test_loopback_is_never_blocked(client, db_path, pb_dir):
    write(pb_dir, "block.yml", BLOCK)
    attack(client, ip="127.0.0.1")
    status, detail = query(db_path, "SELECT status, detail FROM action_log")[0]
    assert status == "skipped" and "protegida" in detail


def test_never_block_list_from_environment(client, db_path, pb_dir, monkeypatch):
    monkeypatch.setenv("NEVER_BLOCK_IPS", "192.0.2.1, 10.0.0.5")
    write(pb_dir, "block.yml", BLOCK)
    attack(client)
    assert query(db_path, "SELECT status FROM action_log") == [("skipped",)]


def test_failing_action_does_not_stop_the_rest(client, db_path, pb_dir, monkeypatch):
    def boom(conn, alert, playbook, params):
        raise RuntimeError("fallo simulado")

    monkeypatch.setitem(orchestrator.ACTIONS, "block_ip", boom)
    write(pb_dir, "block.yml", BLOCK)
    write(pb_dir, "record.yml", RECORD)
    attack(client)
    rows = dict(query(db_path, "SELECT action_type, status FROM action_log"))
    assert rows == {"block_ip": "failed", "record_incident": "done"}
    assert query(db_path, "SELECT COUNT(*) FROM alerts") == [(1,)]


def test_orchestrator_crash_does_not_lose_the_alert(client, db_path, pb_dir, monkeypatch):
    def boom(conn, alert_id):
        raise RuntimeError("fallo simulado")

    monkeypatch.setattr(main.orchestrator, "run", boom)
    write(pb_dir, "record.yml", RECORD)
    attack(client)
    assert query(db_path, "SELECT COUNT(*) FROM alerts") == [(1,)]


def test_playbook_is_not_repeated_for_the_same_alert(client, db_path, pb_dir):
    write(pb_dir, "record.yml", RECORD)
    attack(client)
    conn = sqlite3.connect(db_path)
    assert orchestrator.run(conn, 1) == []  # ya se ejecuto para la alerta 1
    conn.close()
    assert query(db_path, "SELECT COUNT(*) FROM incidents") == [(1,)]


def test_missing_playbooks_folder_does_not_break_ingest(db_path, tmp_path, monkeypatch):
    monkeypatch.setenv("PLAYBOOKS_DIR", str(tmp_path / "no_existe"))
    with TestClient(main.app) as c:
        attack(c)
    assert query(db_path, "SELECT COUNT(*) FROM alerts") == [(1,)]
    assert query(db_path, "SELECT COUNT(*) FROM action_log") == [(0,)]


def test_edited_playbooks_apply_without_restart(client, db_path, pb_dir):
    attack(client, start=0)  # sin playbooks: nada
    assert query(db_path, "SELECT COUNT(*) FROM incidents") == [(0,)]
    write(pb_dir, "record.yml", RECORD)
    attack(client, start=600)
    assert query(db_path, "SELECT COUNT(*) FROM incidents") == [(1,)]


def test_tables_are_created_on_an_existing_database(db_path, pb_dir):
    db_path.parent.mkdir(parents=True)
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE raw_events (id INTEGER PRIMARY KEY AUTOINCREMENT, event_key TEXT NOT NULL UNIQUE, "
                 "received_at TEXT NOT NULL, raw_data TEXT NOT NULL, processed INTEGER NOT NULL DEFAULT 0)")
    conn.commit()
    conn.close()
    with TestClient(main.app):
        pass
    names = {r[0] for r in query(db_path, "SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"incidents", "action_log", "alerts"} <= names


@pytest.mark.parametrize("bad_ip", ["no-es-una-ip", "999.1.1.1", "10.0.0.1; rm -rf /"])
def test_block_ip_rejects_invalid_addresses(bad_ip):
    with pytest.raises(ValueError):
        orchestrator._block_ip(None, {}, "p", {"ip": bad_ip})


@pytest.mark.parametrize("minutes", [0, -5, 10081, "60", 1.5])
def test_block_ip_rejects_invalid_durations(minutes):
    with pytest.raises(ValueError):
        orchestrator._block_ip(None, {}, "p", {"ip": "203.0.113.9", "duration_minutes": minutes})


def test_attacker_controlled_username_is_only_data(client, db_path, pb_dir):
    """Un usuario con texto de plantilla en el log se sustituye una sola vez y no se vuelve a interpretar."""
    write(pb_dir, "notify.yml", NOTIFY)
    for i in range(5):
        assert client.post("/ingest", json=failed(i, user="{{alert.rule}}")).status_code == 200
    message = json.loads(query(db_path, "SELECT params FROM action_log")[0][0])["message"]
    assert "({{alert.rule}})" in message
