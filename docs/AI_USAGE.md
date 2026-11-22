# Registro del uso de la IA

> Registro del uso de IA en el desarrollo del Mini-SOAR. Complementa el apartado 6 de la memoria de la segunda entrega y las decisiones de [`DECISIONS.md`](DECISIONS.md) (DEC-008). Se elaboró a posteriori a partir de la conversación de trabajo; a partir de la segunda entrega se actualiza con cada tarea.

## Herramientas

- **Claude** (Anthropic), únicamente en modo conversación. **Claude Code no se ha utilizado**, aunque la primera entrega lo preveía.
- La IA **no** forma parte del sistema (DEC-008): la detección y la respuesta son deterministas.

## Escala de automatización

| Nivel | Descripción |
| --- | --- |
| N1 | Asistencia puntual: consultas y explicaciones |
| N2 | Generación de fragmentos revisados línea a línea |
| N3 | Generación de ficheros completos con pruebas, validados después por la alumna mediante ejecución |
| N4 | Desarrollo agéntico completo: la IA ejecuta, prueba y aplica cambios sin intervención. **No se ha usado** |

## Registro por tarea

| Fecha | Tarea | Nivel | Qué hizo la IA | Qué hizo la alumna | Validación |
| --- | --- | --- | --- | --- | --- |
| Entrega 1 | Planteamiento, análisis de herramientas y memoria | N3 | Borradores y estructura | Decidió el planteamiento y revisó | Revisión manual |
| 21/09 | Esqueleto: `docker-compose.yml`, FastAPI, Streamlit, Dockerfiles | N3 | Generó los ficheros | Los colocó y los ejecutó después | `docker compose up` |
| 19/10 | Configuración de Filebeat y diagnóstico de la lectura de logs | N2 | Propuso configuración y pruebas | Ejecutó y aportó las salidas | Marcas con `logger` (P1) |
| 19–22/10 | `/ingest`, normalizador, reenviador y Dockerfile | N3 | Generó y probó los ficheros en su entorno | Los validó en el suyo y decidió el diseño | pytest, integración, ejecución real |
| 21–22/10 | Tests (40) y script de integración | N3 | Generó los tests | Ejecutó tests y herramientas de calidad | `40 passed`, ruff, bandit, pip-audit |
| 19–22/10 | Depuración de incidencias de Docker y WSL | N1–N2 | Diagnosticó a partir de las salidas | Ejecutó los comandos y reportó | Ejecución real |
| 19–22/10 | Documentación: DECISIONS, ROADMAP, README y memoria | N3 | Redactó los documentos | Los revisó y los incorporó al repositorio | Revisión manual |
| 03/11 | `docs/LOGS.md`: logs de entrada de la herramienta | N3 | Redactó el documento con las líneas reales | Aportó las líneas desde `raw_events` y lo incorporó | Contraste con la tabla `events`; recuento sin cambios tras los arranques de `sshd` (5 eventos) |
| 03/11 | Fase 3: regla de fuerza bruta (`detector.py`, `test_detector.py`, cambios en `main.py`) y documentación | N3 | Diseñó y generó el código y los tests; probó en su entorno (58 tests) y escribió los ficheros en la carpeta del repositorio | Ejecutó los 58 tests en su contenedor, hizo el ataque a mano y aportó las salidas | `58 passed`, alerta real en `alerts` (6 fallos en 24 s) |
| 03/11 | Fase 4: motor de playbooks (`orchestrator.py`, `test_orchestrator.py`, 3 playbooks YAML, cambios en `main.py`) y documentación | N3 | Diseñó y generó el código y los tests; los probó en su entorno (99 tests) y escribió los ficheros en la carpeta del repositorio | Ejecutó los 99 tests en su contenedor, repitió el ataque a mano y aportó las salidas | `99 passed`, acciones y alerta reales en `action_log` e `incidents` |
| 04/11 | Fase 6: dashboard (`dashboard/app.py`, `data.py`, 16 tests, ajuste del puerto en `docker-compose.yml`) y documentación | N3 | Diseñó y generó el código y los tests; los probó en su entorno y escribió los ficheros en la carpeta del repositorio | Ejecutó los 16 tests en su contenedor y decidió hacer el commit | `16 passed` en su contenedor; inspección visual solo en el entorno de la IA (pendiente en el de la alumna) |
| 16/11 | Dashboard: bloque «Tiempo de respuesta» con mediana y tabla por alerta, y gráfico en UTC (`dashboard/app.py`, `data.py`, `charts.py`, tests) | N3 | Diseñó y generó el cambio y sus tests, los probó en su entorno (24 tests) y escribió los ficheros en la carpeta del repositorio | Detectó el problema en el dashboard, decidió el diseño del bloque, ejecutó las consultas y aportó las salidas | `24 passed` en su contenedor (confirmado por la alumna) |
| 21/11 | Fase 5: bloqueo real de IP (`backend/blocks.py`, `agent/blocker.py`, endpoints `/agent/*`, cambios en `orchestrator.py` y `docker-compose.yml`, `.env.example`) y sus tests | N3 | Propuso el diseño, diseñó una prueba para decidir dónde ejecutar `iptables`, generó el código y los tests, los probó en su entorno y escribió los ficheros en la carpeta del repositorio | Ejecutó la prueba de red, decidió el diseño, instaló `iptables`, arrancó el agente y realizó los ataques manuales; hizo los commits | Prueba del contenedor (no ve el firewall de Ubuntu); regla aplicada y retirada; `ssh` colgado con la regla activa; `122 passed` y `15 passed` en su entorno |
| 21/11 | Fase 5: Telegram real (`orchestrator.py`, `test_telegram.py`), mensaje de alerta y avisos de bloqueo aplicado/retirado | N3 | Generó el código y los tests y los probó con la red simulada | Creó el bot, guardó el token en `.env`, depuró la configuración y comprobó los mensajes en el móvil | Mensajes recibidos (alerta, 🔒 y 🔓); mutación sobre el aviso; `128 passed` en el entorno de la IA |
| 21/11 | Fase 6: pestaña de bloqueos reales (`dashboard/app.py`, `data.py`, tests) | N3 | Generó el cambio y 8 tests, los probó (32 tests) y escribió los ficheros | Fusionó las ramas, ejecutó los tests y comprobó el panel | `32 passed` en el entorno de la IA; la alumna comunicó que su ejecución fue correcta (sin cifra); mutación sobre el filtro de duplicados |
| 22/11 | Documentación de la Fase 5 (DEC-016, DEC-017, ROADMAP, README, este registro) | N3 | Redactó los textos a partir de lo ocurrido y escribió los ficheros en la carpeta del repositorio | Autorizó la redacción; debe revisarla y completar las cifras de `main` | Revisión manual pendiente |
| 22/11 | Reglas por evento para `sudo` y `su` fallidos (`normalizer.py`, `detector.py`, `test_privilege_rules.py`, 2 playbooks) y su documentación (DEC-018, ROADMAP, README, LOGS, este registro) | N3 | Propuso las opciones, generó el código y los tests, los probó en su entorno y escribió los ficheros en la carpeta del repositorio; redactó la documentación | Eligió las reglas, aportó las líneas reales de `sudo` y `su`, ejecutó los tests y las pruebas en su terminal y comprobó los avisos de Telegram; hizo los commits | Tests sin errores en su contenedor; `su` y `sudo` reales con aviso en Telegram; mutación sobre `PWD=`; documentación pendiente de su revisión |
| 22/11 | Regla de correlación `ssh_login_after_failures` (`detector.py`, `test_login_after_failures.py`, playbook) y DEC-019 | N3 | Propuso las opciones de regla, diseñó el umbral para que la demostración no active el bloqueo, generó el código y los tests y los probó con tres mutaciones; leyó la línea real de la copia de la base de datos (solo lectura) | Eligió la regla, hizo la prueba real con `10.99.0.2` y comprobó el aviso de Telegram; hizo los commits | `13 passed` en su contenedor; alerta 18 crítica real; revisión de la documentación pendiente |
| 22/11 | Dashboard más visual (`dashboard/app.py`, `data.py`, `charts.py`, tests) | N3 | Diseñó el cambio, eligió y validó la paleta con el script de la guía de visualización, generó el código y los tests y revisó capturas del panel renderizado con la base de datos real; corrigió dos fallos visuales que vio en ellas (gráfico aplastado y línea temporal vacía en periodos largos) | Pidió el cambio visual; debe abrir el panel en su navegador y revisarlo; hace los commits | `44 passed` y ruff limpio en el entorno de la IA; capturas del entorno de la IA (no del navegador de la alumna) |
| 21–25/10 | Comprobación del estado del repositorio | N1 | Leyó el repositorio y la base de datos **solo en modo lectura**, con autorización | Concedió el acceso | — |

La IA no ha hecho commits: todos los commits los hace la alumna. Sí ha **escrito ficheros directamente en la carpeta del repositorio** de la alumna mediante el acceso concedido (`README.md` y `docs/AI_USAGE.md` el 25/10; los ficheros de las Fases 3, 4 y 6 y su documentación el 03 y el 04/11; los de la Fase 5, el panel de bloqueos y la documentación el 21 y el 22/11); la alumna los ejecuta y los versiona. Además, el 21/11 la IA ejecutó comandos en la carpeta del repositorio (pruebas, scripts de edición, `git` de lectura) y, por un error propio (ver el error 20), **movió dos ficheros de bloqueo de Git** (`.git/stale-index-lock` y `.git/stale-index-lock-2`) que ella misma había dejado. Antes de la segunda entrega nada de esto figuraba en el registro.

## Errores de la IA detectados y corregidos

| # | Error o comportamiento incorrecto | Detección | Corrección |
| --- | --- | --- | --- |
| 1 | Propuso `output.http` en Filebeat, que no existe | Documentación oficial | `output.file` + reenviador (DEC-002 rev., DEC-009) |
| 2 | Supuso campos parseados por `system.auth` sin Elasticsearch | Evento real | Normalizador propio (DEC-010) |
| 3 | Etiqueta de imagen mal escrita, falta `--strict.perms=false`, `version:` obsoleta | Errores de arranque y `docker compose config` | Corregidos |
| 4 | Criterio de validación insuficiente (tamaño/fecha de `auth.log`) | Revisión crítica | Marcas únicas con `logger` |
| 5 | Comando de inspección que creó un volumen sin etiquetas y dio salida vacía engañosa | Salida inesperada | Recrear el volumen con Compose |
| 6 | Supuso orden de ficheros rotados por nombre | `events-20261019-1.ndjson` | Orden por (fecha, número) |
| 7 | Contador del reenviador incluía líneas rechazadas | Test de integración | Corregido |
| 8 | JSON corrupto reintentado en cada arranque | Test de migración | Se marca como procesado |
| 9 | Previsión errónea de avisos de `ruff` (2 frente a 6) | Ejecución en el contenedor | `UP017` corregido; `EXE002` ignorado y justificado |
| 10 | Instrucciones sin indicar la terminal | Filebeat sin eventos nuevos | Norma: todo en la terminal de WSL |
| 11 | Propuso que la regla de fuerza bruta contara `ssh_invalid_user` y `ssh_failed_login` juntos, lo que cuenta de más (un usuario inexistente genera ambos) | Revisión de las líneas reales de `sshd` antes de escribir el código | La regla cuenta solo `ssh_failed_login`; test específico y DEC-012 |
| 12 | Un test sobre YAML inseguro (`!!python/...`) pasaba aunque el código fuera vulnerable: rechazaba el fichero en ambos casos y no comprobaba que no se ejecutara nada | Alteración provocada a propósito (cambiar `safe_load` por `unsafe_load`): los tests seguían pasando | Test reescrito para comprobar el efecto real (que no se crea un fichero); ahora la alteración se detecta |
| 13 | El primer código del dashboard montaba el texto de las consultas SQL y tenía avisos de `ruff` y `bandit` (B608) | Ejecución de `ruff` y `bandit` en el entorno de la IA antes de entregar | Consultas fijas con límite de filas; avisos resueltos |
| 14 | El dashboard mostraba la «respuesta media», sensible a valores atípicos y mezclada con el tiempo del atacante, y un gráfico con la hora local del navegador pese al aviso «Horas en UTC» | La alumna vio 263 s y un eje con horas que no eran UTC (04:07 frente a 15:07 UTC) | Bloque con mediana y tabla por alerta; gráfico con escala UTC y test que lo comprueba |
| 15 | Propuso `echo 'TELEGRAM_CHAT_ID=' >> .env` sin comprobar que el fichero acabara en salto de línea: la variable se pegó al final del token y Telegram respondía 404 | La alumna comprobó que la línea quedaba a continuación del token | Dos líneas separadas; norma: añadir a un fichero comprobando el salto de línea final |
| 16 | Indicó `cp .env.example .env` sin avisar de que sobrescribe un `.env` existente (el aviso llegó después) | Revisión posterior de la propia instrucción | Aviso añadido; el README usa `[ -f .env ] \|\| cp .env.example .env` |
| 17 | Sugirió consultar la base de datos con `sqlite3` desde Ubuntu, que no podía abrirla por los permisos del montaje, y dio la orden `docker compose exec backend python -m pytest` omitiendo la instalación de las dependencias de desarrollo que el README ya documentaba | Errores `unable to open database file` y `No module named pytest` | Consultas desde el contenedor en modo solo lectura y tests con `pip install -r requirements-dev.txt` |
| 18 | No anticipó que `set -a; . ./.env` en la terminal dejaba variables exportadas que **tienen prioridad sobre `.env`** en Compose, de modo que Telegram siguió simulado con `.env` correcto | El resultado `simulated` con las longitudes correctas en `.env` | `unset` de las variables y nota en el ROADMAP: usar otra terminal para el agente |
| 19 | Prueba de ataque con un usuario inexistente y diagnóstico del silencio posterior: el motivo real era que el servicio `filebeat` estaba parado, algo que se pudo ver antes con `docker compose ps` | Salida de `docker compose ps` con solo tres servicios | Arrancado el servicio; guía de arranque con los cuatro servicios en `Up` |
| 20 | Un `git stash` innecesario y un `git diff` lanzados desde un entorno sin permiso de borrado dejaron dos `index.lock` huérfanos que habrían bloqueado los commits de la alumna | La propia salida de Git (`unable to unlink … index.lock`) | Ficheros movidos a `.git/stale-index-lock*` y comprobación de que no se perdió ningún cambio; uso posterior de `--no-optional-locks` |
| 21 | Los tests nuevos del backend importaban fixtures de otro fichero y tenían avisos de `ruff` (F811, BLE001, RUF100, I001); un test del panel comparaba con `None` cuando pandas devuelve `NaN`; el agente heredó reglas de `ruff` sin configuración propia | `ruff` y `pytest` en el entorno de la IA, antes de entregar | Corregido; `agent/ruff.toml` con las excepciones justificadas |
| 22 | Escribió la expresión de `sudo` a partir de **una sola línea real**, que incluía `PWD=`, y lo dejó como campo obligatorio; una segunda línea real, sin `PWD=`, no se detectó y no llegó el aviso. | La alumna: «solo ha llegado la de su»; luego, la línea de `auth.log` y la base de datos | `PWD=` opcional, test con la línea real nueva y una variante falsificada; prueba de mutación. Norma: una expresión escrita con una muestra se declara no verificada para otras variantes |

## Límites encontrados

- Afirma con seguridad capacidades inexistentes y puede repetirlo.
- Sus pruebas en un entorno propio no sustituyen la ejecución en el entorno real.
- Puede dar por supuestos detalles del entorno o prever mal el resultado de una herramienta.
- Generaliza a partir de una sola muestra de datos reales (error 22).

## Reglas de uso desde ahora

1. Toda afirmación técnica se verifica con documentación oficial o ejecución; se indica qué está verificado y qué no.
2. Los ficheros se entregan y validan uno a uno.
3. Las instrucciones indican siempre en qué terminal se ejecutan.
4. Una rama por tarea y la línea `Asistido-por: Claude` en los commits nuevos *(compromiso para la siguiente etapa; no se aplicó en las anteriores y el historial no se ha reescrito)*.
5. Los comandos que añaden líneas a un fichero comprueban el salto de línea final, y los que sobrescriben ficheros avisan antes (errores 15 y 16).
