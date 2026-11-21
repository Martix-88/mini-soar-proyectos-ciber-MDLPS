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
    - **Acciones permitidas** (lista cerrada): `record_incident` (real, escribe en `incidents`), `block_ip` y `notify_telegram` (**simuladas** hasta la Fase 5; se registran con estado `simulated`). Un playbook con una acción o un parámetro desconocido se rechaza entero al cargarlo; un playbook roto no impide cargar los demás.
    - **Seguridad:** `yaml.safe_load`; tamaño máximo por fichero; las plantillas `{{ alert.campo }}` solo sustituyen campos de la alerta, sin evaluar expresiones; nada de lo que viene de un log se ejecuta. `block_ip` valida la IP y no actúa sobre loopback, dirección sin especificar, multicast ni enlace local, ni sobre las de la variable `NEVER_BLOCK_IPS`, para que el sistema no pueda bloquear a su propio administrador.
    - **Ejecución:** los playbooks se recargan en cada alerta (se pueden editar sin reiniciar); cada playbook se ejecuta una sola vez por alerta; si una acción falla se registra como `failed` y se continúa con las siguientes; un fallo del motor no pierde la alerta ni hace fallar la petición.
    - **Playbooks incluidos:** `block_ssh_bruteforce`, `notify_high_severity` y `record_incident`.
- **Extensibilidad:** una regla o una respuesta nueva se añaden con un fichero YAML y, si hace falta una acción nueva, una función en `ACTIONS` y su entrada en `ACTION_PARAMS`.
- **Alternativas consideradas:** plantillas Jinja2 (descartada: añade una dependencia y permite expresiones); comandos de shell dentro del YAML (descartada: ejecutaría texto configurable); ejecutar las acciones en una cola asíncrona (aplazada, ver limitaciones); un único playbook por alerta (descartada: los tres playbooks incluidos dependen de condiciones distintas).
- **Justificación:** el valor del proyecto está en la orquestación declarativa; una lista cerrada de acciones y la validación al cargar mantienen el comportamiento determinista y auditable, que es lo que exige DEC-008.
- **Evidencia:** 99 tests pasan en el contenedor del backend (41 nuevos en `backend/tests/test_orchestrator.py`). Prueba real del 03/11/2026 con intentos fallidos de SSH desde `127.0.0.1`: una alerta ejecutó los tres playbooks (`block_ip` omitida por IP protegida, `notify_telegram` simulada, `record_incident` hecha) y generó una fila en `incidents`.
- **Limitaciones conocidas:** `block_ip` y `notify_telegram` no hacen nada real todavía; las acciones se ejecutan dentro de la petición de `/ingest`, así que una acción lenta (por ejemplo, una llamada a Telegram) bloquearía la ingesta y habrá que sacarla a una cola en la Fase 5; los playbooks se ejecutan al crear la alerta, por lo que su resumen refleja el número de eventos en ese momento (5), aunque la alerta siga creciendo; las condiciones se limitan a la severidad y al número de eventos; los textos que vienen de los logs (por ejemplo, el nombre de usuario) se incluyen tal cual en los mensajes, sin ejecutarse pero sin sanear para su presentación; no hay acción de desbloqueo.
- **Estado:** ✅ Adoptada

---

## DEC-014 — Dashboard en Streamlit de solo lectura sobre la base de datos del backend

- **Contexto:** la Fase 6 debe mostrar el estado del sistema y el histórico de incidentes. El profesor pidió además poder ver el detalle de los ataques en la propia herramienta para comprobar su funcionamiento.
- **Decisión:** `dashboard/app.py` (interfaz) y `dashboard/data.py` (acceso a datos) leen directamente el fichero SQLite del backend, sin pasar por la API.
    - **Solo lectura:** la conexión se abre con `mode=ro`, de modo que SQLite rechaza cualquier escritura; el dashboard no puede alterar eventos, alertas ni acciones. Las consultas son fijas (sin texto construido dinámicamente) y limitadas a las 20 000 filas más recientes de cada tabla.
    - **Vistas:** resumen con cinco métricas (eventos, alertas, incidentes, acciones y respuesta media) y cuatro pestañas: línea temporal (eventos por minuto y tipo, más los últimos eventos), alertas e incidentes, playbooks ejecutados y bloqueos de IP con el tiempo restante.
    - **Periodo y actualización:** selector de periodo (última hora, 24 horas, 7 días o todo); caché de 5 s con `st.cache_data`; botón «Actualizar ahora» y actualización automática opcional cada 10 s (desactivada por defecto).
    - **Honestidad sobre el estado real:** mientras `block_ip` y `notify_telegram` sean simuladas (Fase 5), la pestaña de bloqueos lo avisa y los estados se muestran como «Simulado» u «Omitido (IP protegida)»; no se presenta como bloqueada una IP que no lo está. Si falta la base de datos o una tabla, se muestran tablas vacías y un aviso en lugar de un error.
    - **Red:** el puerto se publica solo en `127.0.0.1:8501`, porque el dashboard no tiene autenticación.
- **Alternativas consideradas:** consultar al backend por una API propia (aplazada: añadiría endpoints sin autenticación y no hace falta para una demo local); Grafana o Kibana (descartadas: más piezas que desplegar y justificar para este alcance); escribir en la base de datos desde el dashboard, por ejemplo para marcar alertas como revisadas (descartada: rompería la garantía de solo lectura).
- **Justificación:** la lectura directa con una conexión que no puede escribir es la forma más simple de que el panel no pueda dañar los datos del sistema, y Streamlit ya estaba elegido (DEC-001). Los tiempos de respuesta se muestran en un bloque con dos medidas: «alerta → acción» (mediana y máximo; mide solo el orquestador) y «fallo → acción» (mediana y media; **incluye** al atacante, el retraso de Filebeat y las averías), más una tabla por alerta. La versión inicial mostraba solo la media de «fallo → acción» y se sustituyó el 16/11/2026: una avería del backend (una alerta procesada 8 minutos tarde) la llevó a 263 s con un orquestador que actúa en unos 70 ms. El gráfico de la línea temporal usa escala UTC; en la versión inicial mostraba la hora local del navegador, en contradicción con el aviso de «Horas en UTC».
- **Evidencia:** tras el cambio del 16/11/2026 hay 24 tests (pasan en el entorno de la IA; pendiente de confirmar en el contenedor de la alumna) y se comprobó a mano que el eje del gráfico marca las horas UTC con el navegador en horario de Madrid. Antes del cambio: 16 tests de la interfaz (simulador `AppTest` de Streamlit) y de la capa de datos pasan en el contenedor del dashboard (confirmado por la alumna el 04/11/2026); incluyen una comprobación de que la conexión rechaza escrituras. La inspección visual de las pestañas con datos reales se hizo en el entorno de la IA; falta la captura en el entorno de la alumna.
- **Limitaciones conocidas:** sin autenticación (mitigado con `127.0.0.1`); no se ha probado con la base de datos creciendo ni con lecturas simultáneas a muchas escrituras; el límite de 20 000 filas oculta el histórico anterior en bases grandes; las horas se muestran en UTC; el tiempo restante de un bloqueo se calcula a partir de la hora de la acción y su duración, no de un bloqueo real, y no hay acción de desbloqueo; no se ha cuidado el diseño visual más allá de lo funcional; los textos que vienen de los logs (por ejemplo, el nombre de usuario) se muestran tal cual en tablas.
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

## Plantilla para nuevas entradas

```markdown
## DEC-0XX — Título breve de la decisión

- **Contexto:**
- **Decisión:**
- **Alternativas consideradas:**
- **Justificación:**
- **Estado:** ✅ Adoptada / 🟡 En evaluación / ⏸️ Aparcada / ❌ Descartada
```
