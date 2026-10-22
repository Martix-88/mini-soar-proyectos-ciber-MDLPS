"""
Normalizador (Fase 2): convierte un evento de Filebeat en un evento normalizado.

Filebeat sin Elasticsearch NO trae campos parseados (DEC-002 revisada): la informacion
util (hora real, programa, usuario, IP) esta dentro del campo 'message'. Aqui se
extrae con expresiones regulares escritas a partir de lineas reales de sshd
(ver test_normalizer.py).

Solo se normalizan los eventos que importan para la deteccion de fuerza bruta.
El resto (pam_unix, 'Connection closed', etc.) se descartan aqui, pero siguen
guardados en raw_events. Asi un intento fallido no cuenta dos veces: en las
lineas reales, cada fallo genera ademas una linea pam_unix con la misma informacion.
"""

import ipaddress
import re
from datetime import datetime, timezone
from typing import Any

# '2026-10-21T18:43:15.323030+02:00 HOST sshd[1213]: <mensaje>'
SYSLOG_RE = re.compile(
    r"^(?P<ts>\S+) (?P<host>\S+) (?P<program>[^\s\[:]+)(?:\[(?P<pid>\d+)\])?: (?P<msg>.*)$"
)

# Nombres de usuario: pueden llevar espacios, por eso '.+?' hasta ' from '.
FAILED_RE = re.compile(
    r"^Failed (?P<method>\S+) for (?P<invalid>invalid user )?(?P<user>.+?) "
    r"from (?P<ip>\S+) port (?P<port>\d+)\b"
)
INVALID_USER_RE = re.compile(r"^Invalid user (?P<user>.+?) from (?P<ip>\S+) port (?P<port>\d+)\b")
ACCEPTED_RE = re.compile(
    r"^Accepted (?P<method>\S+) for (?P<user>.+?) from (?P<ip>\S+) port (?P<port>\d+)\b"
)

# Severidad por tipo de evento (decision de diseno; la severidad de las ALERTAS se decide en la Fase 3).
SEVERITY = {"ssh_failed_login": "low", "ssh_invalid_user": "low", "ssh_login_success": "info"}


def _valid_ip(value: str) -> str | None:
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


def _to_utc_iso(ts: str) -> str | None:
    try:
        parsed = datetime.fromisoformat(ts)
    except ValueError:
        return None
    if parsed.tzinfo is None:  # sin zona horaria: no se puede asegurar la hora
        return None
    return parsed.astimezone(timezone.utc).isoformat()


def normalize(event: dict[str, Any]) -> dict[str, Any] | None:
    """
    Devuelve el evento normalizado, o None si no es un evento SSH que nos interese
    (o si no se puede interpretar de forma fiable).
    """
    message = event.get("message")
    if not isinstance(message, str):
        return None
    m = SYSLOG_RE.match(message.strip())
    if not m or m.group("program") != "sshd":
        return None
    timestamp = _to_utc_iso(m.group("ts"))
    if timestamp is None:
        return None

    body = m.group("msg")
    event_type = None
    fields: dict[str, Any] = {}

    if (r := FAILED_RE.match(body)) is not None:
        event_type = "ssh_failed_login"
        fields = {"method": r.group("method"), "invalid_user": r.group("invalid") is not None}
    elif (r := INVALID_USER_RE.match(body)) is not None:
        event_type = "ssh_invalid_user"
        fields = {"invalid_user": True}
    elif (r := ACCEPTED_RE.match(body)) is not None:
        event_type = "ssh_login_success"
        fields = {"method": r.group("method")}
    if event_type is None:
        return None

    source_ip = _valid_ip(r.group("ip"))
    if source_ip is None:
        return None
    return {
        "timestamp": timestamp,
        "source_ip": source_ip,
        "event_type": event_type,
        "severity": SEVERITY[event_type],
        "username": r.group("user"),
        "port": int(r.group("port")),
        "host": m.group("host"),
        "pid": int(m.group("pid")) if m.group("pid") else None,
        **fields,
    }