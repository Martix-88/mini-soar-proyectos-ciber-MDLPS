"""
Reenviador Filebeat -> backend.

Filebeat no tiene salida HTTP (DEC-002 revisada). Escribe eventos en ficheros NDJSON
(output.file) y este script los lee y los envia por POST a /ingest.

- Recuerda hasta donde ha leido de cada fichero (STATE_PATH), asi un reinicio no reenvia todo.
- Solo avanza el puntero tras un envio correcto. Si el backend no responde, reintenta.
- Si el backend rechaza una linea (HTTP 4xx), la salta y lo registra (no bloquea la cola).
- Si reenvia algo dos veces, el backend lo ignora (event_key unico).
- Solo usa la libreria estandar.
"""

import json
import logging
import os
import re
import time
import urllib.error
import urllib.request

OUTPUT_DIR = os.getenv("OUTPUT_DIR", "/data/output")
INGEST_URL = os.getenv("INGEST_URL", "http://backend:8000/ingest")
STATE_PATH = os.getenv("STATE_PATH", "/state/forwarder.json")
POLL_INTERVAL = float(os.getenv("POLL_INTERVAL", "1"))
HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "5"))

# events-20261019.ndjson, events-20261019-1.ndjson, ...
FILE_RE = re.compile(r"^events-(\d{8})(?:-(\d+))?\.ndjson$")

log = logging.getLogger("forwarder")


def list_event_files(directory: str) -> list[str]:
    """Ficheros de salida de Filebeat ordenados del mas antiguo al mas nuevo."""
    found = []
    for name in os.listdir(directory):
        m = FILE_RE.match(name)
        if m:
            found.append((m.group(1), int(m.group(2) or 0), name))
    return [name for _, _, name in sorted(found)]


def load_state(path: str) -> dict[str, int]:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return {k: int(v) for k, v in data.items()}
    except FileNotFoundError:
        return {}
    except (ValueError, OSError, AttributeError) as exc:
        log.warning("Estado ilegible (%s); se empieza de cero (el backend ignora duplicados)", exc)
        return {}


def save_state(path: str, state: dict[str, int]) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, path)  # escritura atomica


class BackendDown(Exception):
    """El backend no esta disponible o fallo: hay que reintentar mas tarde."""


def post_event(url: str, body: bytes) -> bool:
    """True si se envio; False si el backend rechaza la linea (4xx); BackendDown si hay que reintentar."""
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT):
            return True
    except urllib.error.HTTPError as exc:
        if 400 <= exc.code < 500:
            log.error("Linea rechazada por el backend (HTTP %s); se omite", exc.code)
            return False
        raise BackendDown(f"HTTP {exc.code}") from exc
    except (urllib.error.URLError, OSError) as exc:
        raise BackendDown(str(exc)) from exc


def process_file(directory: str, name: str, state: dict[str, int], url: str) -> int:
    """Envia las lineas completas nuevas de un fichero. Devuelve cuantas se enviaron."""
    path = os.path.join(directory, name)
    offset = state.get(name, 0)
    size = os.path.getsize(path)
    if size < offset:
        log.warning("%s ha encogido; se relee desde el principio", name)
        offset = 0
    sent = 0
    with open(path, "rb") as f:
        f.seek(offset)
        while True:
            line = f.readline()
            if not line.endswith(b"\n"):  # vacio o linea a medio escribir: esperar
                break
            stripped = line.strip()
            if stripped:
                try:
                    if post_event(url, stripped):
                        sent += 1
                except BackendDown:
                    state[name] = offset  # conservar lo ya enviado
                    raise
            offset += len(line)
            state[name] = offset
    return sent


def run_once(directory: str, state_path: str, url: str) -> int:
    state = load_state(state_path)
    files = list_event_files(directory)
    # olvidar ficheros que Filebeat ya ha borrado por rotacion
    state = {k: v for k, v in state.items() if k in files}
    total = 0
    try:
        for name in files:
            total += process_file(directory, name, state, url)
    finally:
        save_state(state_path, state)
    return total


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    log.info("Reenviador iniciado: %s -> %s", OUTPUT_DIR, INGEST_URL)
    while True:
        try:
            if os.path.isdir(OUTPUT_DIR):
                n = run_once(OUTPUT_DIR, STATE_PATH, INGEST_URL)
                if n:
                    log.info("Enviados %d eventos", n)
        except BackendDown as exc:
            log.warning("Backend no disponible (%s); reintentando", exc)
        except Exception:
            log.exception("Error inesperado; reintentando")
        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()