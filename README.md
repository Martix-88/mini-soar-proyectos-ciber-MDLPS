# Mini-SOAR

Sistema de Orquestación, Automatización y Respuesta de Seguridad (SOAR) a pequeña escala, desarrollado como proyecto de la asignatura **Proyectos de Ciberseguridad — U-tad**, con posible continuidad como Trabajo de Fin de Grado.

---

## Descripción

Un SOAR (_Security Orchestration, Automation and Response_) es un sistema que recoge eventos de seguridad, detecta actividad sospechosa y **ejecuta automáticamente acciones de respuesta**, sin intervención manual constante.

Este proyecto no busca ser "otro escáner o detector más": su valor está en la **capa de orquestación** — la pieza que decide qué hacer con una alerta y actúa sola, siguiendo reglas (_playbooks_) definidas de forma declarativa. Es el mismo principio que usan SOAR comerciales como Splunk SOAR, TheHive+Cortex o Shuffle, aplicado a una escala manejable para un proyecto académico.

---

## Arquitectura

El sistema se organiza en capas, cada una con una responsabilidad concreta:

| Capa             | Función                                      | Tecnología                              |
| ---------------- | -------------------------------------------- | --------------------------------------- |
| 1. Ingesta       | Captura los logs en tiempo real              | Filebeat (`filestream`, salida a fichero) + reenviador propio |
| 2. Normalización | Convierte cada log a un formato común        | Adaptador propio (expresiones regulares sobre `message`) |
| 3. Detección     | Analiza los eventos y genera alertas         | Reglas propias en Python (Sigma, opcional) |
| 4. Orquestación  | Decide qué acción tomar ante cada alerta     | Motor propio en Python + playbooks YAML |
| 5. Respuesta     | Ejecuta la acción real                       | iptables / fail2ban, Telegram           |
| 6. Visualización | Muestra el estado del sistema y el histórico | Streamlit                               |

**Flujo de datos** (implementado hasta los playbooks y el dashboard; el bloqueo real de IP y Telegram, Fase 5, están simulados):

```
Log del sistema (SSH: /var/log/auth.log)
        │
        ▼
    Filebeat (captura; escribe NDJSON con output.file)
        │
        ▼
  Reenviador (Python) — lee los ficheros y envía por HTTP
        │
        ▼
  Backend (FastAPI /ingest) — guarda el evento en bruto (raw_events)
        │                      y lo normaliza al esquema interno (events)
        │
        ▼
  Motor de detección (reglas / Sigma) → genera alerta
        │
        ▼
  Motor de orquestación → ejecuta el playbook correspondiente
        │
        ▼
  Capa de respuesta (bloqueo de IP + notificación Telegram)
        │
        ▼
  Base de datos (SQLite) ← consultada por el dashboard (Streamlit)
```

---

## Stack tecnológico

```
Ingesta:        Filebeat (output.file) + reenviador propio en Python
Backend:        Python + FastAPI
Detección:      Reglas propias en Python (+ reglas Sigma adaptadas)
Orquestación:   Motor propio en Python + playbooks en YAML
Respuesta:      iptables / fail2ban + python-telegram-bot
Base de datos:  SQLite
Dashboard:      Streamlit
Despliegue:     Docker Compose
Entorno de pruebas: sshd en WSL (provisional, DEC-011); Metasploitable + hydra + nmap previstos para la Fase 7
Calidad:        pytest, ruff, bandit, pip-audit
```

Todas las herramientas usadas son **gratuitas y open source** para este alcance de proyecto.

> **Nota sobre el uso de IA:** en este proyecto la IA se usa únicamente como apoyo al desarrollo (generación de código boilerplate, ayuda con reglas Sigma, debugging, documentación), siempre con supervisión. No forma parte del sistema en sí — la detección y la respuesta son deterministas y explicables por diseño.

---

## Estructura del repositorio

```
mini-soar/
├── ingest/              # Capa de ingesta
│   ├── filebeat.yml     #   configuración de Filebeat
│   ├── forwarder.py     #   reenviador Filebeat -> /ingest
│   └── Dockerfile
├── backend/             # API y lógica del sistema
│   ├── main.py          #   FastAPI: /health, /ingest
│   ├── normalizer.py    #   normalización de eventos sshd
│   ├── detector.py      #   regla de detección (fuerza bruta SSH) y tabla alerts
│   ├── orchestrator.py  #   motor de playbooks y acciones
│   ├── tests/           #   tests (pytest)
│   ├── pytest.ini, ruff.toml
│   └── requirements.txt, requirements-dev.txt
├── playbooks/           # Playbooks YAML (bloqueo SSH, notificación, registro de incidente)
├── dashboard/           # Dashboard de Streamlit (solo lectura): app.py, data.py, tests/
├── db/                  # Base de datos SQLite (se genera al ejecutar; no se versiona)
├── testing/             # Script de integración del reenviador; escenarios de ataque (Fase 7)
├── docs/                # ROADMAP, DECISIONS, GLOSSARY, AI_USAGE, LOGS, evidencias
├── docker-compose.yml   # Orquesta todo el sistema
├── .gitignore
└── README.md
```

---

## Fases del proyecto

### Fase 0 — Preparación del entorno

Instalación de Docker/Docker Compose, estructura del repositorio, entorno de pruebas (VM vulnerable), herramientas de ataque (hydra, nmap), entorno virtual de Python.

### Fase 1 — Ingesta con Filebeat

Filebeat lee `/var/log/auth.log` en tiempo real (input `filestream`) y escribe los eventos en ficheros NDJSON; un reenviador propio los envía al endpoint `/ingest` del backend. Filebeat no tiene salida HTTP y el módulo `system.auth` necesita Elasticsearch, por eso se resolvió así (DEC-002 revisada y DEC-009).

### Fase 2 — Normalización de eventos

Esquema interno de eventos y adaptador propio que extrae hora, IP, usuario y tipo de evento del mensaje de `sshd` mediante expresiones regulares (DEC-010).

### Fase 3 — Motor de detección

Regla de fuerza bruta SSH (5 fallos de la misma IP en 60 s, DEC-012) que genera alertas en la tabla `alerts`. Falta una segunda regla y calibrar los valores. Los logs que usa la herramienta se describen en [`docs/LOGS.md`](docs/LOGS.md).

### Fase 4 — Motor de orquestación (playbooks)

Playbooks declarativos en YAML (carpeta `playbooks/`) que conectan alertas con acciones de una lista cerrada (DEC-013). `block_ip` y `notify_telegram` son simuladas hasta la Fase 5; `record_incident` es real.

### Fase 5 — Capa de respuesta

Bloqueo real de IPs (iptables/fail2ban) y notificaciones (Telegram) ante incidentes detectados.

### Fase 6 — Dashboard

Panel en Streamlit de solo lectura (DEC-014) con resumen, línea temporal de eventos, alertas e incidentes, playbooks ejecutados y bloqueos (simulados hasta la Fase 5). Pendiente: pulir el diseño.

### Fase 7 — Entorno de pruebas y demo

Entorno reproducible con Docker Compose, ataques simulados contra una VM vulnerable, demo de principio a fin.

### Fase 8 — Documentación y memoria

Justificación técnica, estado del arte, metodología, implementación y evaluación del sistema.

### Fase 9 — Extensiones para el TFG _(línea futura, fuera del alcance actual)_

Detección basada en Machine Learning (Isolation Forest / Random Forest), evaluación con dataset CICIDS2017, integración con MITRE ATT&CK. Aparcada deliberadamente para mantener el sistema determinista y ajustado al tiempo disponible de la asignatura.

> El seguimiento detallado de cada fase (checklist, histórico de avance, bloqueos) se lleva en [`docs/ROADMAP.md`](docs/ROADMAP.md). Las decisiones técnicas y su justificación están en [`docs/DECISIONS.md`](docs/DECISIONS.md).

**Estado a 04/11/2026:** Fases 1 a 4 y 6 funcionales: de un log SSH real a una alerta, la ejecución de sus playbooks y su visualización en el dashboard. Probado con intentos fallidos de SSH hechos a mano contra el `sshd` de WSL. Pendientes: Fase 5 (bloqueo real y Telegram), Fase 7 (entorno de ataque y demo) y Fase 8 (memoria). Ver el detalle en el roadmap.

---

## Instalación y ejecución

### Requisitos

- Windows con **WSL2** y una distribución **Ubuntu**.
- **Docker Desktop**, con la integración WSL activada para esa distribución (y abierto mientras se trabaja).
- Git.
- Que exista `/var/log/auth.log` en la Ubuntu de WSL (lo escribe `rsyslog`).

> **Todos los comandos se ejecutan en la terminal de WSL (Ubuntu), desde la carpeta del repositorio.** No usar la consola de Windows: desde ahí el montaje de `/var/log` no apunta al `/var/log` de Ubuntu y Filebeat no lee `auth.log`. Probado con el repositorio en `/mnt/c/...`.

### Arrancar el sistema

```bash
git clone https://github.com/Martix-88/mini-soar-proyectos-ciber-MDLPS.git mini-soar
cd mini-soar
docker compose up -d --build
docker compose ps          # los 4 servicios (backend, dashboard, filebeat, forwarder) deben aparecer como "Up"
curl -s localhost:8000/health
```

El backend solo se publica en `127.0.0.1:8000` (`/ingest` no tiene autenticación) y el dashboard, también solo en local, en <http://localhost:8501>.

### Comprobar que funciona de extremo a extremo

```bash
# 1) Generar una línea en auth.log
logger -p auth.info "PRUEBA_MINISOAR"
sleep 30

# 2) Ver el evento en bruto recibido por el backend
docker compose exec backend python -c "import sqlite3,json; c=sqlite3.connect('/app/db/soar.db'); [print(r[0], json.loads(r[1])['message']) for r in c.execute('select id,raw_data from raw_events order by id desc limit 3')]"
```

Para generar eventos SSH reales (y que aparezcan normalizados en `events`; con 5 fallos en 60 s se crea una alerta y se ejecutan los playbooks):

```bash
sudo apt update && sudo apt install -y openssh-server && sudo service ssh start
ssh -o PubkeyAuthentication=no -o PreferredAuthentications=password usuario_falso@localhost   # contraseña incorrecta
sleep 30
docker compose exec backend python -c "import sqlite3; c=sqlite3.connect('/app/db/soar.db'); print(c.execute('select timestamp,source_ip,event_type,username,port from events').fetchall())"
```

### Pruebas y calidad del código

```bash
docker compose exec backend sh -c "pip install -q -r requirements-dev.txt && python -m pytest -q"
docker compose exec dashboard sh -c "pip install -q -r requirements-dev.txt && python -m pytest -q"
docker compose exec backend sh -c "ruff check . ; bandit -q -r main.py normalizer.py ; pip-audit -r requirements.txt"
```

Última ejecución confirmada: 99 tests del backend (03/11/2026) y 16 del dashboard (04/11/2026).

`testing/forwarder_integration_check.py` prueba el reenviador contra el backend real; necesita Python con `fastapi` y `uvicorn` en la máquina (no en el contenedor).

### Parar y reiniciar

```bash
docker compose down        # NO usar -v salvo que se quiera empezar de cero (borra el registro de Filebeat)
```

### Problemas conocidos

- `docker: command not found` en WSL: Docker Desktop no está abierto, o la integración con la distribución no está activada.
- Tras reiniciar el ordenador, un contenedor puede quedarse con un montaje vacío (por ejemplo, el dashboard: `app.py` no existe). Solución: `docker compose up -d --force-recreate <servicio>`.
- `Connection refused` en los primeros segundos del log del reenviador: es normal, espera al backend y reintenta solo.

### Credenciales

El repositorio no contiene credenciales ni claves. Cuando se añada Telegram (Fase 5), su token irá en un fichero `.env`, que está en `.gitignore`.
