# Logs que utiliza Mini-SOAR

## Fuente

Mini-SOAR trabaja hoy con **una sola fuente de logs: `/var/log/auth.log` del Ubuntu de WSL**, donde el sistema registra la autenticación del servidor SSH (`sshd`) y, desde el 22/11/2026, los fallos de `sudo` y `su`. Filebeat lo lee desde su contenedor, un reenviador propio envía cada línea a `POST /ingest` y el backend la guarda sin modificar en `raw_events` y, si la reconoce, la normaliza en `events`.

Cada línea llega dentro de un evento de Filebeat; el contenido útil está en el campo `message`, con este formato:

```
<hora ISO 8601 con zona> <equipo> <proceso>[<pid>]: <mensaje>
```

Filebeat no extrae hora, IP ni usuario (esa función depende de Elasticsearch, que el proyecto no usa), por lo que el normalizador propio los obtiene del texto de `message` con expresiones regulares.

## Líneas reales y qué hace el normalizador con ellas

Las líneas siguientes son reales: se capturaron en la prueba del 21/10/2026 y se leyeron de `raw_events`. Las horas del log van en hora local (+02:00); en `events` se guardan en UTC.

| Línea (campo `message`, abreviada)                                                          | Resultado en `events`                                                                           |
| ------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------- |
| `sshd[1213]: Invalid user usuario_falso from 127.0.0.1 port 53728`                          | `ssh_invalid_user`, severidad low, IP 127.0.0.1, usuario `usuario_falso`, puerto 53728          |
| `sshd[1213]: Failed password for invalid user usuario_falso from 127.0.0.1 port 53728 ssh2` | `ssh_failed_login`, severidad low, mismos campos                                                |
| `sshd[1216]: Failed password for marta from 127.0.0.1 port 53706 ssh2`                      | `ssh_failed_login`, severidad low, usuario `marta`, puerto 53706                                |
| `sshd[1848]: Accepted password for marta from 10.99.0.2 port 34395 ssh2` (22/11/2026)       | `ssh_login_success`, severidad info, usuario `marta`, puerto 34395; alimenta la regla de DEC-019 |

En esa prueba se generaron 5 eventos normalizados: 1 `ssh_invalid_user` y 4 `ssh_failed_login`.

## Líneas de `sudo` y `su` (capturadas el 22/11/2026)

Son eventos **locales**: no llevan IP. Cada línea reconocida genera un evento y una alerta (DEC-018).

| Línea (campo `message`, abreviada) | Resultado |
| --- | --- |
| `sudo:    marta : 3 incorrect password attempts ; TTY=pts/4 ; USER=root ; COMMAND=- -c true` | `sudo_failed_attempts`, usuario `marta`, 3 intentos, destino `root` |
| `sudo:    marta : 3 incorrect password attempts ; TTY=… ; PWD=<ruta> ; USER=root ; COMMAND=…` | Igual; esta variante **sí** lleva `PWD=` (primera captura) |
| `su: FAILED SU (to root) marta on pts/4` | `su_failed`, usuario `marta`, destino `root` |

Solo se conocen estas variantes. Las expresiones se anclan al inicio del mensaje para que un texto dentro de `COMMAND=` no se tome por un fallo. No se detectan los casos «no está en sudoers» ni los inicios correctos de `sudo` y `su`, por no disponer de una línea real.

## Líneas que se descartan a propósito

Un mismo intento fallido deja varias líneas en el log. Para no contarlo varias veces, el normalizador solo guarda las que identifican el intento y descarta el resto, que sí se conserva en `raw_events` como evidencia:

| Tipo de línea                            | Ejemplo                                                                          | Motivo                                                      |
| ---------------------------------------- | -------------------------------------------------------------------------------- | ----------------------------------------------------------- |
| `pam_unix(sshd:auth)`                    | `check pass; user unknown`, `authentication failure; ... rhost=127.0.0.1`        | Repite el mismo intento ya registrado por `Failed password` |
| `PAM n more authentication failure`      | `PAM 1 more authentication failure; ...`                                         | Resumen del mismo intento                                   |
| `Connection closed by ... [preauth]`     | `Connection closed by invalid user usuario_falso 127.0.0.1 port 53728 [preauth]` | Cierre de la conexión, no un intento nuevo                  |
| `Server listening on ...`                | `Server listening on 0.0.0.0 port 22.`                                           | Arranque del servicio                                       |
| `useradd`, `polkitd`, marcas de `logger` | `useradd[...]: new user: name=sshd ...`                                          | No son eventos de autenticación de SSH                      |

## Límites conocidos

- Solo se conoce el formato real de sshd en Ubuntu sobre WSL; otros sistemas pueden escribir variantes.
- El inicio de sesión correcto (`Accepted`) solo se ha visto con contraseña (una línea real, 22/11/2026); no se ha visto con clave pública.
- Una IP en IPv6 o un usuario con caracteres poco habituales no se han probado con datos reales.
- Si la línea no coincide con ningún patrón, se guarda en `raw_events` y no genera fila en `events`.
