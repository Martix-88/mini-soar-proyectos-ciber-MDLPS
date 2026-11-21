"""Tests del agente de bloqueo con un iptables simulado (no toca el firewall real)."""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import blocker  # noqa: E402

UTC_ = timezone.utc


class FakeFirewall:
    def __init__(self):
        self.rules: list[str] = []
        self.reports: list[tuple] = []
        self.report_ok = True

    def iptables(self, *args, check=True):
        class R:
            returncode = 0
        r = R()
        if args[0] == "-C":
            r.returncode = 0 if args[3] in self.rules else 1
        elif args[0] == "-A":
            self.rules.append(args[3])
        elif args[0] == "-D":
            self.rules.remove(args[3])
        elif args[0] == "-F":
            self.rules.clear()
        return r

    def report(self, block_id, status, detail):
        if self.report_ok:
            self.reports.append((block_id, status))
        return self.report_ok


@pytest.fixture
def fw(monkeypatch):
    fake = FakeFirewall()
    monkeypatch.setattr(blocker, "iptables", fake.iptables)
    monkeypatch.setattr(blocker, "report", fake.report)
    monkeypatch.delenv("NEVER_BLOCK_IPS", raising=False)
    return fake


@pytest.mark.parametrize("ip", ["127.0.0.1", "0.0.0.0", "224.0.0.1", "169.254.1.1", "::1", "2001:db8::1", "abc", "1.2.3.4; rm -rf /"])
def test_validate_rejects_unsafe_addresses(ip):
    with pytest.raises(ValueError):
        blocker.validate(ip)


def test_validate_honours_never_block(monkeypatch):
    monkeypatch.setenv("NEVER_BLOCK_IPS", "192.168.1.10")
    with pytest.raises(ValueError):
        blocker.validate("192.168.1.10")
    assert blocker.validate("192.168.1.11") == "192.168.1.11"


def test_apply_is_idempotent_and_remove_cleans_up(fw):
    blocker.apply_block("203.0.113.9")
    blocker.apply_block("203.0.113.9")
    assert fw.rules == ["203.0.113.9"]
    blocker.remove_block("203.0.113.9")
    assert fw.rules == []


def test_pending_block_is_applied_and_reported(fw):
    agent = blocker.Agent()
    agent.step([{"id": 1, "ip": "203.0.113.9", "duration_minutes": 5, "status": "pending"}])
    assert fw.rules == ["203.0.113.9"] and fw.reports == [(1, "active")]


def test_unsafe_pending_block_is_refused(fw):
    agent = blocker.Agent()
    agent.step([{"id": 1, "ip": "127.0.0.1", "duration_minutes": 5, "status": "pending"}])
    assert fw.rules == [] and fw.reports == [(1, "failed")]


def test_expired_block_is_removed_even_without_backend(fw):
    agent = blocker.Agent()
    agent.step([{"id": 1, "ip": "203.0.113.9", "duration_minutes": 5, "status": "pending"}])
    ip, _ = agent.known[1]
    agent.known[1] = (ip, datetime.now(UTC_) - timedelta(seconds=1))
    fw.report_ok = False
    agent.step(None)  # backend caido
    assert fw.rules == [] and agent.to_report == [(1, "expired", "retirado por caducidad")]
    fw.report_ok = True
    agent.step(None)  # vuelve el backend: el aviso se entrega
    assert fw.reports[-1] == (1, "expired") and agent.to_report == []


def test_unreported_activation_is_retried(fw):
    fw.report_ok = False
    agent = blocker.Agent()
    agent.step([{"id": 1, "ip": "203.0.113.9", "duration_minutes": 5, "status": "pending"}])
    assert agent.to_report and fw.rules == ["203.0.113.9"]
    fw.report_ok = True
    agent.step(None)
    assert fw.reports == [(1, "active")]


def test_restore_rebuilds_active_blocks_only(fw):
    fw.rules = ["198.51.100.7"]  # regla huerfana de una ejecucion anterior
    soon = (datetime.now(UTC_) + timedelta(minutes=5)).isoformat()
    past = (datetime.now(UTC_) - timedelta(minutes=5)).isoformat()
    agent = blocker.Agent()
    agent.restore([
        {"id": 1, "ip": "203.0.113.9", "status": "active", "expires_at": soon},
        {"id": 2, "ip": "203.0.113.10", "status": "active", "expires_at": past},
        {"id": 3, "ip": "203.0.113.11", "status": "pending", "expires_at": None},
    ])
    assert fw.rules == ["203.0.113.9"] and list(agent.known) == [1]
