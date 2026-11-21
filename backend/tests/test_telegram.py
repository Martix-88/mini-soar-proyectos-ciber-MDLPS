# ruff: noqa: F811  (los fixtures client/db_path/pb_dir se importan de test_orchestrator)
"""Tests de la notificacion real a Telegram (Fase 5). Nunca se contacta con la red real."""

import io
import urllib.error
import urllib.parse

import pytest
from test_orchestrator import NOTIFY, attack, client, db_path, pb_dir, query, write  # noqa: F401

import orchestrator

TOKEN = "123456:SECRETO-DE-PRUEBA"


class FakeResponse(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")


def test_without_credentials_it_stays_simulated(client, db_path, pb_dir, monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    write(pb_dir, "notify.yml", NOTIFY)
    attack(client)
    assert query(db_path, "SELECT status FROM action_log") == [("simulated",)]


def test_real_send_goes_through_the_sender(client, db_path, pb_dir, configured, monkeypatch):
    sent = []
    monkeypatch.setattr(orchestrator, "_send_telegram", lambda t, c, m: sent.append((t, c, m)))
    write(pb_dir, "notify.yml", NOTIFY)
    attack(client)
    assert query(db_path, "SELECT status FROM action_log") == [("done",)]
    assert len(sent) == 1 and sent[0][0] == TOKEN and sent[0][1] == "42"
    assert "ssh_brute_force" in sent[0][2] and "10.0.0.5" in sent[0][2]


def test_failed_send_is_logged_without_the_token(client, db_path, pb_dir, configured, monkeypatch):
    def boom(token, chat_id, text):
        raise RuntimeError("Telegram rechazo el mensaje: HTTP 401")
    monkeypatch.setattr(orchestrator, "_send_telegram", boom)
    write(pb_dir, "notify.yml", NOTIFY)
    attack(client)
    status, detail = query(db_path, "SELECT status, detail FROM action_log")[0]
    assert status == "failed" and TOKEN not in detail


def test_send_builds_a_plain_text_request(monkeypatch):
    seen = {}

    def fake_urlopen(url, data=None, timeout=None):
        seen.update(url=url, data=urllib.parse.parse_qs(data.decode()), timeout=timeout)
        return FakeResponse(b"{}")

    monkeypatch.setattr(orchestrator.urllib.request, "urlopen", fake_urlopen)
    orchestrator._send_telegram(TOKEN, "42", "<b>hola</b> & mas")
    assert seen["url"] == f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    assert seen["data"] == {"chat_id": ["42"], "text": ["<b>hola</b> & mas"]}  # sin parse_mode
    assert seen["timeout"] == orchestrator.TELEGRAM_TIMEOUT


@pytest.mark.parametrize("error", [
    urllib.error.HTTPError(f"https://api.telegram.org/bot{TOKEN}/sendMessage", 401, "x", {}, None),
    urllib.error.URLError(f"fallo con {TOKEN}"),
    TimeoutError(f"timeout {TOKEN}"),
])
def test_network_errors_never_leak_the_token(monkeypatch, error):
    def boom(*args, **kwargs):
        raise error
    monkeypatch.setattr(orchestrator.urllib.request, "urlopen", boom)
    with pytest.raises(RuntimeError) as info:
        orchestrator._send_telegram(TOKEN, "42", "hola")
    assert TOKEN not in str(info.value)


def test_long_messages_are_truncated(client, db_path, pb_dir, configured, monkeypatch):
    sent = []
    monkeypatch.setattr(orchestrator, "_send_telegram", lambda t, c, m: sent.append(m))
    status, _ = orchestrator._notify_telegram(None, {}, "p", {"message": "x" * 900})
    assert status == "done" and len(sent[0]) == 500
