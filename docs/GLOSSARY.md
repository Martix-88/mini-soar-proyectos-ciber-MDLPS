# Glosario

> Términos técnicos usados a lo largo del proyecto, explicados en lenguaje sencillo. Pensado como referencia rápida propia y como material reutilizable para la sección de definiciones de la memoria.

**CEF (Common Event Format)**
Formato estándar para representar eventos de seguridad de forma uniforme, independientemente de la herramienta que los genere. Referencia de diseño para el esquema interno de eventos del proyecto.

**CVE (Common Vulnerabilities and Exposures)**
Identificador único público para una vulnerabilidad de seguridad conocida (ej. `CVE-2024-12345`).

**CVSS (Common Vulnerability Scoring System)**
Sistema de puntuación (0-10) que mide la gravedad de una vulnerabilidad.

**ECS (Elastic Common Schema)**
Esquema de campos común que usa Filebeat (y el resto del stack Elastic) para normalizar eventos de distintas fuentes a una estructura homogénea.

**Falso positivo**
Alerta generada por el sistema que en realidad no corresponde a una amenaza real.

**Fuerza bruta (brute force)**
Ataque que consiste en probar muchas combinaciones (usuario/contraseña, por ejemplo) hasta acertar.

**Hardening**
Conjunto de prácticas para reducir la superficie de ataque de un sistema (cerrar puertos innecesarios, desactivar servicios no usados, aplicar permisos mínimos, etc.).

**IDS (Intrusion Detection System)**
Sistema que detecta actividad sospechosa o maliciosa, pero no actúa por sí solo (a diferencia de un SOAR).

**MITRE ATT&CK**
Marco de referencia público que cataloga técnicas y tácticas usadas por atacantes reales, organizadas por fase del ataque. Se usa para mapear detecciones a comportamientos conocidos.

**OCSF (Open Cybersecurity Schema Framework)**
Estándar abierto más moderno que CEF para normalizar eventos de seguridad entre distintos proveedores y herramientas.

**Playbook**
Definición declarativa (en este proyecto, en YAML) que especifica qué acción tomar automáticamente ante un tipo de alerta concreto.

**SIEM (Security Information and Event Management)**
Sistema que centraliza y correlaciona eventos de seguridad de múltiples fuentes. Un SOAR suele trabajar junto a (o sobre) los datos de un SIEM.

**Sigma**
Formato abierto y estándar de la industria para escribir reglas de detección de forma genérica, independiente de la herramienta que las ejecute. Existen grandes repositorios de reglas Sigma ya escritas por la comunidad.

**SOAR (Security Orchestration, Automation and Response)**
Sistema que recoge eventos de seguridad, los analiza, y ejecuta automáticamente acciones de respuesta, orquestando todo el proceso de principio a fin. Es el concepto central de este proyecto.

**SOC (Security Operations Center)**
Equipo (y/o conjunto de herramientas) dedicado a monitorizar y responder ante incidentes de seguridad de una organización.

**UEBA (User and Entity Behavior Analytics)**
Enfoque de detección basado en modelar el comportamiento "normal" de usuarios/sistemas y señalar desviaciones, típicamente usando ML. Relacionado con la Fase 9 (aparcada) del proyecto.
