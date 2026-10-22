FROM python:3.12-slim

WORKDIR /app

# Solo usa la libreria estandar de Python: no hay requirements.txt que instalar.
COPY forwarder.py .

# Logs sin buffer, para verlos al momento con "docker compose logs".
ENV PYTHONUNBUFFERED=1

# Corre como root a proposito: Filebeat escribe los ficheros de salida con permisos 0600
# y como root, asi que otro usuario no podria leerlos.
CMD ["python", "forwarder.py"]