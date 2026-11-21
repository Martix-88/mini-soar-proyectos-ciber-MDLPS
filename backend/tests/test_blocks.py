# ruff: noqa: F811  (los fixtures client/db_path/pb_dir se importan de test_orchestrator)
"""Tests de los bloqueos reales (Fase 5): peticion, API del agente y ciclo de vida."""

import sqlite3
from datetime import datetime, timedelta

import pytest
from test_orchestrator import BLOCK, attack, client, db_path, pb_dir, query, write  # noqa: F401

import blocks
import orchestrator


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


# ---------------------------------------------------------------- avisos por Telegram

@pytest.fixture
def sent(monkeypatch):
    """Telegram configurado y envio simulado: recoge los mensajes."""
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:token-de-prueba")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    messages = []
    monkeypatch.setattr(orchestrator, "_send_telegram", lambda t, c, m: messages.append(m))
    return messages


def test_telegram_tells_when_the_block_is_applied_and_lifted(client, pb_dir, agent_mode, sent):
    write(pb_dir, "block.yml", BLOCK)
    attack(client)
    assert sent == []  # la peticion pendiente no se anuncia como bloqueo
    client.post("/agent/blocks/1", json={"status": "active"})
    assert len(sent) == 1 and "aplicado" in sent[0] and "10.0.0.5" in sent[0] and "60 min" in sent[0]
    client.post("/agent/blocks/1", json={"status": "expired"})
    assert len(sent) == 2 and "retirado" in sent[1] and "10.0.0.5" in sent[1]


def test_telegram_reports_a_failed_block(client, pb_dir, agent_mode, sent):
    write(pb_dir, "block.yml", BLOCK)
    attack(client)
    client.post("/agent/blocks/1", json={"status": "failed", "detail": "iptables: sin permiso"})
    assert len(sent) == 1 and "Fallo" in sent[0] and "sin permiso" in sent[0]


def test_no_message_for_rejected_transitions(client, pb_dir, agent_mode, sent):
    write(pb_dir, "block.yml", BLOCK)
    attack(client)
    assert client.post("/agent/blocks/1", json={"status": "expired"}).status_code == 409
    assert client.post("/agent/blocks/99", json={"status": "active"}).status_code == 404
    assert sent == []


def test_no_message_without_telegram_credentials(client, pb_dir, agent_mode, monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    calls = []
    monkeypatch.setattr(orchestrator, "_send_telegram", lambda *a: calls.append(a))
    write(pb_dir, "block.yml", BLOCK)
    attack(client)
    assert client.post("/agent/blocks/1", json={"status": "active"}).status_code == 200
    assert calls == []


def test_telegram_failure_does_not_undo_the_block(client, db_path, pb_dir, agent_mode, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:token-de-prueba")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")

    def boom(token, chat_id, text):
        raise RuntimeError("no se pudo contactar con Telegram: URLError")
    monkeypatch.setattr(orchestrator, "_send_telegram", boom)
    write(pb_dir, "block.yml", BLOCK)
    attack(client)
    assert client.post("/agent/blocks/1", json={"status": "active"}).status_code == 200
    assert query(db_path, "SELECT status FROM blocks") == [("active",)]


def test_block_message_texts_are_plain_and_safe():
    info = {"id": 1, "ip": "203.0.113.9", "duration_minutes": 2, "expires_at": "2026-11-21T14:30:00+00:00"}
    assert "14:30 UTC" in blocks.telegram_text(info, "active")
    assert blocks.telegram_text({**info, "expires_at": None}, "active").count("?") == 1  # no rompe sin fecha
    assert len(blocks.telegram_text(info, "failed", "x" * 1000)) < 400
