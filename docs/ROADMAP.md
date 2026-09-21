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
| Fase 0 — Preparación                                                  | 🟡 En curso    | —            |
| Fase 1 — Ingesta (Filebeat)                                           | ⬜ No iniciada | 0%           |
| Fase 2 — Normalización                                                | ⬜ No iniciada | 0%           |
| Fase 3 — Motor de detección                                           | ⬜ No iniciada | 0%           |
| Fase 4 — Motor de orquestación (playbooks)                            | ⬜ No iniciada | 0%           |
| Fase 5 — Capa de respuesta                                            | ⬜ No iniciada | 0%           |
| Fase 6 — Dashboard                                                    | ⬜ No iniciada | 0%           |
| Fase 7 — Entorno de pruebas y demo                                    | ⬜ No iniciada | 0%           |
| Fase 8 — Documentación y memoria                                      | ⬜ No iniciada | 0%           |
| Fase 9 — Extensiones para TFG (línea futura, fuera de alcance actual) | ⏸️ Aparcada    | —            |

_(Actualiza manualmente el estado: ⬜ No iniciada / 🟡 En curso / ✅ Completada, y el % aproximado)_

---

## Fase 0 — Preparación del entorno

**Objetivo:** tener todo listo para empezar a programar sin bloqueos técnicos.

- [x] Instalar Docker y Docker Compose _(20/09/2026 aprox.)_
- [ ] Crear el repositorio del proyecto (Git) con estructura de carpetas inicial
- [x] Definir estructura de carpetas
- [ ] Levantar una VM o contenedor vulnerable para pruebas (ej. Metasploitable)
- [ ] Instalar herramientas de ataque para pruebas (ej. `hydra`, `nmap`)
- [x] Crear un README inicial con la descripción del proyecto
- [ ] Configurar entorno virtual de Python y `requirements.txt`

    **Notas de esta fase:**

---

## Fase 1 — Ingesta con Filebeat

**Objetivo:** capturar eventos de al menos una fuente de logs en tiempo real.

- [ ] Instalar Filebeat (local o en contenedor Docker)
- [ ] Configurar el módulo `system.auth` para capturar logs SSH
- [ ] Probar que Filebeat detecta líneas nuevas en `/var/log/auth.log`
- [ ] Decidir el output: directo a tu API (Opción A) o vía Elasticsearch (Opción B)
- [ ] Configurar el output elegido en `filebeat.yml`
- [ ] Crear el endpoint `/ingest` en tu backend para recibir eventos
- [ ] Verificar que un evento real (ej. login SSH fallido) llega correctamente al backend
- [ ] (Opcional) Añadir el módulo `nginx` para capturar tráfico HTTP
- [ ] Documentar la configuración final de Filebeat usada

    **Notas de esta fase:**

---

## Fase 2 — Normalización de eventos

**Objetivo:** convertir los eventos de distintas fuentes a un esquema común.

- [ ] Diseñar el esquema interno de eventos (campos: `timestamp`, `source_ip`, `event_type`, `severity`, `raw_data`, etc.)
- [ ] Escribir el adaptador que traduce de ECS (formato de Filebeat) a tu esquema interno
- [ ] Probar la normalización con eventos SSH reales
- [ ] (Si se añadió Nginx) Probar la normalización con eventos HTTP reales
- [ ] Guardar los eventos normalizados en base de datos (SQLite para empezar)
- [ ] Documentar el esquema de eventos elegido y su justificación (CEF / OCSF como referencia)

    **Notas de esta fase:**

---

## Fase 3 — Motor de detección

**Objetivo:** analizar eventos normalizados y generar alertas cuando corresponda.

- [ ] Definir la primera regla de detección: fuerza bruta SSH (ej. >5 intentos fallidos en 60s desde la misma IP)
- [ ] Implementar el motor de reglas (evaluación de condiciones sobre eventos)
- [ ] Probar la regla generando un ataque real con `hydra` contra la VM vulnerable
- [ ] Definir una segunda regla (ej. escaneo de puertos, o patrón sospechoso en logs Nginx)
- [ ] Guardar las alertas generadas en base de datos
- [ ] (Opcional) Investigar el formato Sigma y adaptar 1-2 reglas Sigma existentes a tu motor
- [ ] Documentar cada regla implementada y su lógica

    **Notas de esta fase:**

---

## Fase 4 — Motor de orquestación (playbooks)

**Objetivo:** decidir automáticamente qué acción tomar ante cada alerta.

- [ ] Diseñar el esquema YAML de un playbook (trigger, conditions, actions)
- [ ] Implementar el parser que lee los playbooks desde ficheros YAML
- [ ] Implementar el motor que, al recibir una alerta, busca el playbook correspondiente y lo ejecuta
- [ ] Crear el playbook 1: bloqueo de IP ante fuerza bruta SSH
- [ ] Crear el playbook 2: notificación ante cualquier alerta de severidad alta
- [ ] Crear el playbook 3: registro del incidente en base de datos
- [ ] (Opcional) Crear un 4º playbook para la segunda regla de detección
- [ ] Probar el flujo completo: alerta → playbook → acción ejecutada
- [ ] Documentar el diseño del motor de playbooks (justificar por qué es extensible)

    **Notas de esta fase:**

---

## Fase 5 — Capa de respuesta

**Objetivo:** ejecutar acciones reales sobre el sistema o notificar a un humano.

- [ ] Implementar el bloqueo de IP vía `iptables` (o `fail2ban`)
- [ ] Probar que el bloqueo funciona realmente (la IP atacante deja de poder conectar)
- [ ] Implementar el desbloqueo automático tras el tiempo definido (ej. 1 hora)
- [ ] Crear un bot de Telegram para las notificaciones
- [ ] Probar que la notificación llega correctamente al canal elegido
- [ ] Implementar el registro de incidentes en base de datos (histórico completo)
- [ ] Documentar cada acción de respuesta implementada

    **Notas de esta fase:**

---

## Fase 6 — Dashboard

**Objetivo:** visualizar el estado del sistema y el histórico de incidentes.

- [ ] Montar el esqueleto de la app en Streamlit
- [ ] Vista 1: línea temporal de incidentes detectados
- [ ] Vista 2: listado de IPs bloqueadas actualmente (con tiempo restante)
- [ ] Vista 3: histórico de playbooks ejecutados
- [ ] Vista 4: métricas básicas (nº de incidentes, tiempo medio de respuesta)
- [ ] Conectar el dashboard a la base de datos real del sistema
- [ ] Añadir caché (`@st.cache_data`) a las consultas pesadas
- [ ] Revisar que el dashboard se actualiza correctamente (refresco manual o `streamlit-autorefresh`)
- [ ] Cuidar el diseño visual mínimo (colores, orden, legibilidad)

    **Notas de esta fase:**

---

## Fase 7 — Entorno de pruebas y demo

**Objetivo:** tener un entorno reproducible para demostrar el sistema funcionando de principio a fin.

- [ ] Escribir el `docker-compose.yml` que levanta todo el sistema (Filebeat + backend + dashboard + BD)
- [ ] Probar que `docker compose up` levanta el sistema completo sin errores manuales
- [ ] Preparar el escenario de ataque (VM vulnerable + `hydra` u otra herramienta)
- [ ] Ensayar la demo completa: ataque → detección → playbook → bloqueo → notificación → dashboard actualizado
- [ ] Grabar un vídeo de la demo como respaldo (por si algo falla en directo)
- [ ] Preparar un guion breve de la demo para la presentación

    **Notas de esta fase:**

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

    **Notas de esta fase:**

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

    **Notas de esta fase:**

---

## Histórico de avance

> Cada vez que cierres una fase, resume aquí en una línea qué se hizo y cuándo.

| Fecha        | Fase     | Resumen de lo realizado |
| ------------ | -------- | ----------------------- |
| _dd/mm/aaaa_ | _Fase X_ | _Resumen breve_         |
|              |          |                         |

---

## Bloqueos y decisiones pendientes

> Anota aquí cualquier duda, bloqueo técnico o decisión que necesites consultar (con tu tutor, con compañeros, o en tus sesiones de trabajo).

- [ ]
- [ ]
