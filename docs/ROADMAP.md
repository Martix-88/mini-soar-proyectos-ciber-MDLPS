# Roadmap — Proyecto Mini-SOAR

> Este documento es el seguimiento operativo del proyecto: qué está hecho, qué falta y el histórico de avance. Para la descripción general, arquitectura y stack, consulta el [README](../README.md) — aquí no se repite esa información.

**Cómo usar este documento:** marca cada casilla con `[x]` cuando termines la tarea, y anota la fecha al lado. Cuando cierres una fase entera, pásala al apartado de "Histórico" al final con un resumen de una línea.

---

## Nota sobre el uso de IA en este proyecto

Decisión tomada: la IA se usa **únicamente como apoyo al desarrollo**, con supervisión en todos los casos. No forma parte del sistema en sí (no hay detección ni respuesta basada en IA/ML en el alcance actual). El detalle y la justificación de esta decisión están en [`DECISIONS.md`](DECISIONS.md).

---

## Progreso general

| Fase                                                                  | Estado         | % completado |
| --------------------------------------------------------------------- | -------------- | ------------ |
| Fase 0 — Preparación                                                  | 🟡 En curso    | ~70%         |
| Fase 1 — Ingesta (Filebeat)                                           | 🟡 Casi lista  | ~90%         |
| Fase 2 — Normalización                                                | 🟡 En curso    | ~80%         |
| Fase 3 — Motor de detección                                           | 🟡 En curso    | ~75%         |
| Fase 4 — Motor de orquestación (playbooks)                            | 🟡 En curso    | ~80%         |
| Fase 5 — Capa de respuesta                                            | 🟡 Casi lista  | ~90%         |
| Fase 6 — Dashboard                                                    | 🟡 Casi lista  | ~90%         |
| Fase 7 — Entorno de pruebas y demo                                    | ⬜ No iniciada | 0%           |
| Fase 8 — Documentación y memoria                                      | ⬜ No iniciada | 0%           |
| Fase 9 — Extensiones para TFG (línea futura, fuera de alcance actual) | ⏸️ Aparcada    | —            |

_(Actualiza manualmente el estado: ⬜ No iniciada / 🟡 En curso / ✅ Completada, y el % aproximado)_

---

## Fase 0 — Preparación del entorno

**Objetivo:** tener todo listo para empezar a programar sin bloqueos técnicos.

- [x] Instalar Docker y Docker Compose _(20/09/2026 aprox.)_
- [x] Crear el repositorio del proyecto (Git) con estructura de carpetas inicial _(21/09/2026; GitHub)_
- [x] Definir estructura de carpetas
- [ ] Levantar una VM o contenedor vulnerable para pruebas (ej. Metasploitable) _(provisional: `sshd` en WSL, ver DEC-011; Metasploitable → Fase 7)_
- [ ] Instalar herramientas de ataque para pruebas (ej. `hydra`, `nmap`)
- [x] Crear un README inicial con la descripción del proyecto
- [ ] Configurar entorno virtual de Python y `requirements.txt` _(`requirements.txt` hecho; las pruebas se ejecutan dentro del contenedor; falta el entorno virtual local)_

📌 **Notas de esta fase:**

- Todos los comandos de Docker, git y SSH se ejecutan en la **terminal de WSL (Ubuntu)**, en la carpeta del repo. Desde la consola de Windows el montaje de `/var/log` no apunta al `/var/log` de Ubuntu y Filebeat no lee `auth.log` (hipótesis consistente con lo observado; se resolvió recreando Filebeat desde WSL).
- En Docker Desktop, los contenedores creados antes de reiniciar el ordenador pueden quedarse con un montaje vacío (visto en el dashboard: `app.py` no existe); se resuelve con `docker compose up -d --force-recreate <servicio>`.

---

## Fase 1 — Ingesta con Filebeat

**Objetivo:** capturar eventos de al menos una fuente de logs en tiempo real.

- [x] Instalar Filebeat (local o en contenedor Docker) _(19/10/2026; contenedor Docker, Filebeat 9.5.4)_
- [x] Configurar el módulo `system.auth` para capturar logs SSH _(19/10/2026; sustituido por un input `filestream` sobre `/var/log/auth.log`, porque el módulo necesita Elasticsearch; ver DEC-002)_
- [x] Probar que Filebeat detecta líneas nuevas en `/var/log/auth.log` _(19/10/2026; prueba con marcadores `logger`)_
- [x] Decidir el output: directo a tu API (Opción A) o vía Elasticsearch (Opción B) _(19/10/2026; ni A ni B: `output.file` + reenviador propio, ver DEC-002 y DEC-009)_
- [x] Configurar el output elegido en `filebeat.yml` _(19/10/2026)_
- [x] Crear el endpoint `/ingest` en tu backend para recibir eventos _(19/10/2026; idempotente, ver DEC-010)_
- [x] Verificar que un evento real (ej. login SSH fallido) llega correctamente al backend _(21-22/10/2026; intentos SSH fallidos reales llegan a SQLite)_
- [ ] (Opcional) Añadir el módulo `nginx` para capturar tráfico HTTP
- [ ] Documentar la configuración final de Filebeat usada _(parcial: DEC-002 y DEC-009; falta la sección de instalación del README)_

📌 **Notas de esta fase:**

- Evento real de Filebeat sin campos parseados: la hora, el programa y la IP están dentro de `message`. `@timestamp` es la hora de lectura (retraso observado de 2,6 a 7 s).
- `output.file` genera `events-AAAAMMDD.ndjson`; tras reiniciar Filebeat, un fichero nuevo `events-AAAAMMDD-1.ndjson`. Rotación por tamaño sin verificar.
- Filebeat no tenía política de reinicio y se quedó parado tras apagar el ordenador; añadido `restart: unless-stopped`.
- Latencia medida una vez: unos 19 s entre la hora de la línea de log y el envío del reenviador.

---

## Fase 2 — Normalización de eventos

**Objetivo:** convertir los eventos de distintas fuentes a un esquema común.

- [x] Diseñar el esquema interno de eventos (campos: `timestamp`, `source_ip`, `event_type`, `severity`, `raw_data`, etc.) _(21/10/2026; añadidos `username`, `port`, `host`, `raw_event_id`)_
- [x] Escribir el adaptador que traduce de ECS (formato de Filebeat) a tu esquema interno _(21/10/2026; expresiones regulares sobre `message`, ver DEC-010)_
- [x] Probar la normalización con eventos SSH reales _(22/10/2026; 5 eventos reales normalizados; falta una línea real de login correcto)_
- [ ] (Si se añadió Nginx) Probar la normalización con eventos HTTP reales
- [x] Guardar los eventos normalizados en base de datos (SQLite para empezar) _(22/10/2026)_
- [ ] Documentar el esquema de eventos elegido y su justificación (CEF / OCSF como referencia)

📌 **Notas de esta fase:**

- Solo se normalizan `Failed password`, `Invalid user` y `Accepted ...`; `pam_unix` y `Connection closed` se descartan para que un intento fallido no cuente varias veces.
- Pendiente: capturar una línea real de `Accepted password` y probar con claves públicas y con `hydra`.

---

## Fase 3 — Motor de detección

**Objetivo:** analizar eventos normalizados y generar alertas cuando corresponda.

- [x] Definir la primera regla de detección: fuerza bruta SSH (5 intentos fallidos en 60 s desde la misma IP) — 03/11/2026, DEC-012
- [x] Implementar el motor de reglas (evaluación de condiciones sobre eventos) — `backend/detector.py`, 03/11/2026
- [x] Probar la regla con intentos fallidos reales contra el `sshd` de WSL (hechos a mano) — 03/11/2026: 6 fallos en 24 s, 1 alerta
- [x] Regla de correlación: acceso correcto tras fallos (`ssh_login_after_failures`) — 22/11/2026, DEC-019
- [ ] Probar la regla con un ataque automatizado contra el objetivo aislado (Fase 7)
- [x] Segunda regla (por evento): `sudo` y `su` fallidos — 22/11/2026, DEC-018. No es el escaneo de puertos ni una fuente nueva (otras fuentes: trabajo futuro, sin verificar)
- [x] Guardar las alertas generadas en base de datos — tabla `alerts`, 03/11/2026
- [ ] (Opcional) Investigar el formato Sigma y adaptar 1-2 reglas Sigma existentes a tu motor
- [ ] Documentar cada regla implementada y su lógica (la primera, en DEC-012)

📌 **Notas de esta fase:**

- La regla cuenta solo `ssh_failed_login`: `ssh_invalid_user` se escribe además del primer fallo de un usuario inexistente y duplicaría el intento.
- Los valores 5/60 no están calibrados y todos los eventos de prueba vienen de `127.0.0.1`.
- La regla `ssh_login_after_failures` (DEC-019) usa umbral 3 y ventana 300 s sin calibrar, y no bloquea.
- Las reglas de `sudo`/`su` (DEC-018) no tienen ventana: una alerta por línea; severidad `medium` sin calibrar; una errata al teclear genera alerta.

---

## Fase 4 — Motor de orquestación (playbooks)

**Objetivo:** decidir automáticamente qué acción tomar ante cada alerta.

- [x] Diseñar el esquema YAML de un playbook (trigger, conditions, actions) — 03/11/2026, DEC-013
- [x] Implementar el parser que lee los playbooks desde ficheros YAML — `backend/orchestrator.py`
- [x] Implementar el motor que, al recibir una alerta, busca el playbook correspondiente y lo ejecuta
- [x] Crear el playbook 1: bloqueo de IP ante fuerza bruta SSH (la acción es simulada hasta la Fase 5)
- [x] Crear el playbook 2: notificación ante cualquier alerta de severidad alta (acción simulada hasta la Fase 5)
- [x] Crear el playbook 3: registro del incidente en base de datos
- [x] 4º, 5º y 6º playbook (`notify_sudo_failures`, `notify_su_failures`, `notify_login_after_failures`), solo aviso por Telegram — 22/11/2026, DEC-018 y DEC-019
- [x] Probar el flujo completo: alerta → playbook → acción ejecutada — 03/11/2026, con intentos fallidos reales de SSH
- [x] Documentar el diseño del motor de playbooks (justificar por qué es extensible) — DEC-013

📌 **Notas de esta fase:**

- `block_ip` y `notify_telegram` son simuladas por defecto (estado `simulated`) y reales desde la Fase 5 (ver DEC-016 y DEC-017).
- `block_ip` no actúa sobre loopback, así que una demostración de bloqueo necesita un ataque desde otra IP (en las pruebas, direcciones `10.99.0.x` añadidas a `lo`).

---

## Fase 5 — Capa de respuesta

**Objetivo:** ejecutar acciones reales sobre el sistema o notificar a un humano.

- [x] Implementar el bloqueo de IP vía `iptables` _(21/11/2026; agente en el host con cadena propia `MINISOAR`, DEC-016; `fail2ban` no usado)_
- [x] Probar que el bloqueo funciona realmente (la IP atacante deja de poder conectar) _(21/11/2026; con direcciones locales `10.99.0.x`: la conexión da `Connection timed out`; **falta probarlo con un atacante externo real**)_
- [x] Implementar el desbloqueo automático tras el tiempo definido _(21/11/2026; el agente retira la regla al caducar, incluso con el backend caído; en la demo, 2 min)_
- [x] Crear un bot de Telegram para las notificaciones _(21/11/2026; `@soarcito_bot`)_
- [x] Probar que la notificación llega correctamente al canal elegido _(21/11/2026; alerta, bloqueo aplicado y bloqueo retirado)_
- [x] Implementar el registro de incidentes en base de datos (histórico completo) _(`record_incident`, Fase 4; los bloqueos, en la tabla `blocks`)_
- [x] Documentar cada acción de respuesta implementada _(DEC-016 y DEC-017)_
- [ ] Probar el bloqueo contra un atacante en otra máquina (la IP de origen que ve `sshd` en WSL no está verificada)
- [ ] Automatizar el arranque del agente (hoy se lanza a mano con `sudo`)

📌 **Notas de esta fase:**

- El backend no ejecuta `iptables`: una prueba del 21/11 demostró que un contenedor no ve el firewall de Ubuntu (DEC-016). Lo aplica `agent/blocker.py`, que se lanza a mano con `sudo` en la terminal de WSL.
- `BLOCK_MODE=agent` activa el bloqueo real; sin esa variable `block_ip` sigue simulada. Las IP de WSL y su puerta de enlace van en `NEVER_BLOCK_IPS` para no bloquearse a sí mismo.
- Cuidado con Compose: las variables exportadas en la terminal tienen prioridad sobre `.env` (provocó que Telegram siguiera simulado). Usar otra terminal para el agente.
- El playbook de bloqueo está versionado con 2 minutos (demo); el valor previsto en uso normal es 60.

---

## Fase 6 — Dashboard

**Objetivo:** visualizar el estado del sistema y el histórico de incidentes.

- [x] Montar el esqueleto de la app en Streamlit _(04/11/2026; `dashboard/app.py` y `dashboard/data.py`, DEC-014)_
- [x] Vista 1: línea temporal de incidentes detectados _(eventos por minuto y tipo, y tabla de alertas e incidentes)_
- [x] Vista 2: listado de IPs bloqueadas actualmente (con tiempo restante) _(21/11/2026; bloqueos reales de la Fase 5 junto a los simulados u omitidos)_
- [x] Vista 3: histórico de playbooks ejecutados
- [x] Vista 4: métricas básicas (nº de incidentes, tiempo medio de respuesta)
- [x] Conectar el dashboard a la base de datos real del sistema _(solo lectura)_
- [x] Añadir caché (`@st.cache_data`) a las consultas pesadas _(5 s)_
- [x] Revisar que el dashboard se actualiza correctamente _(botón manual y actualización automática opcional cada 10 s; 16 tests)_
- [ ] Cuidar el diseño visual mínimo (colores, orden, legibilidad) _(funcional, sin pulir)_
- [ ] Capturas del dashboard con datos reales en el entorno de la alumna, para la memoria

📌 **Notas de esta fase:**

- El dashboard no escribe nunca en la base de datos (conexión `mode=ro`).
- La respuesta media incluye el tiempo del atacante y el retraso de Filebeat; no mide solo al sistema.
- La pestaña de bloqueos une la tabla `blocks` (reales) con las acciones simuladas, omitidas o fallidas; la prueba visual con datos reales falta en las capturas de la memoria.

---

## Fase 7 — Entorno de pruebas y demo

**Objetivo:** tener un entorno reproducible para demostrar el sistema funcionando de principio a fin.

- [ ] Escribir el `docker-compose.yml` que levanta todo el sistema (Filebeat + backend + dashboard + BD)
- [ ] Probar que `docker compose up` levanta el sistema completo sin errores manuales
- [ ] Preparar el escenario de ataque (VM vulnerable + `hydra` u otra herramienta)
- [ ] Ensayar la demo completa: ataque → detección → playbook → bloqueo → notificación → dashboard actualizado
- [ ] Grabar un vídeo de la demo como respaldo (por si algo falla en directo)
- [ ] Preparar un guion breve de la demo para la presentación

📌 **Notas de esta fase:**

- 21/11/2026: primer ensayo parcial de extremo a extremo (ataque manual con direcciones locales → alerta → bloqueo real → Telegram → retirada). Faltan el ensayo en frío, el atacante en otra máquina, las capturas y el vídeo de respaldo.

---

## Fase 8 — Documentación y memoria

**Objetivo:** dejar todo el trabajo justificado y listo para la entrega/defensa.

- [ ] Redactar la introducción y justificación del proyecto (por qué un mini-SOAR)
- [ ] Redactar el estado del arte (comparación con SOAR comerciales: Splunk SOAR, TheHive+Cortex, Shuffle)
- [ ] Redactar la metodología (arquitectura por capas y justificación de cada tecnología — apoyarse en `DECISIONS.md`)
- [ ] Redactar la implementación (una sección por capa)
- [ ] Redactar la evaluación (tiempos de detección/respuesta, falsos positivos observados)
- [ ] Redactar las conclusiones y líneas futuras (enlazando con el posible TFG y la Fase 9)
- [ ] Revisar y pulir el documento final
- [ ] Preparar las diapositivas de la defensa

📌 **Notas de esta fase:**

---

## Fase 9 — Extensiones para el TFG (línea futura — fuera del alcance actual)

**Estado:** ⏸️ Aparcada deliberadamente. No se incluye en el desarrollo de la asignatura.

**Motivo de la decisión:** ver [`DECISIONS.md`](DECISIONS.md).

**Objetivo (si en el futuro se retoma):** ampliar el proyecto más allá del alcance de la asignatura, incorporando detección basada en Machine Learning.

- [ ] Elegir dataset (CICIDS2017 u otro equivalente) y estudiar sus features
- [ ] Preprocesar y hacer feature engineering (agregación por ventanas de tiempo)
- [ ] Entrenar un modelo baseline (Isolation Forest, no supervisado)
- [ ] Entrenar un modelo supervisado (Random Forest) para comparar resultados
- [ ] Evaluar: precisión, recall, falsos positivos, comparando ambos enfoques
- [ ] Integrar el modelo entrenado como "motor de detección nº 2", alimentando al mismo motor de orquestación
- [ ] Generar un dataset propio con ataques simulados en el entorno de pruebas, para validar que el modelo generaliza más allá del dataset académico
- [ ] Integrar el mapeo de detecciones con el marco MITRE ATT&CK
- [ ] Migrar la base de datos de SQLite a PostgreSQL

📌 **Notas de esta fase:**

---

## Histórico de avance

> Cada vez que cierres una fase, resume aquí en una línea qué se hizo y cuándo.

| Fecha      | Fase   | Resumen de lo realizado                                                                                                       |
| ---------- | ------ | ----------------------------------------------------------------------------------------------------------------------------- |
| 21/09/2026 | Fase 0 | Repositorio en GitHub, estructura de carpetas, README, `docker-compose.yml` con backend y dashboard.                          |
| 19/10/2026 | Fase 1 | Filebeat (Docker) lee `auth.log` real y escribe NDJSON; `/ingest` y reenviador propio (DEC-002 revisada, DEC-009).            |
| 22/10/2026 | Fase 2 | Normalización de eventos `sshd` y guardado en `events` (DEC-010); 40 tests pasando en el contenedor.                          |
| 03/11/2026 | Fase 3 | Primera regla (fuerza bruta SSH, DEC-012): alertas en `alerts`; 58 tests; probada con intentos fallidos reales.               |
| 03/11/2026 | Fase 4 | Motor de playbooks YAML (DEC-013): 3 playbooks, acciones registradas en `action_log`; 99 tests; probado de extremo a extremo. |
| 04/11/2026 | Fase 6 | Dashboard de solo lectura (DEC-014): resumen, línea temporal, alertas e incidentes, playbooks y bloqueos; 16 tests.           |
| 16/11/2026 | Fase 6 | Bloque de tiempo de respuesta (mediana y tabla por alerta) y gráfico en UTC (DEC-014); 24 tests. |
| 21/11/2026 | Fase 5 | Bloqueo real de IP con un agente en el host y desbloqueo automático (DEC-016); notificaciones reales por Telegram (DEC-017). Probado con direcciones locales. |
| 21/11/2026 | Fase 6 | Pestaña de bloqueos reales en el dashboard (tabla `blocks`). |
| 22/11/2026 | Fase 3/4 | Segunda regla (`sudo` y `su` fallidos, por evento, DEC-018) y dos playbooks de aviso por Telegram; probado en vivo con la terminal de la alumna. |
| 22/11/2026 | Fase 3/4 | Regla de correlación «acceso correcto tras fallos» (DEC-019), severidad crítica y aviso por Telegram; probada en vivo. Primera línea real de `Accepted` capturada. |
| 22/11/2026 | Fase 6 | Dashboard más visual: pestaña Resumen (alertas por regla), pastillas por severidad con icono, tablas legibles, colores fijos por tipo de evento y agrupación por hora/día en periodos largos; 44 tests. |
| 16/11/2026 | Fase 1 | Reducción de la latencia de la ingesta (DEC-015): de **_ s a _** s.                                                           |

---

## Bloqueos y decisiones pendientes

> Anota aquí cualquier duda, bloqueo técnico o decisión que necesites consultar (con tu tutor, con compañeros, o en tus sesiones de trabajo).

- [ ] SQLite sobre un montaje de `C:\` en Docker Desktop: funciona en las pruebas, pero no se ha probado con concurrencia ni con carga.
- [ ] `/ingest` sin autenticación (mitigado publicando el puerto solo en `127.0.0.1`).
- [ ] Objetivo de ataque aislado (Metasploitable o contenedor) para la Fase 7.
- [x] Fase 3: regla de fuerza bruta SSH — hecha el 03/11/2026. Segunda regla (`sudo`/`su`) hecha el 22/11/2026 (DEC-018). Falta la prueba con un ataque automatizado.
