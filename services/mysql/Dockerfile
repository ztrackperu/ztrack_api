FROM python:3.11-slim-bookworm

# mysqlclient necesita headers de MariaDB/MySQL + curl para HEALTHCHECK
RUN apt-get update && apt-get install -y --no-install-recommends \
    default-libmysqlclient-dev \
    build-essential \
    pkg-config \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

ENV PYTHONPATH=/app/app \
    PYTHONUNBUFFERED=1 \
    SERIAL_DATA_DIR=/data

RUN mkdir -p /data

# MySQL vive en el HOST del sistema, no en este contenedor
# SQLite serial: volumen /data
EXPOSE 9010

HEALTHCHECK --interval=20s --timeout=5s --start-period=30s --retries=3 \
  CMD curl -fsS http://127.0.0.1:9010/health || exit 1

# 1 worker: el watchdog puede reiniciar el proceso completo (Docker lo relanza)
CMD ["uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "9010", "--workers", "1"]
