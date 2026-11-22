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
| 5. Respuesta     | Ejecuta la acción real                       | Agente en el host con `iptables`; Telegram (API HTTP) |
| 6. Visualización | Muestra el estado del sistema y el histórico | Streamlit                               |

**Flujo de datos** (implementado de extremo a extremo; el bloqueo real lo aplica un agente que corre en el host, no en Docker):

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
  Capa de respuesta: registra el bloqueo en la tabla blocks y avisa por Telegram
        │
        ├──► Agente del host (agent/blocker.py): aplica y retira la regla de iptables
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
Respuesta:      Agente en el host con iptables + API HTTP de Telegram (urllib)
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
│   ├── normalizer.py    #   normalización de eventos sshd, sudo y su
│   ├── detector.py      #   reglas de detección (fuerza bruta SSH; sudo/su fallidos) y tabla alerts
│   ├── orchestrator.py  #   motor de playbooks y acciones (incluye el envío a Telegram)
│   ├── blocks.py        #   bloqueos de IP: tabla blocks y su ciclo de vida
│   ├── tests/           #   tests (pytest)
│   ├── pytest.ini, ruff.toml
│   └── requirements.txt, requirements-dev.txt
├── agent/               # Agente de bloqueo (corre en el host, no en Docker): blocker.py, tests/
├── playbooks/           # Playbooks YAML (bloqueo SSH, notificación, registro de incidente)
├── dashboard/           # Dashboard de Streamlit (solo lectura): app.py, data.py, tests/
├── db/                  # Base de datos SQLite (se genera al ejecutar; no se versiona)
├── testing/             # Script de integración del reenviador; escenarios de ataque (Fase 7)
├── docs/                # ROADMAP, DECISIONS, GLOSSARY, AI_USAGE, LOGS, evidencias
├── docker-compose.yml   # Orquesta todo el sistema
├── .env.example         # Plantilla de configuración (el .env real no se versiona)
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

Regla de fuerza bruta SSH (5 fallos de la misma IP en 60 s, DEC-012) que genera alertas en la tabla `alerts`. Desde el 22/11/2026 hay además una regla de correlación (acceso SSH correcto tras 3 fallos desde la misma IP, severidad crítica, DEC-019) y dos reglas por evento, sin ventana de tiempo, para `sudo` y `su` fallidos (DEC-018). Faltan calibrar los valores y probar con un ataque automatizado. Los logs que usa la herramienta se describen en [`docs/LOGS.md`](docs/LOGS.md).

### Fase 4 — Motor de orquestación (playbooks)

Playbooks declarativos en YAML (carpeta `playbooks/`) que conectan alertas con acciones de una lista cerrada (DEC-013). Hay seis playbooks: bloqueo SSH, aviso de severidad alta, registro de incidente y tres avisos por Telegram (`sudo` fallido, `su` fallido y acceso correcto tras fallos); estos tres no bloquean nada. `block_ip` y `notify_telegram` son simuladas por defecto y reales desde la Fase 5; `record_incident` siempre es real.

### Fase 5 — Capa de respuesta

Bloqueo real de IPs y notificaciones por Telegram ante incidentes detectados (DEC-016 y DEC-017). El backend registra el bloqueo y un agente que corre en el host aplica la regla de `iptables` y la retira al caducar, porque un contenedor no ve el firewall de la distribución Ubuntu. Probado con direcciones locales; falta probarlo con un atacante en otra máquina.

### Fase 6 — Dashboard

Panel en Streamlit de solo lectura (DEC-014) con resumen, línea temporal de eventos, alertas e incidentes, playbooks ejecutados y bloqueos (reales y no aplicados, con su tiempo restante). Pendiente: pulir el diseño.

### Fase 7 — Entorno de pruebas y demo

Entorno reproducible con Docker Compose, ataques simulados contra una VM vulnerable, demo de principio a fin.

### Fase 8 — Documentación y memoria

Justificación técnica, estado del arte, metodología, implementación y evaluación del sistema.

### Fase 9 — Extensiones para el TFG _(línea futura, fuera del alcance actual)_

Detección basada en Machine Learning (Isolation Forest / Random Forest), evaluación con dataset CICIDS2017, integración con MITRE ATT&CK. Aparcada deliberadamente para mantener el sistema determinista y ajustado al tiempo disponible de la asignatura.

> El seguimiento detallado de cada fase (checklist, histórico de avance, bloqueos) se lleva en [`docs/ROADMAP.md`](docs/ROADMAP.md). Las decisiones técnicas y su justificación están en [`docs/DECISIONS.md`](docs/DECISIONS.md).

**Estado a 22/11/2026:** Fases 1 a 6 funcionales: de un log SSH real a una alerta, la ejecución de sus playbooks, el bloqueo real de la IP con desbloqueo automático, el aviso por Telegram y su visualización en el dashboard. Probado con intentos fallidos de SSH hechos a mano contra el `sshd` de WSL, con el atacante simulado mediante direcciones locales. Pendientes: probar con un atacante en otra máquina, el ensayo de la demo (Fase 7), la medición de la latencia (DEC-015) y la memoria (Fase 8). Ver el detalle en el roadmap.

---

## Instalación y ejecución

### Requisitos

- Windows con **WSL2** y una distribución **Ubuntu**.
- **Docker Desktop**, con la integración WSL activada para esa distribución (y abierto mientras se trabaja).
- Git.
- Para la respuesta real: `iptables` instalado en la Ubuntu de WSL (`sudo apt install -y iptables`) y, opcionalmente, un bot de Telegram.
- Que exista `/var/log/auth.log` en la Ubuntu de WSL (lo escribe `rsyslog`).

> **Todos los comandos se ejecutan en la terminal de WSL (Ubuntu), desde la carpeta del repositorio.** No usar la consola de Windows: desde ahí el montaje de `/var/log` no apunta al `/var/log` de Ubuntu y Filebeat no lee `auth.log`. Probado con el repositorio en `/mnt/c/...`.

### Arrancar el sistema

```bash
git clone https://github.com/Martix-88/mini-soar-proyectos-ciber-MDLPS.git mini-soar
cd mini-soar
docker compose up -d --build
docker compose ps          # los 4 servicios (backend, dashboard, filebeat, forwarder) deben aparecer como "Up" (si falta filebeat, no se leen los logs)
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

### Respuesta real: bloqueo de IP y Telegram (Fase 5)

Por defecto `block_ip` y `notify_telegram` son **simuladas**. Para activarlas hay que configurar `.env` y lanzar el agente. Todo en la terminal de WSL.

```bash
# 1) Configuración (no sobrescribe un .env existente)
[ -f .env ] || cp .env.example .env
sed -i "s/^BLOCK_MODE=.*/BLOCK_MODE=agent/" .env
sed -i "s/^AGENT_TOKEN=.*/AGENT_TOKEN=$(openssl rand -hex 24)/" .env
hostname -I; ip route | grep default     # tu IP y la puerta de enlace: ponlas en NEVER_BLOCK_IPS (separadas por comas)
nano .env                                # NEVER_BLOCK_IPS, TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID (cada variable en su línea)
docker compose up -d --force-recreate backend
```

- Telegram: crear el bot con `@BotFather` (`/newbot`), escribirle `hola` y obtener el id del chat con `getUpdates`. Sin `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` el envío sigue simulado. **No pegar nunca el token en el repositorio.**
- `NEVER_BLOCK_IPS` evita que el sistema bloquee a su propio administrador (IP de WSL y puerta de enlace). `127.0.0.1` está siempre protegida.
- **Compose da prioridad a las variables ya exportadas en la terminal sobre `.env`**: no cargues `.env` con `set -a` en la terminal donde lanzas `docker compose`.

```bash
# 2) En una SEGUNDA terminal de WSL: arrancar el agente (se queda en primer plano; se detiene con Ctrl+C)
set -a; . ./.env; set +a
sudo --preserve-env=AGENT_TOKEN,NEVER_BLOCK_IPS python3 agent/blocker.py

# Ver las reglas activas y eliminarlas todas
sudo iptables -S MINISOAR
sudo python3 agent/blocker.py --cleanup
```

**Demostración sin salir del equipo** (el atacante es una dirección local distinta de loopback):

```bash
sudo ip addr add 10.99.0.1/32 dev lo; sudo ip addr add 10.99.0.2/32 dev lo
# 5 intentos fallidos seguidos (escribe la contraseña mal):
ssh -b 10.99.0.2 -o PreferredAuthentications=password usuario_falso@10.99.0.1
# con el bloqueo activo, la conexión se queda sin respuesta:
sudo iptables -S MINISOAR
timeout 8 ssh -b 10.99.0.2 -o ConnectTimeout=5 usuario_falso@10.99.0.1; echo "código: $?"
# limpiar al terminar
sudo ip addr del 10.99.0.1/32 dev lo; sudo ip addr del 10.99.0.2/32 dev lo
```

Se reciben tres avisos en Telegram: la alerta, el bloqueo aplicado y el bloqueo retirado. La duración del bloqueo está en `playbooks/block_ssh_bruteforce.yml` (`duration_minutes`; en la demo, 2 minutos).

**Limitaciones:** el agente se lanza a mano con `sudo`; solo IPv4; solo actúa sobre el tráfico que entra al propio Ubuntu; no hay desbloqueo manual; no se ha comprobado qué IP de origen ve `sshd` con un atacante externo en el modo de red de WSL. Detalle en `docs/DECISIONS.md` (DEC-016 y DEC-017).

### Pruebas y calidad del código

```bash
docker compose exec backend sh -c "pip install -q -r requirements-dev.txt && python -m pytest -q"
docker compose exec dashboard sh -c "pip install -q -r requirements-dev.txt && python -m pytest -q"
docker run --rm -v "$PWD":/w -w /w python:3.12-slim sh -c "pip install -q pytest && python -m pytest -q agent"   # agente de bloqueo
docker compose exec backend sh -c "ruff check . ; bandit -q -r main.py normalizer.py ; pip-audit -r requirements.txt"
```

Última ejecución con cifra confirmada en el entorno de la alumna: 122 tests del backend y 15 del agente (21/11/2026) y 24 del dashboard (16/11/2026). Tras los últimos cambios, los tests pasan con 128 (backend) y 32 (dashboard) en el entorno de la IA; **actualizar estas cifras con la ejecución en `main`**.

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

El repositorio no contiene credenciales ni claves. El token de Telegram, el secreto del agente (`AGENT_TOKEN`) y la lista de IP protegidas van en un fichero `.env`, que está en `.gitignore`; `.env.example` es la plantilla sin valores.
