"""
Normalizador (Fase 2): convierte un evento de Filebeat en un evento normalizado.

Filebeat sin Elasticsearch NO trae campos parseados (DEC-002 revisada): la informacion
util (hora real, programa, usuario, IP) esta dentro del campo 'message'. Aqui se
extrae con expresiones regulares escritas a partir de lineas reales de sshd
(ver test_normalizer.py).

Solo se normalizan los eventos que importan para la deteccion: los de sshd (fuerza
bruta) y los fallos de privilegios de sudo y su (Fase 3, DEC-018). El resto (pam_unix,
'Connection closed', sesiones, etc.) se descartan aqui, pero siguen guardados en
raw_events. Asi un intento fallido no cuenta dos veces: en las lineas reales, cada
fallo genera ademas una linea pam_unix con la misma informacion.

Los eventos de sudo y su son LOCALES: no tienen IP de origen (source_ip = None) ni puerto.
"""

import ipaddress
import re
from datetime import UTC, datetime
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

# sudo: '   marta : 3 incorrect password attempts ; TTY=pts/4 ; PWD=/ruta ; USER=root ; COMMAND=/usr/bin/true'
# PWD= es opcional: en algunas invocaciones sudo no lo escribe (visto en una linea real del 22/11/2026).
# El patron va anclado al principio del mensaje: COMMAND= lo escribe el usuario y no puede
# fabricar un fallo escribiendo ese texto en un comando.
SUDO_FAILED_RE = re.compile(
    r"^\s*(?P<user>\S+) : (?P<attempts>\d+) incorrect password attempts? ; TTY=(?P<tty>\S+) ; "
    r"(?:PWD=.*? ; )?USER=(?P<target>\S+) ; COMMAND="
)
# su: 'FAILED SU (to root) marta on pts/4'
SU_FAILED_RE = re.compile(r"^FAILED SU \(to (?P<target>\S+)\) (?P<user>\S+) on (?P<tty>\S+)$")

# Severidad por tipo de evento (decision de diseno; la severidad de las ALERTAS se decide en la Fase 3).
SEVERITY = {
    "ssh_failed_login": "low", "ssh_invalid_user": "low", "ssh_login_success": "info",
    "sudo_failed_attempts": "low", "su_failed": "low",
}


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
    return parsed.astimezone(UTC).isoformat()


def _local_event(m: re.Match, timestamp: str, event_type: str, user: str, **fields: Any) -> dict[str, Any]:
    """Evento local (sudo, su): sin IP de origen ni puerto."""
    return {
        "timestamp": timestamp,
        "source_ip": None,
        "event_type": event_type,
        "severity": SEVERITY[event_type],
        "username": user,
        "port": None,
        "host": m.group("host"),
        "pid": int(m.group("pid")) if m.group("pid") else None,
        **fields,
    }


def _normalize_sudo(m: re.Match, timestamp: str) -> dict[str, Any] | None:
    r = SUDO_FAILED_RE.match(m.group("msg"))
    if r is None:
        return None
    return _local_event(m, timestamp, "sudo_failed_attempts", r.group("user"),
                        attempts=int(r.group("attempts")), tty=r.group("tty"), target_user=r.group("target"))


def _normalize_su(m: re.Match, timestamp: str) -> dict[str, Any] | None:
    r = SU_FAILED_RE.match(m.group("msg"))
    if r is None:
        return None
    return _local_event(m, timestamp, "su_failed", r.group("user"),
                        attempts=1, tty=r.group("tty"), target_user=r.group("target"))


def _normalize_sshd(m: re.Match, timestamp: str) -> dict[str, Any] | None:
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


_HANDLERS = {"sshd": _normalize_sshd, "sudo": _normalize_sudo, "su": _normalize_su}


def normalize(event: dict[str, Any]) -> dict[str, Any] | None:
    """
    Devuelve el evento normalizado, o None si no es un evento de sshd, sudo o su que nos
    interese (o si no se puede interpretar de forma fiable).
    """
    message = event.get("message")
    if not isinstance(message, str):
        return None
    m = SYSLOG_RE.match(message.strip())
    if not m or (handler := _HANDLERS.get(m.group("program"))) is None:
        return None
    timestamp = _to_utc_iso(m.group("ts"))
    if timestamp is None:
        return None
    return handler(m, timestamp)
