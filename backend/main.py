"""
Mini-SOAR backend — punto de entrada de la API.

Este fichero es un esqueleto inicial (Fase 0 / arranque de Fase 1).
Aquí irán, a medida que avancen las fases del roadmap:
  - Fase 1: el endpoint /ingest que recibe los eventos de Filebeat
  - Fase 2: la normalización de eventos al esquema interno
  - Fase 3: el motor de detección (reglas)
  - Fase 4: el motor de orquestación (playbooks)
  - Fase 5: la ejecución de acciones de respuesta
"""

import os
import sqlite3
from fastapi import FastAPI, Request

app = FastAPI(title="Mini-SOAR Backend")

DATABASE_PATH = os.getenv("DATABASE_PATH", "./db/soar.db")


def get_connection():
    return sqlite3.connect(DATABASE_PATH)


@app.on_event("startup")
def init_db():
    """Crea las tablas mínimas si no existen todavía."""
    conn = get_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT,
            source_ip TEXT,
            event_type TEXT,
            severity TEXT,
            raw_data TEXT
        )
    """)
    conn.commit()
    conn.close()


@app.get("/health")
def health():
    """Comprobación rápida de que el backend está vivo."""
    return {"status": "ok"}


@app.post("/ingest")
async def ingest(request: Request):
    """
    Endpoint que recibirá los eventos enviados por Filebeat.
    De momento solo los guarda en bruto — la normalización (Fase 2)
    y la detección (Fase 3) se añadirán aquí más adelante.
    """
    payload = await request.json()
    # TODO (Fase 2): normalizar 'payload' (formato ECS) al esquema interno
    # TODO (Fase 3): pasar el evento normalizado al motor de detección
    return {"received": True}