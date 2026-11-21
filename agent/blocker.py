#!/usr/bin/env python3
"""
Agente de bloqueo de Mini-SOAR (Fase 5). Corre en el HOST (Ubuntu/WSL), no en Docker.

Un contenedor no ve el firewall de la distro (comprobado el 21/11/2026), asi que este agente
aplica el bloqueo real. Cada pocos segundos pregunta al backend por los bloqueos pendientes
(GET /agent/blocks), los aplica con iptables, avisa del resultado (POST /agent/blocks/<id>)
y retira las reglas cuando caduca su tiempo.

Seguridad:
  - Solo libreria estandar. No usa shell: iptables se invoca con una lista de argumentos.
  - Solo toca la cadena propia MINISOAR (enlazada desde INPUT). Nunca otras reglas.
  - Revalida cada IP (es la ultima barrera): IPv4 valida, nunca loopback, sin especificar,
    multicast, enlace local, ni las de NEVER_BLOCK_IPS.
  - Necesita root (sudo) porque iptables lo exige. Revisa este fichero antes de lanzarlo.

Uso (desde la raiz del repo, en Ubuntu):
    sudo AGENT_TOKEN=... NEVER_BLOCK_IPS=1.2.3.4 python3 agent/blocker.py
    sudo python3 agent/blocker.py --cleanup     # elimina la cadena y todas sus reglas
"""

import ipaddress
import json
import logging
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

UTC_ = timezone.utc
CHAIN = "MINISOAR"
BACKEND_URL = os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
POLL_SECONDS = float(os.getenv("AGENT_POLL_SECONDS", "2"))
HTTP_TIMEOUT = 5
IPTABLES = os.getenv("IPTABLES_BIN", "iptables")

log = logging.getLogger("soar-agent")


def never_block() -> set[str]:
    return {p.strip() for p in os.getenv("NEVER_BLOCK_IPS", "").split(",") if p.strip()}


def iptables(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run([IPTABLES, "-w", *args], capture_output=True, text=True, timeout=15, check=check)


def rule_exists(ip: str) -> bool:
    return iptables("-C", CHAIN, "-s", ip, "-j", "DROP", check=False).returncode == 0


def validate(ip_text: str) -> str:
    """Devuelve la IP normalizada o lanza ValueError si no se debe bloquear."""
    ip = ipaddress.ip_address(ip_text)
    if ip.version != 4:
        raise ValueError("solo se admiten direcciones IPv4")
    if ip.is_loopback or ip.is_unspecified or ip.is_multicast or ip.is_link_local or str(ip) in never_block():
        raise ValueError(f"IP protegida: {ip}")
    return str(ip)


def ensure_chain() -> None:
    iptables("-N", CHAIN, check=False)  # si ya existe, falla sin consecuencias
    if iptables("-C", "INPUT", "-j", CHAIN, check=False).returncode != 0:
        iptables("-I", "INPUT", "1", "-j", CHAIN)


def apply_block(ip_text: str) -> None:
    ip = validate(ip_text)
    if not rule_exists(ip):
        iptables("-A", CHAIN, "-s", ip, "-j", "DROP")


def remove_block(ip_text: str) -> None:
    ip = str(ipaddress.ip_address(ip_text))
    while rule_exists(ip):
        iptables("-D", CHAIN, "-s", ip, "-j", "DROP")


def cleanup() -> None:
    iptables("-D", "INPUT", "-j", CHAIN, check=False)
    iptables("-F", CHAIN, check=False)
    iptables("-X", CHAIN, check=False)


def call(method: str, path: str, body: dict | None = None) -> dict:
    headers = {"Content-Type": "application/json"}
    token = os.getenv("AGENT_TOKEN", "")
    if token:
        headers["X-Agent-Token"] = token
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BACKEND_URL + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:  # noqa: S310 (URL fija, configurada por el operador)
        return json.loads(resp.read())


def parse_time(text: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(text) if text else None
    except ValueError:
        return None


def report(block_id: int, status: str, detail: str) -> bool:
    """Avisa al backend. False si no se pudo (se reintentara)."""
    try:
        call("POST", f"/agent/blocks/{block_id}", {"status": status, "detail": detail})
        return True
    except urllib.error.HTTPError as exc:
        # 404/409: el backend ya no espera este aviso; reintentar no sirve.
        log.warning("el backend rechazo el aviso %s de %s: %s", status, block_id, exc.code)
        return exc.code in (404, 409)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        log.warning("backend no disponible al avisar de %s: %s", block_id, exc)
        return False


class Agent:
    def __init__(self) -> None:
        self.known: dict[int, tuple[str, datetime]] = {}  # id -> (ip, caducidad) de lo aplicado
        self.to_report: list[tuple[int, str, str]] = []   # avisos que no llegaron

    def restore(self, open_blocks: list[dict]) -> None:
        """Tras (re)iniciar: deja el firewall exactamente como dicen los bloqueos activos."""
        iptables("-F", CHAIN)
        for blk in open_blocks:
            expires = parse_time(blk.get("expires_at"))
            if blk["status"] == "active" and expires and expires > datetime.now(UTC_):
                try:
                    apply_block(blk["ip"])
                    self.known[blk["id"]] = (blk["ip"], expires)
                except Exception as exc:
                    log.error("no se pudo restaurar el bloqueo %s: %s", blk["id"], exc)

    def step(self, open_blocks: list[dict] | None) -> None:
        now = datetime.now(UTC_)
        # 1) Caducidades: se retiran aunque el backend no responda.
        for block_id, (ip, expires) in list(self.known.items()):
            if expires <= now:
                try:
                    remove_block(ip)
                    self.to_report.append((block_id, "expired", "retirado por caducidad"))
                    log.info("bloqueo %s retirado: %s", block_id, ip)
                except Exception as exc:
                    self.to_report.append((block_id, "failed", f"no se pudo retirar: {exc}"[:300]))
                    log.error("no se pudo retirar %s: %s", ip, exc)
                del self.known[block_id]
        # 2) Avisos pendientes.
        self.to_report = [r for r in self.to_report if not report(*r)]
        # 3) Peticiones nuevas.
        for blk in open_blocks or []:
            if blk["status"] != "pending":
                continue
            try:
                apply_block(blk["ip"])
            except Exception as exc:
                log.error("no se pudo bloquear %s: %s", blk["ip"], exc)
                if not report(blk["id"], "failed", str(exc)[:300]):
                    self.to_report.append((blk["id"], "failed", str(exc)[:300]))
                continue
            expires = datetime.now(UTC_).timestamp() + blk["duration_minutes"] * 60
            self.known[blk["id"]] = (blk["ip"], datetime.fromtimestamp(expires, UTC_))
            log.info("bloqueo %s aplicado: %s durante %s min", blk["id"], blk["ip"], blk["duration_minutes"])
            if not report(blk["id"], "active", f"aplicado en iptables ({CHAIN})"):
                self.to_report.append((blk["id"], "active", f"aplicado en iptables ({CHAIN})"))

    def fetch(self) -> list[dict] | None:
        try:
            return call("GET", "/agent/blocks")["blocks"]
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError) as exc:
            log.warning("backend no disponible: %s", exc)
            return None


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if os.geteuid() != 0:
        print("Este agente necesita root (sudo) para usar iptables.", file=sys.stderr)
        return 1
    if "--cleanup" in sys.argv:
        cleanup()
        print(f"Cadena {CHAIN} eliminada.")
        return 0
    ensure_chain()
    agent = Agent()
    first = agent.fetch()
    if first is not None:  # sin backend no se toca el firewall: se conservan las reglas que haya
        agent.restore(first)
    log.info("agente listo (cadena %s, backend %s)", CHAIN, BACKEND_URL)
    try:
        while True:
            agent.step(agent.fetch())
            time.sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        log.info("agente detenido; las reglas siguen activas hasta que caduquen o hagas --cleanup")
    return 0


if __name__ == "__main__":
    sys.exit(main())
