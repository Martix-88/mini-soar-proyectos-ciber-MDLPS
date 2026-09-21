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
| 1. Ingesta       | Captura los logs en tiempo real              | Filebeat                                |
| 2. Normalización | Convierte cada log a un formato común        | ECS (vía Filebeat) + adaptador propio   |
| 3. Detección     | Analiza los eventos y genera alertas         | Reglas propias / Sigma                  |
| 4. Orquestación  | Decide qué acción tomar ante cada alerta     | Motor propio en Python + playbooks YAML |
| 5. Respuesta     | Ejecuta la acción real                       | iptables / fail2ban, Telegram           |
| 6. Visualización | Muestra el estado del sistema y el histórico | Streamlit                               |

**Flujo de datos:**

```
Log del sistema (SSH, Nginx...)
        │
        ▼
    Filebeat (captura + normaliza a ECS)
        │
        ▼
  Backend (FastAPI) — adapta a esquema interno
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
Ingesta:        Filebeat
Backend:        Python + FastAPI
Detección:      Reglas propias en Python (+ reglas Sigma adaptadas)
Orquestación:   Motor propio en Python + playbooks en YAML
Respuesta:      iptables / fail2ban + python-telegram-bot
Base de datos:  SQLite
Dashboard:      Streamlit
Despliegue:     Docker Compose
Entorno de pruebas: Metasploitable + hydra + nmap
```

Todas las herramientas usadas son **gratuitas y open source** para este alcance de proyecto.

> **Nota sobre el uso de IA:** en este proyecto la IA se usa únicamente como apoyo al desarrollo (generación de código boilerplate, ayuda con reglas Sigma, debugging, documentación), siempre con supervisión. No forma parte del sistema en sí — la detección y la respuesta son deterministas y explicables por diseño.

---

## Estructura del repositorio

```
mini-soar/
├── ingest/              # Configuración de Filebeat
│   └── filebeat.yml
├── backend/             # API, motor de detección, motor de orquestación
│   ├── main.py
│   ├── detection/
│   ├── orchestration/
│   └── requirements.txt
├── playbooks/           # Ficheros YAML de playbooks
├── dashboard/            # App de Streamlit
│   └── app.py
├── db/                   # Base de datos SQLite / inicialización
├── testing/              # Scripts de ataques simulados, docker-compose de la VM vulnerable
├── docs/                 # Roadmap, notas, borradores de memoria
├── docker-compose.yml    # Orquesta todo el sistema
├── .gitignore
└── README.md
```

---

## Fases del proyecto

### Fase 0 — Preparación del entorno

Instalación de Docker/Docker Compose, estructura del repositorio, entorno de pruebas (VM vulnerable), herramientas de ataque (hydra, nmap), entorno virtual de Python.

### Fase 1 — Ingesta con Filebeat

Configuración del módulo `system.auth` para capturar logs SSH en tiempo real, conexión con el backend vía endpoint `/ingest`.

### Fase 2 — Normalización de eventos

Diseño del esquema interno de eventos y adaptador de ECS (formato de Filebeat) al esquema propio del sistema.

### Fase 3 — Motor de detección

Reglas de detección (ej. fuerza bruta SSH), evaluación de eventos, generación de alertas. Uso puntual del formato Sigma como referencia de estándar de la industria.

### Fase 4 — Motor de orquestación (playbooks)

Diseño y ejecución de playbooks declarativos en YAML que conectan alertas con acciones automáticas.

### Fase 5 — Capa de respuesta

Bloqueo real de IPs (iptables/fail2ban) y notificaciones (Telegram) ante incidentes detectados.

### Fase 6 — Dashboard

Panel en Streamlit con línea temporal de incidentes, IPs bloqueadas, histórico de playbooks ejecutados y métricas básicas.

### Fase 7 — Entorno de pruebas y demo

Entorno reproducible con Docker Compose, ataques simulados contra una VM vulnerable, demo de principio a fin.

### Fase 8 — Documentación y memoria

Justificación técnica, estado del arte, metodología, implementación y evaluación del sistema.

### Fase 9 — Extensiones para el TFG _(línea futura, fuera del alcance actual)_

Detección basada en Machine Learning (Isolation Forest / Random Forest), evaluación con dataset CICIDS2017, integración con MITRE ATT&CK. Aparcada deliberadamente para mantener el sistema determinista y ajustado al tiempo disponible de la asignatura.

> El seguimiento detallado de cada fase (checklist, histórico de avance, bloqueos) se lleva en [`docs/roadmap.md`](docs/roadmap.md).

---

## Cómo levantar el proyecto

```bash
# Clonar el repositorio
git clone <url-del-repo>
cd mini-soar

# Levantar todo el sistema
docker compose up
```

_(Este apartado se irá completando a medida que cada servicio esté operativo.)_
