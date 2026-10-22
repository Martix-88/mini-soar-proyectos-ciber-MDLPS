import pytest

from normalizer import normalize

# Lineas REALES capturadas en el WSL de la alumna el 21/10/2026 (sshd 'Failed password', etc.).
REAL_LINES = """\
2026-10-21T18:40:53.866696+02:00 LAPTOP-9KFP87S2 useradd[1053]: new user: name=sshd, UID=105, GID=65534, home=/run/sshd, shell=/usr/sbin/nologin, from=none
2026-10-21T18:42:15.137374+02:00 LAPTOP-9KFP87S2 sshd[1205]: Server listening on 0.0.0.0 port 22.
2026-10-21T18:42:15.137622+02:00 LAPTOP-9KFP87S2 sshd[1205]: Server listening on :: port 22.
2026-10-21T18:43:09.485830+02:00 LAPTOP-9KFP87S2 sshd[1213]: Invalid user usuario_falso from 127.0.0.1 port 53728
2026-10-21T18:43:13.460600+02:00 LAPTOP-9KFP87S2 sshd[1213]: pam_unix(sshd:auth): check pass; user unknown
2026-10-21T18:43:13.460741+02:00 LAPTOP-9KFP87S2 sshd[1213]: pam_unix(sshd:auth): authentication failure; logname= uid=0 euid=0 tty=ssh ruser= rhost=127.0.0.1
2026-10-21T18:43:15.323030+02:00 LAPTOP-9KFP87S2 sshd[1213]: Failed password for invalid user usuario_falso from 127.0.0.1 port 53728 ssh2
2026-10-21T18:43:37.535045+02:00 LAPTOP-9KFP87S2 sshd[1213]: pam_unix(sshd:auth): check pass; user unknown
2026-10-21T18:43:39.693434+02:00 LAPTOP-9KFP87S2 sshd[1213]: Failed password for invalid user usuario_falso from 127.0.0.1 port 53728 ssh2
2026-10-21T18:44:35.926603+02:00 LAPTOP-9KFP87S2 sshd[1213]: Connection closed by invalid user usuario_falso 127.0.0.1 port 53728 [preauth]
2026-10-21T18:44:35.926851+02:00 LAPTOP-9KFP87S2 sshd[1213]: PAM 1 more authentication failure; logname= uid=0 euid=0 tty=ssh ruser= rhost=127.0.0.1
2026-10-21T18:44:39.947883+02:00 LAPTOP-9KFP87S2 sshd[1216]: pam_unix(sshd:auth): authentication failure; logname= uid=0 euid=0 tty=ssh ruser= rhost=127.0.0.1  user=marta
2026-10-21T18:44:41.950574+02:00 LAPTOP-9KFP87S2 sshd[1216]: Failed password for marta from 127.0.0.1 port 53706 ssh2
2026-10-21T18:44:45.784476+02:00 LAPTOP-9KFP87S2 sshd[1216]: Failed password for marta from 127.0.0.1 port 53706 ssh2
2026-10-21T18:44:46.373382+02:00 LAPTOP-9KFP87S2 sshd[1216]: Connection closed by authenticating user marta 127.0.0.1 port 53706 [preauth]
2026-10-21T18:44:46.373849+02:00 LAPTOP-9KFP87S2 sshd[1216]: PAM 1 more authentication failure; logname= uid=0 euid=0 tty=ssh ruser= rhost=127.0.0.1  user=marta
""".splitlines()


def ev(line):
    return {"message": line}


def types():
    return [(n.get("event_type") if (n := normalize(ev(l))) else None) for l in REAL_LINES]


def test_real_lines_classification():
    assert types() == [
        None, None, None,
        "ssh_invalid_user",
        None, None,
        "ssh_failed_login",
        None,
        "ssh_failed_login",
        None, None, None,
        "ssh_failed_login", "ssh_failed_login",
        None, None,
    ]


def test_one_failed_attempt_counts_once():
    """pam_unix duplica la informacion del fallo; solo debe contar 'Failed password'."""
    assert sum(t == "ssh_failed_login" for t in types()) == 4


def test_invalid_user_failed_password_fields():
    n = normalize(ev(REAL_LINES[6]))
    assert n == {
        "timestamp": "2026-10-21T16:43:15.323030+00:00",  # 18:43 (+02:00) -> UTC
        "source_ip": "127.0.0.1",
        "event_type": "ssh_failed_login",
        "severity": "low",
        "username": "usuario_falso",
        "port": 53728,
        "host": "LAPTOP-9KFP87S2",
        "pid": 1213,
        "method": "password",
        "invalid_user": True,
    }


def test_valid_user_failed_password():
    n = normalize(ev(REAL_LINES[12]))
    assert n["username"] == "marta" and n["invalid_user"] is False and n["port"] == 53706


def test_invalid_user_line():
    n = normalize(ev(REAL_LINES[3]))
    assert n["event_type"] == "ssh_invalid_user" and n["username"] == "usuario_falso"


# --- Casos sinteticos (NO capturados de un sistema real; formato estandar de OpenSSH) ---

def test_username_with_spaces():
    n = normalize(ev("2026-10-21T18:43:15+02:00 h sshd[1]: Failed password for invalid user mi usuario from 10.0.0.5 port 22 ssh2"))
    assert n["username"] == "mi usuario" and n["source_ip"] == "10.0.0.5"


def test_ipv6_is_accepted():
    n = normalize(ev("2026-10-21T18:43:15+02:00 h sshd[1]: Failed password for root from ::1 port 22 ssh2"))
    assert n["source_ip"] == "::1"


def test_accepted_login_synthetic():
    n = normalize(ev("2026-10-21T18:43:15+02:00 h sshd[1]: Accepted password for marta from 127.0.0.1 port 40000 ssh2"))
    assert n["event_type"] == "ssh_login_success" and n["severity"] == "info"


@pytest.mark.parametrize(
    "event",
    [
        {},
        {"message": None},
        {"message": 123},
        {"message": ""},
        {"message": "texto cualquiera"},
        ev("2026-10-21T18:43:15+02:00 h cron[1]: Failed password for x from 1.2.3.4 port 1 ssh2"),  # no es sshd
        ev("2026-10-21T18:43:15 h sshd[1]: Failed password for x from 1.2.3.4 port 1 ssh2"),  # sin zona horaria
        ev("ayer h sshd[1]: Failed password for x from 1.2.3.4 port 1 ssh2"),  # hora invalida
        ev("2026-10-21T18:43:15+02:00 h sshd[1]: Failed password for x from no-es-ip port 1 ssh2"),  # IP invalida
        ev("2026-10-21T18:43:15+02:00 h sshd[1]: Failed password for x from 999.1.1.1 port 1 ssh2"),
    ],
)
def test_garbage_returns_none(event):
    assert normalize(event) is None