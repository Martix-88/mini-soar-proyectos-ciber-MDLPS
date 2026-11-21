"""Tests de los bloqueos reales (Fase 5): peticion, API del agente y ciclo de vida."""

import sqlite3
from datetime import datetime, timedelta

import pytest

import blocks
from test_orchestrator import BLOCK, attack, client, db_path, pb_dir, query, write  # noqa: F401


@pytest.fixture
def agent_mode(monkeypatch):
    monkeypatch.setenv("BLOCK_MODE", "agent")


def test_default_mode_is_still_simulated(client, db_path, pb_dir):
    write(pb_dir, "block.yml", BLOCK)
    attack(client)
    assert query(db_path, "SELECT status FROM action_log") == [("simulated",)]
    assert query(db_path, "SELECT COUNT(*) FROM blocks") == [(0,)]


def test_agent_mode_registers_a_pending_block(client, db_path, pb_dir, agent_mode):
    write(pb_dir, "block.yml", BLOCK)
    attack(client)
    assert query(db_path, "SELECT status, detail FROM action_log")[0][0] == "done"
    assert query(db_path, "SELECT alert_id, ip, duration_minutes, status FROM blocks") == [
        (1, "10.0.0.5", 60, "pending")
    ]


def test_protected_ips_never_create_a_block(client, db_path, pb_dir, agent_mode, monkeypatch):
    monkeypatch.setenv("NEVER_BLOCK_IPS", "10.0.0.5")
    write(pb_dir, "block.yml", BLOCK)
    attack(client)
    attack(client, ip="127.0.0.1")
    assert sorted(query(db_path, "SELECT status FROM action_log")) == [("skipped",), ("skipped",)]
    assert query(db_path, "SELECT COUNT(*) FROM blocks") == [(0,)]


def test_second_request_for_the_same_ip_is_skipped(client, db_path, pb_dir, agent_mode):
    write(pb_dir, "block.yml", BLOCK)
    attack(client)
    attack(client, start=300)  # otra rafaga, mismo atacante, el bloqueo sigue pendiente
    assert query(db_path, "SELECT COUNT(*) FROM blocks") == [(1,)]
    assert sorted(query(db_path, "SELECT status FROM action_log")) == [("done",), ("skipped",)]


def test_agent_lists_open_blocks(client, pb_dir, agent_mode):
    write(pb_dir, "block.yml", BLOCK)
    attack(client)
    items = client.get("/agent/blocks").json()["blocks"]
    assert [(b["ip"], b["status"], b["duration_minutes"]) for b in items] == [("10.0.0.5", "pending", 60)]


def test_full_lifecycle_pending_active_expired(client, db_path, pb_dir, agent_mode):
    write(pb_dir, "block.yml", BLOCK)
    attack(client)
    assert client.post("/agent/blocks/1", json={"status": "active", "detail": "ok"}).status_code == 200
    applied, expires = query(db_path, "SELECT applied_at, expires_at FROM blocks")[0]
    assert datetime.fromisoformat(expires) - datetime.fromisoformat(applied) == timedelta(minutes=60)
    assert client.get("/agent/blocks").json()["blocks"][0]["status"] == "active"
    assert client.post("/agent/blocks/1", json={"status": "expired"}).status_code == 200
    assert query(db_path, "SELECT status, released_at IS NOT NULL FROM blocks") == [("expired", 1)]
    assert client.get("/agent/blocks").json()["blocks"] == []


def test_ip_can_be_blocked_again_after_expiry(client, db_path, pb_dir, agent_mode):
    write(pb_dir, "block.yml", BLOCK)
    attack(client)
    client.post("/agent/blocks/1", json={"status": "active"})
    client.post("/agent/blocks/1", json={"status": "expired"})
    attack(client, start=900)
    assert query(db_path, "SELECT id, status FROM blocks ORDER BY id") == [(1, "expired"), (2, "pending")]


def test_pending_block_can_fail(client, db_path, pb_dir, agent_mode):
    write(pb_dir, "block.yml", BLOCK)
    attack(client)
    assert client.post("/agent/blocks/1", json={"status": "failed", "detail": "x" * 1000}).status_code == 200
    status, detail = query(db_path, "SELECT status, detail FROM blocks")[0]
    assert status == "failed" and len(detail) == 300


@pytest.mark.parametrize("first,second", [("expired", None), ("active", "active"), ("active", "pending")])
def test_invalid_transitions_are_rejected(client, pb_dir, agent_mode, first, second):
    write(pb_dir, "block.yml", BLOCK)
    attack(client)
    if second is None:
        assert client.post("/agent/blocks/1", json={"status": first}).status_code == 409
    else:
        assert client.post("/agent/blocks/1", json={"status": first}).status_code == 200
        assert client.post("/agent/blocks/1", json={"status": second}).status_code == 409


def test_finished_blocks_cannot_change(client, pb_dir, agent_mode):
    write(pb_dir, "block.yml", BLOCK)
    attack(client)
    client.post("/agent/blocks/1", json={"status": "failed"})
    assert client.post("/agent/blocks/1", json={"status": "active"}).status_code == 409


def test_unknown_block_is_404(client):
    assert client.post("/agent/blocks/99", json={"status": "active"}).status_code == 404


def test_agent_token_is_required_when_configured(client, pb_dir, agent_mode, monkeypatch):
    monkeypatch.setenv("AGENT_TOKEN", "secreto")
    write(pb_dir, "block.yml", BLOCK)
    attack(client)
    assert client.get("/agent/blocks").status_code == 401
    assert client.get("/agent/blocks", headers={"X-Agent-Token": "mal"}).status_code == 401
    assert client.post("/agent/blocks/1", json={"status": "active"}).status_code == 401
    assert client.get("/agent/blocks", headers={"X-Agent-Token": "secreto"}).status_code == 200


def test_request_block_validates_input(db_path):
    conn = sqlite3.connect(db_path if db_path.exists() else ":memory:")
    blocks.init_schema(conn)
    with pytest.raises(ValueError):
        blocks.request_block(conn, 1, "no-es-ip", 60)
    with pytest.raises(ValueError):
        blocks.request_block(conn, 1, "203.0.113.9", 0)
    with pytest.raises(ValueError):
        blocks.request_block(conn, 1, "203.0.113.9", 10081)
    assert conn.execute("SELECT COUNT(*) FROM blocks").fetchone() == (0,)
