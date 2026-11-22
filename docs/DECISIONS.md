# Registro de decisiones técnicas (Decision Log)

> Este documento recoge las decisiones técnicas importantes tomadas durante el desarrollo, con su justificación y las alternativas descartadas. No repite el "qué" del README (eso ya está descrito allí) — aquí se explica el **por qué** de cada elección.
>
> Utilidad directa: este documento es la base de la sección de **metodología y justificación técnica** de la memoria. Cada entrada nueva que añadas aquí durante el desarrollo te ahorra tiempo de redacción más adelante.

**Formato de cada entrada:** Contexto → Decisión → Alternativas consideradas → Justificación → Estado.

---

## DEC-001 — Filebeat como capa de ingesta

- **Contexto:** se necesita capturar logs del sistema (SSH, Nginx) en tiempo real, de forma fiable y sin reinventar la gestión de rotación de ficheros, reconexión, etc.
- **Decisión:** usar Filebeat (Elastic) como agente de ingesta.
- **Alternativas consideradas:** script propio en Python con `watchdog` leyendo los ficheros de log directamente.
- **Justificación:** Filebeat ya resuelve problemas no triviales (rotación de logs, backpressure, multilinea) y trae módulos preconfigurados para fuentes comunes (`system`, `nginx`) que parsean automáticamente los campos relevantes. Es además un estándar real de la industria, lo que refuerza la justificación técnica en la memoria frente a una solución "casera".
- **Estado:** ✅ Adoptada

---

## DEC-002 — Output de Filebeat directo a la API propia (sin Elasticsearch)

- **Contexto:** Filebeat necesita un destino al que enviar los eventos capturados.
- **Decisión:** Filebeat envía los eventos directamente a un endpoint HTTP propio (`/ingest` en el backend), sin pasar por Elasticsearch.
- **Alternativas consideradas:** Filebeat → Elasticsearch → backend consulta Elasticsearch (stack Elastic completo).
- **Justificación:** la opción con Elasticsearch añade una capa de infraestructura (instalación, indexado, consultas) que no aporta valor al alcance del MVP de la asignatura. La opción directa es más simple de desplegar y mantener, y sigue apoyándose en la normalización ECS que ya hace Filebeat _(matiz: ver la revisión del 19/10/2026; sin Elasticsearch, Filebeat solo aporta metadatos ECS básicos y el parseo de campos lo hace el adaptador propio)_.
- **Estado:** ✅ Adoptada · **Revisar en TFG:** sí, como ampliación natural si se quiere mostrar el stack Elastic completo.

### Revisión 19/10/2026 — mecanismo de envío

- **Hallazgo:** Filebeat no admite salida HTTP (outputs soportados: Elasticsearch, Logstash, Kafka, Redis, File, Console). Además, el parseo de los módulos (`system.auth`) depende de pipelines de Elasticsearch, por lo que sin él Filebeat solo aporta metadatos.
- **Decisión:** se mantiene la decisión de no usar Elasticsearch. Filebeat (input `filestream` sobre `/var/log/auth.log`) escribe NDJSON con `output.file`, y un reenviador propio en Python lo envía a `/ingest`. La extracción de campos pasa al adaptador propio, con expresiones regulares sobre `message`.
- **Evidencia:** evento real capturado con Filebeat 9.5.4 y ficheros `events-AAAAMMDD[-N].ndjson` generados por `output.file` (permisos 0600; un reinicio abre fichero nuevo).
- **Limitación:** Elastic describe `output.file` como salida pensada para pruebas, así que es una solución de compromiso.
- **Estado:** ✅ Implementada y validada de extremo a extremo con eventos reales (19-22/10/2026); ver DEC-009 (reenviador) y DEC-010 (normalización).

---

## DEC-003 — SQLite como base de datos

- **Contexto:** hay que persistir eventos normalizados, alertas, incidentes y estado de IPs bloqueadas.
- **Decisión:** usar SQLite.
- **Alternativas consideradas:** PostgreSQL.
- **Justificación:** el volumen de datos de una demo académica no requiere un motor de base de datos con concurrencia real ni instalación de un servicio aparte. SQLite es un único fichero, cero configuración, suficiente para el alcance actual.
- **Estado:** ✅ Adoptada · **Revisar en TFG:** sí, si se escala a un volumen de eventos real o se necesita concurrencia.

---

## DEC-004 — Streamlit para el dashboard (en vez de FastAPI + React)

- **Contexto:** se necesita un panel visual con histórico de incidentes, IPs bloqueadas y métricas.
- **Decisión:** construir el dashboard con Streamlit.
- **Alternativas consideradas:** backend en FastAPI + frontend en React.
- **Justificación:** React exige mantener dos proyectos separados (API + frontend), gestión de estado, build y CORS — coste de desarrollo alto para un dashboard de consulta puntual, no de alta concurrencia. Streamlit permite un dashboard funcional en un único script de Python, leyendo directamente de la base de datos, sin sacrificar nada relevante en rendimiento a esta escala (la diferencia de latencia por el re-render completo de Streamlit es del orden de milisegundos, imperceptible con el volumen de datos de una demo). La decisión es reversible: al mantener el backend real (ingesta, detección, orquestación) completamente desacoplado del dashboard, migrar a React en el futuro no requeriría tocar el núcleo del sistema.
- **Estado:** ✅ Adoptada · **Revisar en TFG:** solo si el propio dashboard se convierte en objeto de estudio, o si se necesita actualización fluida en tiempo real (websockets).

---

## DEC-005 — Telegram como canal de notificación (en vez de Slack)

- **Contexto:** el sistema necesita avisar en el momento cuando se ejecuta una acción de respuesta.
- **Decisión:** usar un bot de Telegram (`python-telegram-bot`).
- **Alternativas consideradas:** webhook de Slack.
- **Justificación:** crear un bot de Telegram es inmediato (vía BotFather) y no requiere configurar un workspace como Slack. Para el alcance del proyecto, un único canal de notificación es suficiente.
- **Estado:** ✅ Adoptada

---

## DEC-006 — Reglas propias + Sigma como referencia (no Sigma al completo)

- **Contexto:** el motor de detección necesita un formato de reglas.
- **Decisión:** implementar un motor de reglas propio y sencillo, adaptando 1-2 reglas del estándar abierto Sigma como prueba de concepto.
- **Alternativas consideradas:** construir el motor de detección íntegramente sobre el estándar Sigma.
- **Justificación:** adoptar Sigma al completo desde el inicio añade complejidad de parsing e interpretación que no es el foco diferencial del proyecto (el foco está en la orquestación). Usar reglas propias simples para el MVP y citar/adaptar Sigma como referencia de estándar de industria da el mismo valor académico con menos riesgo de desviar tiempo del núcleo del proyecto.
- **Estado:** ✅ Adoptada

---

## DEC-007 — Exclusión de Machine Learning del pipeline de detección (Fase 9 aparcada)

- **Contexto:** se evaluó la posibilidad de usar IA/ML (Isolation Forest, Random Forest, o incluso LLMs) para detectar patrones de intrusión en los logs.
- **Decisión:** no incluir detección basada en ML en el alcance actual del proyecto. Queda documentada como línea futura (Fase 9 del roadmap).
- **Alternativas consideradas:** detección de anomalías no supervisada (Isolation Forest) sobre eventos agregados; clasificación supervisada con el dataset CICIDS2017; enriquecimiento de alertas vía LLM.
- **Justificación:** aunque la vía de ML es técnicamente viable y de coste económico nulo (modelos clásicos, sin necesidad de GPU), introducirla ahora añadiría alcance (dataset, entrenamiento, evaluación, justificación de sesgos) incompatible con el tiempo disponible de la asignatura, y comprometería el carácter determinista y explicable que se ha priorizado para el sistema de respuesta automática. Se documenta como ampliación natural para el TFG.
- **Estado:** ⏸️ Aparcada (no descartada)

---

## DEC-008 — Uso de IA como apoyo al desarrollo, no como parte del sistema

- **Contexto:** definir el rol de las herramientas de IA (asistentes de código, LLMs) en el propio proceso de construcción del proyecto.
- **Decisión:** la IA se usa exclusivamente como apoyo al desarrollo (código boilerplate, reglas Sigma, debugging, documentación, redacción de borradores), siempre con supervisión y revisión propia. No participa en el pipeline de detección/respuesta del sistema.
- **Justificación:** mantiene el sistema auditable y evita los riesgos propios de introducir componentes no deterministas (alucinaciones, inyección de prompts vía logs) en una pieza que ejecuta acciones reales como bloqueos de IP.
- **Estado:** ✅ Adoptada

---

## DEC-009 — Reenviador propio entre Filebeat y el backend

- **Contexto:** consecuencia de la revisión de DEC-002. Filebeat no puede enviar por HTTP y escribe los eventos en ficheros NDJSON (`output.file`); alguien debe llevarlos hasta `/ingest`.
- **Decisión:** un servicio propio en Python (`ingest/forwarder.py`, contenedor `forwarder`) que lee los ficheros `events-AAAAMMDD[-N].ndjson`, envía cada línea completa por POST a `/ingest` y recuerda hasta dónde ha leído (fichero de estado en un volumen propio). Usa solo la librería estándar de Python.
- **Alternativas consideradas:** Filebeat → Logstash → salida HTTP; Filebeat → Redis o Kafka y el backend como consumidor; que el propio backend lea los ficheros NDJSON. _(Valoradas por razonamiento, sin implementarlas ni probarlas.)_ Las dos primeras añaden un servicio de infraestructura pesado que contradice el motivo de DEC-002; la tercera acopla el backend al formato de ficheros de Filebeat y a su directorio de salida.
- **Justificación:** componente pequeño (~140 líneas), sin dependencias, con un comportamiento fácil de explicar y de probar:
    - solo avanza el puntero tras un envío correcto, de modo que si el backend está caído reintenta sin perder eventos;
    - una línea rechazada (HTTP 4xx) se registra y se omite, para que una línea defectuosa no bloquee la cola;
    - no envía líneas a medio escribir;
    - ordena los ficheros por (fecha, número) y no por nombre, porque `events-20261019-1.ndjson` va después de `events-20261019.ndjson`;
    - si reenvía algo dos veces, el backend lo ignora (clave `event_key`, ver DEC-010).
- **Evidencia:** 12 comprobaciones de integración contra el backend real (`testing/forwarder_integration_check.py`: backend caído y recuperado, línea incompleta, estado perdido o corrupto, fichero `-1`, líneas basura, fichero borrado, caída a mitad). En ejecución real, el primer arranque registró `Connection refused` y reintentó hasta enviar 5 eventos; tras reiniciar el reenviador y tras una caída de Filebeat (código 255) no aparecieron duplicados.
- **Limitaciones conocidas:**
    - `output.file` está descrito por Elastic como salida pensada para pruebas (ver DEC-002);
    - latencia medida una sola vez: unos 19 s entre la hora de la línea de log y el envío, sin desglosar entre Filebeat y reenviador;
    - se ejecuta como root porque Filebeat escribe los ficheros con permisos 0600;
    - `/ingest` no tiene autenticación; mitigación actual: el puerto del backend solo se publica en `127.0.0.1`;
    - no verificada la rotación de Filebeat por tamaño ni por `number_of_files`.
- **Estado:** ✅ Adoptada

---

## DEC-010 — Eventos en bruto + normalización propia con expresiones regulares

- **Contexto:** sin Elasticsearch, el evento de Filebeat no trae campos parseados: la hora real, el programa, el usuario y la IP están dentro de `message`. El `@timestamp` de Filebeat es la hora de lectura, con un retraso variable respecto a la línea de log (observado: de 2,6 a 7 s).
- **Decisión:** el backend guarda cada evento recibido en `raw_events` y, si es un evento SSH de interés, también un evento normalizado en `events`, ambos en la misma transacción. La normalización (`backend/normalizer.py`) usa expresiones regulares sobre `message` y toma la hora de la propia línea, convertida a UTC.
    - Se normalizan `Failed password` (`ssh_failed_login`), `Invalid user` (`ssh_invalid_user`) y `Accepted ...` (`ssh_login_success`).
    - Se descartan el resto de líneas (`pam_unix`, `Connection closed`, arranque del servidor): siguen en `raw_events`, pero no pasan a `events`.
    - `raw_events.event_key` (huella del fichero + `offset` de la línea; si falta, hash del JSON con las claves ordenadas) es único, así que `/ingest` es idempotente.
    - Un fallo del normalizador no hace fallar la petición: el evento queda con `processed = 0` y se normaliza al reiniciar el backend. La base de datos de versiones anteriores se migra sola.
- **Alternativas consideradas:** pipelines de Elasticsearch o módulo `system.auth` de Filebeat (necesitan Elasticsearch, descartado por DEC-002); parsear dentro del reenviador (mezcla transporte y lógica de dominio); guardar solo el evento normalizado (se perdería la evidencia original).
- **Justificación:** en las líneas reales de `sshd` cada intento fallido genera varias líneas (`Failed password`, `pam_unix ... authentication failure` y a veces `PAM 1 more authentication failure`). Contarlas todas haría que la regla de fuerza bruta de la Fase 3 saltara antes de tiempo; por eso solo se normaliza `Failed password`. Los patrones se escribieron a partir de 16 líneas reales capturadas en el entorno de pruebas (21/10/2026).
- **Evidencia:** 40 tests pasan dentro del contenedor del backend (`backend/tests/`); `bandit` sin avisos; `pip-audit` sin vulnerabilidades conocidas; `ruff` limpio tras corregir sus avisos.
- **Limitaciones conocidas:** los patrones solo se han validado con autenticación por contraseña; el formato de `Accepted password` se escribió según el formato estándar de OpenSSH y está probado con un caso sintético, no con una línea real; solo se contempla `sshd`; las expresiones regulares dependen del formato de mensajes de OpenSSH.
- **Estado:** ✅ Adoptada

---

## DEC-011 — Fuente inicial de pruebas SSH: `sshd` en WSL (Metasploitable se aplaza a la Fase 7)

- **Contexto:** hacen falta líneas reales de intentos de acceso SSH para escribir y validar el parser.
- **Decisión:** instalar `openssh-server` en el propio WSL, de modo que sus registros van al mismo `/var/log/auth.log` que ya lee Filebeat. Metasploitable (u otro objetivo aislado) queda para la Fase 7, la demostración completa.
- **Alternativas consideradas:** contenedor SSH propio dentro del `docker-compose.yml`; Metasploitable en una máquina virtual.
- **Justificación:** es la opción con menos riesgo y menos tiempo para el plazo de la entrega: no cambia el `docker-compose.yml`, no hay que averiguar dónde escribe sus logs un `sshd` en contenedor y reutiliza la ingesta ya validada.
- **Limitaciones:** el objetivo es la propia máquina de desarrollo, no un entorno aislado y reproducible con un solo `docker compose up`; los ataques con `hydra` y el bloqueo real de IPs (Fase 5) deberán pensarse de nuevo en el entorno final.
- **Estado:** 🟡 Provisional · **Revisar en la Fase 7**

---

## DEC-012 — Primera regla de detección: fuerza bruta SSH (`ssh_brute_force`)

- **Contexto:** la Fase 3 necesita una primera regla que convierta los eventos normalizados en alertas. En las líneas reales de `sshd`, un usuario inexistente genera una línea `Invalid user` y además un `Failed password` por cada contraseña probada (por ejemplo, 2 contraseñas = 3 eventos para 2 intentos).
- **Decisión:** `backend/detector.py` genera una alerta cuando una misma IP acumula **5 eventos `ssh_failed_login` en 60 segundos** (ventana inclusiva en ambos extremos). Los valores se pueden cambiar con `BRUTE_FORCE_THRESHOLD` y `BRUTE_FORCE_WINDOW_SECONDS`.
    - Solo se cuenta `ssh_failed_login`; `ssh_invalid_user` no cuenta, porque duplicaría el primer intento.
    - La ventana se mide con la hora de los eventos (la del log), no con el reloj del servidor.
    - Solo cuentan los eventos ya guardados en `events`, de modo que un reenvío duplicado no suma dos veces.
    - Un ataque sostenido genera **una** alerta (tabla `alerts`, gravedad `high`, estado `new`) que se actualiza mientras la IP siga fallando dentro de la ventana; si para y vuelve después, se crea otra.
    - El detector se ejecuta al guardar cada evento normalizado, también al normalizar pendientes al arrancar. Un fallo del detector no pierde el evento ni hace fallar la petición.
- **Alternativas consideradas:** contar también `ssh_invalid_user` (descartada: cuenta de más); medir la ventana con el reloj del servidor (descartada: el retraso de Filebeat es variable, ver DEC-010); una alerta por cada evento por encima del umbral (descartada: inunda la tabla); reglas declarativas en YAML (aplazado a la Fase 4, de momento la regla está en Python).
- **Justificación:** los valores 5 y 60 son los del ejemplo del roadmap y sirven como punto de partida; no están calibrados. Se decide con las líneas reales capturadas, antes de escribir el código.
- **Evidencia:** 58 tests pasan en el contenedor del backend (18 nuevos en `backend/tests/test_detector.py`). Prueba real del 03/11/2026 contra el `sshd` de WSL: dos conexiones `ssh` con contraseñas incorrectas dieron 6 fallos en 24 s y generaron una única alerta (`event_count = 6`); los 2 `ssh_invalid_user` de esas conexiones no se contaron.
- **Limitaciones conocidas:** todos los eventos de prueba vienen de `127.0.0.1`, así que no se ha probado con varios atacantes reales distintos; el umbral y la ventana no se han calibrado ni se han medido falsos positivos; si el detector falla, esa alerta se pierde (el evento ya figura como procesado y no se reevalúa); los eventos que llegan desordenados pueden no disparar la alerta; solo cubre `sshd`.
- **Estado:** ✅ Adoptada (valores 🟡 a calibrar)

---

## DEC-013 — Motor de orquestación: playbooks YAML con acciones de lista cerrada

- **Contexto:** la Fase 4 debe decidir qué hacer ante cada alerta de forma declarativa, sin tocar el código. El propio diseño de la primera entrega fija que las acciones posibles se limitan a las definidas en los playbooks y que los parámetros se validan antes de ejecutarse.
- **Decisión:** `backend/orchestrator.py` carga los ficheros `playbooks/*.yml`, y cuando el detector crea una alerta ejecuta los playbooks que encajan, registrando cada acción en `action_log`.
    - **Formato:** `name`, `trigger.rule` (la regla que dispara el playbook, o `*` para cualquiera), `conditions` opcionales (`min_severity`, `min_event_count`) y una lista de `actions`.
    - **Acciones permitidas** (lista cerrada): `record_incident` (real, escribe en `incidents`), `block_ip` y `notify_telegram` (**simuladas** en esta fase, con estado `simulated`; **reales desde la Fase 5**, ver DEC-016 y DEC-017). Un playbook con una acción o un parámetro desconocido se rechaza entero al cargarlo; un playbook roto no impide cargar los demás.
    - **Seguridad:** `yaml.safe_load`; tamaño máximo por fichero; las plantillas `{{ alert.campo }}` solo sustituyen campos de la alerta, sin evaluar expresiones; nada de lo que viene de un log se ejecuta. `block_ip` valida la IP y no actúa sobre loopback, dirección sin especificar, multicast ni enlace local, ni sobre las de la variable `NEVER_BLOCK_IPS`, para que el sistema no pueda bloquear a su propio administrador.
    - **Ejecución:** los playbooks se recargan en cada alerta (se pueden editar sin reiniciar); cada playbook se ejecuta una sola vez por alerta; si una acción falla se registra como `failed` y se continúa con las siguientes; un fallo del motor no pierde la alerta ni hace fallar la petición.
    - **Playbooks incluidos:** `block_ssh_bruteforce`, `notify_high_severity` y `record_incident`.
- **Extensibilidad:** una regla o una respuesta nueva se añaden con un fichero YAML y, si hace falta una acción nueva, una función en `ACTIONS` y su entrada en `ACTION_PARAMS`.
- **Alternativas consideradas:** plantillas Jinja2 (descartada: añade una dependencia y permite expresiones); comandos de shell dentro del YAML (descartada: ejecutaría texto configurable); ejecutar las acciones en una cola asíncrona (aplazada, ver limitaciones); un único playbook por alerta (descartada: los tres playbooks incluidos dependen de condiciones distintas).
- **Justificación:** el valor del proyecto está en la orquestación declarativa; una lista cerrada de acciones y la validación al cargar mantienen el comportamiento determinista y auditable, que es lo que exige DEC-008.
- **Evidencia:** 99 tests pasan en el contenedor del backend (41 nuevos en `backend/tests/test_orchestrator.py`). Prueba real del 03/11/2026 con intentos fallidos de SSH desde `127.0.0.1`: una alerta ejecutó los tres playbooks (`block_ip` omitida por IP protegida, `notify_telegram` simulada, `record_incident` hecha) y generó una fila en `incidents`.
- **Limitaciones conocidas:** en el momento de esta decisión `block_ip` y `notify_telegram` no hacían nada real (desde la Fase 5 sí: DEC-016 y DEC-017); las acciones se ejecutan dentro de la petición de `/ingest`, así que una acción lenta (por ejemplo, una llamada a Telegram) bloquearía la ingesta; en la Fase 5 sigue siendo así (con un límite de 3 s en Telegram, DEC-017) y la cola asíncrona queda como mejora; los playbooks se ejecutan al crear la alerta, por lo que su resumen refleja el número de eventos en ese momento (5), aunque la alerta siga creciendo; las condiciones se limitan a la severidad y al número de eventos; los textos que vienen de los logs (por ejemplo, el nombre de usuario) se incluyen tal cual en los mensajes, sin ejecutarse pero sin sanear para su presentación; no hay acción de desbloqueo manual (el desbloqueo automático por caducidad lo hace el agente, DEC-016).
- **Estado:** ✅ Adoptada

---

## DEC-014 — Dashboard en Streamlit de solo lectura sobre la base de datos del backend

- **Contexto:** la Fase 6 debe mostrar el estado del sistema y el histórico de incidentes. El profesor pidió además poder ver el detalle de los ataques en la propia herramienta para comprobar su funcionamiento.
- **Decisión:** `dashboard/app.py` (interfaz) y `dashboard/data.py` (acceso a datos) leen directamente el fichero SQLite del backend, sin pasar por la API.
    - **Solo lectura:** la conexión se abre con `mode=ro`, de modo que SQLite rechaza cualquier escritura; el dashboard no puede alterar eventos, alertas ni acciones. Las consultas son fijas (sin texto construido dinámicamente) y limitadas a las 20 000 filas más recientes de cada tabla.
    - **Vistas:** resumen con cuatro métricas (eventos, alertas, incidentes y acciones), un bloque de tiempo de respuesta y cuatro pestañas: línea temporal (eventos por minuto y tipo, más los últimos eventos), alertas e incidentes, playbooks ejecutados y bloqueos de IP (reales y no aplicados) con el tiempo restante y tres contadores: bloqueadas ahora, retiradas y fallidas.
    - **Periodo y actualización:** selector de periodo (última hora, 24 horas, 7 días o todo); caché de 5 s con `st.cache_data`; botón «Actualizar ahora» y actualización automática opcional cada 10 s (desactivada por defecto).
    - **Honestidad sobre el estado real:** la pestaña de bloqueos une la tabla `blocks` (bloqueos reales de la Fase 5: «Pendiente (esperando al agente)», «Bloqueada», «Caducada (pendiente de retirar)», «Retirada», «Fallido (revisar el agente)») con las acciones `block_ip` que no llegaron a bloquear («Simulado» u «Omitido (IP protegida)»). Las acciones `done` no se listan aparte, porque solo significan «petición registrada» y su estado real está en `blocks`. El aviso de simulación solo aparece si hay bloqueos simulados; no se presenta como bloqueada una IP que no lo está. Si falta la base de datos o una tabla, se muestran tablas vacías y un aviso en lugar de un error.
    - **Red:** el puerto se publica solo en `127.0.0.1:8501`, porque el dashboard no tiene autenticación.
- **Alternativas consideradas:** consultar al backend por una API propia (aplazada: añadiría endpoints sin autenticación y no hace falta para una demo local); Grafana o Kibana (descartadas: más piezas que desplegar y justificar para este alcance); escribir en la base de datos desde el dashboard, por ejemplo para marcar alertas como revisadas (descartada: rompería la garantía de solo lectura).
- **Justificación:** la lectura directa con una conexión que no puede escribir es la forma más simple de que el panel no pueda dañar los datos del sistema, y Streamlit ya estaba elegido (DEC-001). Los tiempos de respuesta se muestran en un bloque con dos medidas: «alerta → acción» (mediana y máximo; mide solo el orquestador) y «fallo → acción» (mediana y media; **incluye** al atacante, el retraso de Filebeat y las averías), más una tabla por alerta. La versión inicial mostraba solo la media de «fallo → acción» y se sustituyó el 16/11/2026: una avería del backend (una alerta procesada 8 minutos tarde) la llevó a 263 s con un orquestador que actúa en unos 70 ms. El gráfico de la línea temporal usa escala UTC; en la versión inicial mostraba la hora local del navegador, en contradicción con el aviso de «Horas en UTC».
- **Evidencia:** tras el cambio del 16/11/2026 hay 24 tests (confirmados en el contenedor de la alumna) y se comprobó a mano que el eje del gráfico marca las horas UTC con el navegador en horario de Madrid. Antes del cambio: 16 tests de la interfaz (simulador `AppTest` de Streamlit) y de la capa de datos pasan en el contenedor del dashboard (confirmado por la alumna el 04/11/2026); incluyen una comprobación de que la conexión rechaza escrituras. La inspección visual de las pestañas con datos reales se hizo en el entorno de la IA; falta la captura en el entorno de la alumna. Con el panel de bloqueos reales (21/11/2026) son 32 tests, que pasan en el entorno de la IA (Python 3.10); la alumna comunicó que su ejecución fue correcta, sin aportar la salida con la cifra. La prueba visual del panel con bloqueos reales está pendiente de captura.
- **Limitaciones conocidas:** sin autenticación (mitigado con `127.0.0.1`); no se ha probado con la base de datos creciendo ni con lecturas simultáneas a muchas escrituras; el límite de 20 000 filas oculta el histórico anterior en bases grandes; las horas se muestran en UTC; el tiempo restante de un bloqueo real se calcula con la caducidad que registra el backend, no consultando `iptables`: si alguien retira la regla a mano, el panel la seguirá mostrando como bloqueada hasta que caduque; no hay desbloqueo manual; no se ha cuidado el diseño visual más allá de lo funcional; los textos que vienen de los logs (por ejemplo, el nombre de usuario) se muestran tal cual en tablas.
- **Estado:** ✅ Adoptada

---

## DEC-015 — Reducción de la latencia de la ingesta

- **Contexto:** entre la línea de log y la alerta pasaban unos 11 s en la primera alerta real. El profesor señaló la rapidez de respuesta como aspecto a evaluar.
- **Decisión:** en el input `filestream` de Filebeat se fijan `backoff.init` y `backoff.max` en 1 s (por defecto 2 s y 10 s en la documentación de la versión 8.7) y `close.on_state_change.inactive` en 1 h; el reenviador consulta cada 0,2 s en lugar de 1 s.
- **Alternativas consideradas:** bajar `prospector.scanner.check_interval` (descartada: la documentación lo desaconseja por debajo de 1 s); bajar el umbral de la regla (descartada: aumenta los falsos positivos).
- **Evidencia:** latencia entre el 5.º fallo y la creación de la alerta: ANTES = **_ s, DESPUÉS = _** s (N repeticiones, ataque manual desde 127.0.0.1).
- **Limitaciones conocidas:** la cola interna de Filebeat no se ha tocado y no se verificó su efecto; las mediciones son manuales y pocas; un atacante lento sigue sin disparar la regla.
- **Estado:** ✅ Adoptada

---

## DEC-016 — Bloqueo real de IP con un agente en el host (no desde el contenedor)

- **Contexto:** la Fase 5 exige un bloqueo que impida de verdad la conexión del atacante. El backend corre en un contenedor de Docker Desktop y el `sshd` objetivo en una distribución Ubuntu de WSL2. Hacía falta saber en qué firewall actuaría un `iptables` ejecutado desde el backend.
- **Prueba previa (21/11/2026):** se creó una cadena vacía `MINISOAR_TEST` en el `iptables` de Ubuntu (v1.8.10, `nf_tables`) y se intentó listarla desde un contenedor `alpine` con `--net=host --cap-add=NET_ADMIN` (iptables v1.8.13, `nf_tables`). Resultado: `iptables: No chain/target/match by that name`. **El contenedor no ve el firewall de la distribución Ubuntu**, de modo que un bloqueo desde el backend habría devuelto «éxito» sin proteger nada.
- **Decisión:** el backend **no ejecuta `iptables`**. Registra la petición en la tabla `blocks` y un agente (`agent/blocker.py`) que corre en el host la aplica.
    - **Flujo:** el playbook `block_ssh_bruteforce` ejecuta `block_ip`; con `BLOCK_MODE=agent` (`backend/blocks.py`) se inserta una fila `pending` (por defecto sigue simulado). El agente consulta `GET /agent/blocks` cada 2 s, aplica la regla y avisa con `POST /agent/blocks/<id>`. Ciclo de vida: `pending → active → expired`, o `→ failed`; las transiciones no válidas se rechazan con 409.
    - **Firewall:** cadena propia `MINISOAR`, enlazada desde el inicio de `INPUT`; el agente solo toca esa cadena (`-A`/`-D` de `-s <ip> -j DROP`) y nunca otras reglas. Se invoca `iptables` con una lista de argumentos, sin shell.
    - **Desbloqueo automático:** el agente retira la regla al caducar, **aunque el backend esté caído**, y reintenta el aviso cuando vuelve. Al arrancar, deja el firewall exactamente como dicen los bloqueos activos (reconstruye los vigentes y descarta reglas huérfanas); si no consigue contactar con el backend, no toca las reglas existentes. `sudo python3 agent/blocker.py --cleanup` elimina la cadena.
    - **Seguridad:** la IP se valida en el backend y se **revalida en el agente** (IPv4; nunca loopback, sin especificar, multicast ni enlace local, ni las de `NEVER_BLOCK_IPS`). Los bloqueos ya en curso para una IP no se duplican. La API del agente exige la cabecera `X-Agent-Token` si `AGENT_TOKEN` está definido (secreto compartido en `.env`, ignorado por Git). El agente necesita root para usar `iptables` y solo usa la librería estándar.
    - **Por qué por HTTP y no leyendo SQLite:** la base de datos vive en un montaje de `C:\` que escribe el contenedor, y el agente correría en otra distribución; la fiabilidad de los bloqueos de SQLite entre ambos lados no está comprobada, así que se evitó un segundo escritor y el backend sigue siendo el único.
- **Alternativas consideradas:** `iptables` desde el backend con `network_mode: host` y `NET_ADMIN` (**descartada por la prueba anterior**); `fail2ban` (no evaluada a fondo: saltaría los playbooks y la trazabilidad en `action_log`); que el agente lea y escriba SQLite directamente (descartada, ver arriba); sustituir el contenedor por un backend nativo en Ubuntu (descartada: cambia el despliegue entero).
- **Justificación:** es la única ubicación donde el bloqueo demostrablemente afecta al tráfico que llega al `sshd`, y mantiene el contenedor sin privilegios. La orquestación sigue siendo declarativa: el playbook decide, el agente solo ejecuta.
- **Evidencia (21/11/2026):** (1) prueba de mecanismo con `203.0.113.50` (IP de documentación) durante 1 min: regla `-A MINISOAR -s 203.0.113.50/32 -j DROP` aplicada a las 13:18:30 (hora local) y retirada a las 13:19:31; la cadena queda vacía. (2) Prueba real con dos direcciones añadidas al interfaz `lo` (`10.99.0.1` y `10.99.0.2`): cinco intentos fallidos a mano desde `10.99.0.2` crearon la alerta, la regla `-A MINISOAR -s 10.99.0.2/32 -j DROP` y, con ella activa, `ssh -b 10.99.0.2 …` terminó en `Connection timed out` (código 255); al caducar la regla (2 min), volvió a pedir contraseña. (3) Tests: 15 del agente (confirmados en el contenedor de la alumna, Python 3.12) y `backend/tests/test_blocks.py` (21 tests: 15 sobre el ciclo de vida, las transiciones inválidas, el token, la IP duplicada y la IP protegida, y 6 sobre los avisos de Telegram, DEC-017); la suite del backend pasó 122 tests en el contenedor de la alumna; con los avisos de bloqueo (DEC-017) son 128 en el entorno de la IA.
- **Limitaciones conocidas:** el agente se lanza **a mano con `sudo`** y no se reinicia solo; solo IPv4; solo actúa sobre el tráfico que **entra** al propio Ubuntu (no sobre el reenviado a contenedores); **no hay desbloqueo manual**; `iptables` debe estar instalado en Ubuntu; la prueba real usó direcciones locales, y **no se ha comprobado qué IP de origen ve `sshd` para un atacante externo en el modo de red de WSL** (por eso las IP de WSL y de su puerta de enlace figuran en `NEVER_BLOCK_IPS`); si se detiene el agente con bloqueos activos, las reglas siguen hasta `--cleanup` o hasta que el agente se reinicie y las reconcilie; tras reiniciar el equipo las reglas se pierden aunque la base de datos las dé por activas hasta que el agente arranque; el playbook `block_ssh_bruteforce` está versionado con `duration_minutes: 2` (valor de demostración; el previsto en uso normal es 60); un fallo de comunicación con el agente deja la petición en `pending` sin límite de tiempo.
- **Estado:** ✅ Adoptada

---

## DEC-017 — Notificaciones reales por Telegram con la API HTTP, en texto plano

- **Contexto:** la Fase 5 pide avisar a un humano. La acción `notify_telegram` se ejecuta dentro de la petición de `/ingest` (DEC-013), así que no puede bloquearla mucho tiempo, y maneja un secreto (el token del bot).
- **Decisión:** `notify_telegram` envía el mensaje a la API HTTP de Telegram con `urllib` de la librería estándar.
    - **Configuración:** `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` en `.env` (en `.gitignore`), que `docker-compose.yml` pasa al backend. Sin ambos, la acción sigue **simulada**.
    - **Texto plano:** no se usa `parse_mode`, para que nada que venga de un log se interprete como formato. El mensaje se limita a 500 caracteres.
    - **Tiempo y errores:** límite de 3 s por envío. Un fallo se registra como `failed` y los demás pasos del playbook continúan. Los mensajes de error se construyen sin la URL, porque esta contiene el token; las excepciones originales se descartan (`from None`).
    - **Mensajes:** (a) la alerta, con la plantilla del playbook `notify_high_severity` (regla, severidad, origen, número de eventos y primer fallo en UTC; no afirma que la IP esté bloqueada, porque el aviso sale antes de saber el resultado); (b) cuando el agente confirma un cambio de estado, el backend avisa del bloqueo aplicado (🔒, con la hora de caducidad), retirado (🔓) o fallido (⚠️). Este segundo aviso se envía **después** de guardar el cambio en la base de datos y nunca hace fallar la petición del agente.
- **Alternativas consideradas:** `python-telegram-bot` (que está en `requirements.txt`; descartada para el envío: es asíncrona y pesada para una llamada HTTP; **queda sin uso** y es candidata a retirarse); `parse_mode=HTML/Markdown` (descartada por el riesgo de inyección de formato desde los logs); cola asíncrona de envíos (aplazada, ver limitaciones).
- **Justificación:** una dependencia menos y un comportamiento fácil de probar sin red (se sustituye `_send_telegram`). El token nunca se escribe en el repositorio ni en los registros.
- **Evidencia (21/11/2026):** mensaje de prueba recibido en el móvil de la alumna; alertas reales con `notify_telegram` en estado `done` (alertas 9 y 10); la prueba con `10.99.0.2` generó los tres mensajes (alerta, 🔒 y 🔓). Tests: 8 en `backend/tests/test_telegram.py` (sin credenciales, envío, fallo sin filtrar el token ante `HTTPError`, `URLError` y `TimeoutError`, texto plano y truncado) y 6 sobre los avisos de bloqueo en `test_blocks.py`; una prueba de mutación (quitar el aviso) hace fallar los tests. Dos incidencias del montaje se registran en `AI_USAGE.md` (errores 15 a 19).
- **Limitaciones conocidas:** el envío es **síncrono**: con Telegram lento, cada alerta puede retrasar la ingesta hasta 3 s; **sin reintentos** ni límite de frecuencia (muchas ráfagas distintas enviarían muchos mensajes); un único destinatario; el token es un secreto de larga duración sin rotación automática; el mensaje no incluye el nombre de usuario atacado, a propósito; los avisos de bloqueo dependen de que el agente informe.
- **Estado:** ✅ Adoptada

---

## DEC-018 — Reglas por evento para `sudo` y `su` fallidos (sin ventana de tiempo)

- **Contexto:** la única regla (DEC-012) cuenta fallos de una IP en una ventana de tiempo. Se quería una segunda fuente de alertas distinta, con otro tipo de lógica, y con más playbooks. La fuente sigue siendo `/var/log/auth.log` (misma ingesta), donde también escriben `sudo` y `su`.
- **Decisión:** dos reglas **por evento**: cada línea reconocida genera una alerta, sin ventana ni contador.
    - `sudo_repeated_failures`: línea de `sudo` del tipo `marta : 3 incorrect password attempts ; TTY=pts/4 ; [PWD=… ;] USER=root ; COMMAND=…`. El propio `sudo` agrupa hasta 3 intentos en una línea; la cifra se guarda como número de eventos de la alerta.
    - `su_failed`: línea `FAILED SU (to root) marta on pts/4`.
    - Severidad de ambas: **medium** (los eventos normalizados se guardan como `low`). Se eligió `medium` para no activar el playbook de severidad alta ni el bloqueo; no está calibrada.
    - **Sin IP:** son eventos locales. En `events` la IP queda vacía y la alerta usa el origen `local`. Los playbooks nuevos (`notify_sudo_failures`, `notify_su_failures`) solo ejecutan `notify_telegram`; **no bloquean nada**, porque no hay IP que bloquear.
    - **Anclaje contra falsificación:** las expresiones regulares se aplican con `match` desde el inicio del mensaje. Un usuario que ejecute un comando con el texto de un fallo dentro de `COMMAND=` no genera un evento falso (hay tests con ese caso).
    - **`PWD=` opcional:** la primera línea real capturada (22/11/2026) lo incluía; una segunda, minutos después, no. La primera versión de la expresión lo exigía y no detectó la segunda (error 22 de `AI_USAGE.md`).
- **Alternativas consideradas:** una ventana de tiempo para `sudo` (descartada: `sudo` ya agrupa los intentos y se quería una lógica distinta de la de SSH); detectar «usuario no está en sudoers» (**no implementada**: no se dispone de una línea real de ese caso y no se escribe una expresión sin muestra); otras fuentes de logs (Nginx, honeypot, cortafuegos): **no verificadas ni implementadas**, quedan como trabajo futuro.
- **Justificación:** demuestra que el motor admite reglas de naturaleza distinta (por evento frente a por umbral) sin tocar el orquestador, y añade dos playbooks reales. Cambios: `backend/normalizer.py`, `backend/detector.py`, `backend/tests/test_privilege_rules.py` y dos YAML en `playbooks/`.
- **Evidencia (22/11/2026):** (1) `su` con contraseña incorrecta en la terminal de la alumna: alerta `su_failed` y aviso de Telegram en estado `done`. (2) `sudo` con tres contraseñas incorrectas (`sudo -k; sudo true`): tras la corrección de `PWD=`, aviso de Telegram recibido. (3) Tests: 20 en `test_privilege_rules.py` (líneas reales de `sudo` con y sin `PWD=`, línea real de `su`, variantes falsificadas, flujo completo por `/ingest` y validez de los playbooks del repositorio); la alumna los ejecutó en su contenedor sin errores (no se anotó la cifra total). Una prueba de mutación (volver a exigir `PWD=`) hace fallar el test de la segunda línea real.
- **Limitaciones conocidas:** una **errata al teclear la contraseña** genera una alerta, así que es ruidosa; no hay umbral ni agrupación (tres fallos separados en el tiempo son tres alertas); las líneas de `sudo` y `su` **se pueden provocar escribiendo en el log** desde cualquier proceso con permiso (`logger`), por lo que no son prueba concluyente; solo se conocen las dos variantes de `sudo` capturadas y una de `su`, y otras versiones o distribuciones pueden escribir otras; el tipo «no está en sudoers» y los inicios de sesión correctos de `sudo` y `su` no se detectan; la alerta no incluye el equipo de destino ni el comando.
- **Estado:** ✅ Adoptada

---

## DEC-019 — Regla de correlación: acceso SSH correcto tras varios fallos (`ssh_login_after_failures`)

- **Contexto:** las reglas anteriores miran un solo tipo de evento (fallos por umbral, DEC-012; sudo y su por evento, DEC-018). Faltaba una regla que **correlacione** eventos de tipos distintos, que es lo que distingue un ataque que ha tenido éxito de uno que no.
- **Decisión:** al guardar un evento `ssh_login_success`, el detector cuenta los `ssh_failed_login` de **la misma IP** en los `LOGIN_AFTER_FAILURES_WINDOW_SECONDS` anteriores (300 por defecto), incluido el límite. Si hay al menos `LOGIN_AFTER_FAILURES_THRESHOLD` (3 por defecto), crea la alerta `ssh_login_after_failures` con severidad **critical**.
    - **Una alerta por IP y ventana:** un segundo login correcto dentro de la ventana de la alerta anterior no genera otra.
    - **Alerta:** `event_count` son los fallos previos, `usernames` la cuenta con la que se entró y `first_event_at` el primer fallo de la ventana.
    - **Umbral 3 y no 5:** `sshd` permite 3 intentos de contraseña por conexión, así que 3 fallos son un caso real sin llegar al umbral de la regla de fuerza bruta (5); eso permite probar la regla sin que el bloqueo de IP impida después el acceso. Es un valor **sin calibrar**.
    - **Respuesta:** playbook `notify_login_after_failures` (solo Telegram) y `record_incident`. **No bloquea**: la sesión ya está abierta y bloquear la IP no la cerraría. Al ser critical también dispara `notify_high_severity` (dos mensajes por alerta); se cambió su última frase para que no hable de un bloqueo que aquí no existe.
- **Alternativas consideradas:** exigir 5 fallos como la regla SSH (descartada: se solapa con el bloqueo y complica la demostración); bloquear la IP tras el acceso (descartada, ver arriba); cerrar la sesión abierta (fuera del alcance: la lista de acciones es cerrada, DEC-013).
- **Justificación:** prueba que el motor permite reglas de correlación sin cambiar el orquestador, y señala el evento más grave del ciclo de un ataque por fuerza bruta.
- **Evidencia (22/11/2026):** con `10.99.0.2` contra el `sshd` de la propia alumna, 3 contraseñas incorrectas y después la correcta: alerta 18, `critical`, 3 fallos previos, usuario `marta`, y aviso de Telegram recibido. La línea real del login es `sshd[1848]: Accepted password for marta from 10.99.0.2 port 34395 ssh2`, que el normalizador ya reconocía (hasta entonces solo se había probado con eventos sintéticos). Tests: 13 en `test_login_after_failures.py` (la alumna los ejecutó en su contenedor: `13 passed`); tres pruebas de mutación (quitar el aviso anti-duplicados, `<` por `<=` en el umbral, quitar el límite de la ventana) hacen fallar al menos un test cada una.
- **Limitaciones conocidas:** cualquier login correcto precedido de 3 fallos alerta, también el de un usuario legítimo que se equivoca tres veces (falsos positivos); cuenta fallos de cualquier método y de cualquier usuario de esa IP; no detecta ataques lentos (fuera de la ventana de 300 s) ni los repartidos entre varias IP; no actúa sobre la sesión abierta; la alerta no dice cuántos usuarios distintos se probaron; las líneas se pueden falsificar escribiendo en el log; el orden de las líneas depende de la hora del log, no de la de llegada.
- **Estado:** ✅ Adoptada

---

## Plantilla para nuevas entradas

```markdown
## DEC-0XX — Título breve de la decisión

- **Contexto:**
- **Decisión:**
- **Alternativas consideradas:**
- **Justificación:**
- **Estado:** ✅ Adoptada / 🟡 En evaluación / ⏸️ Aparcada / ❌ Descartada
```
