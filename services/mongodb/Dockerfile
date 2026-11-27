FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/ztrack_mongodb/app \
    SERIAL_DATA_DIR=/data

WORKDIR /ztrack_mongodb

RUN apt-get -o Acquire::Check-Valid-Until=false -o Acquire::Retries=5 update \
    && apt-get -o Acquire::Check-Valid-Until=false install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY .env.example ./.env.example

RUN mkdir -p /data

EXPOSE 9020

# MongoDB y MySQL viven en el HOST del sistema (host.docker.internal), no en este contenedor.
# SQLite de serial/logs: volumen /data
HEALTHCHECK --interval=25s --timeout=5s --start-period=40s --retries=3 \
  CMD curl -fsS http://127.0.0.1:9020/health || exit 1

CMD ["uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "9020", "--workers", "1"]
