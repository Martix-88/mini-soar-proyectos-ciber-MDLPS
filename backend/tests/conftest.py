"""Aislamiento de los tests del backend respecto al entorno real.

El contenedor del backend hereda las variables del `.env` de quien lo ejecuta
(BLOCK_MODE=agent, AGENT_TOKEN, credenciales de Telegram...). Sin este fixture,
los tests dependen de esos valores: con el `.env` de la Fase 5 fallan 18 tests y
algunos podrian enviar mensajes reales a Telegram. Cada test parte de un entorno
limpio; los que necesitan un valor lo fijan ellos mismos con monkeypatch.
"""
import pytest

ENTORNO_REAL = ("BLOCK_MODE", "AGENT_TOKEN", "NEVER_BLOCK_IPS", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")


@pytest.fixture(autouse=True)
def entorno_limpio(monkeypatch):
    for nombre in ENTORNO_REAL:
        monkeypatch.delenv(nombre, raising=False)
