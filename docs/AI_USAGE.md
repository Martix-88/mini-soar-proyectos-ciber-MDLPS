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
| 16/11 | Dashboard: bloque «Tiempo de respuesta» con mediana y tabla por alerta, y gráfico en UTC (`dashboard/app.py`, `data.py`, `charts.py`, tests) | N3 | Diseñó y generó el cambio y sus tests, los probó en su entorno (24 tests) y escribió los ficheros en la carpeta del repositorio | Detectó el problema en el dashboard, decidió el diseño del bloque, ejecutó las consultas y aportó las salidas | Pendiente: `24 passed` en su contenedor |
| 21–25/10 | Comprobación del estado del repositorio | N1 | Leyó el repositorio y la base de datos **solo en modo lectura**, con autorización | Concedió el acceso | — |

La IA no ha hecho commits: todos los commits los hace la alumna. Sí ha **escrito ficheros directamente en la carpeta del repositorio** de la alumna mediante el acceso concedido (`README.md` y `docs/AI_USAGE.md` el 25/10; los ficheros de las Fases 3, 4 y 6 y su documentación el 03 y el 04/11); la alumna los ejecuta y los versiona. Antes de la segunda entrega esto no figuraba en el registro.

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

## Límites encontrados

- Afirma con seguridad capacidades inexistentes y puede repetirlo.
- Sus pruebas en un entorno propio no sustituyen la ejecución en el entorno real.
- Puede dar por supuestos detalles del entorno o prever mal el resultado de una herramienta.

## Reglas de uso desde ahora

1. Toda afirmación técnica se verifica con documentación oficial o ejecución; se indica qué está verificado y qué no.
2. Los ficheros se entregan y validan uno a uno.
3. Las instrucciones indican siempre en qué terminal se ejecutan.
4. Una rama por tarea y la línea `Asistido-por: Claude` en los commits nuevos *(compromiso para la siguiente etapa; no se aplicó en las anteriores y el historial no se ha reescrito)*.
