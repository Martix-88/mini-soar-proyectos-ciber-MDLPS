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
- **Justificación:** la opción con Elasticsearch añade una capa de infraestructura (instalación, indexado, consultas) que no aporta valor al alcance del MVP de la asignatura. La opción directa es más simple de desplegar y mantener, y sigue apoyándose en la normalización ECS que ya hace Filebeat.
- **Estado:** ✅ Adoptada · **Revisar en TFG:** sí, como ampliación natural si se quiere mostrar el stack Elastic completo.

### Revisión 19/10/2026 — mecanismo de envío

- **Hallazgo:** Filebeat no admite salida HTTP (outputs soportados: Elasticsearch, Logstash, Kafka, Redis, File, Console). Además, el parseo de los módulos (`system.auth`) depende de pipelines de Elasticsearch, por lo que sin él Filebeat solo aporta metadatos.
- **Decisión:** se mantiene la decisión de no usar Elasticsearch. Filebeat (input `filestream` sobre `/var/log/auth.log`) escribe NDJSON con `output.file`, y un reenviador propio en Python lo envía a `/ingest`. La extracción de campos pasa al adaptador propio, con expresiones regulares sobre `message`.
- **Evidencia:** evento real capturado con Filebeat 9.5.4 y ficheros `events-AAAAMMDD[-N].ndjson` generados por `output.file` (permisos 0600; un reinicio abre fichero nuevo).
- **Limitación:** Elastic describe `output.file` como salida pensada para pruebas, así que es una solución de compromiso.
- **Estado:** reenviador pendiente de implementar y validar (DEC-009).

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

## Plantilla para nuevas entradas

```markdown
## DEC-0XX — Título breve de la decisión

- **Contexto:**
- **Decisión:**
- **Alternativas consideradas:**
- **Justificación:**
- **Estado:** ✅ Adoptada / 🟡 En evaluación / ⏸️ Aparcada / ❌ Descartada
```
