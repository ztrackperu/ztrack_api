FROM python:3.11-slim-bookworm

# Sin mysqlclient/apt build: PyMySQL puro. Solo curl para HEALTHCHECK.
# Check-Valid-Until=false: mitiga desfase de reloj WSL vs mirrors Debian.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/app \
    SERIAL_DATA_DIR=/data

WORKDIR /app

RUN apt-get -o Acquire::Check-Valid-Until=false -o Acquire::Retries=5 update \
    && apt-get -o Acquire::Check-Valid-Until=false install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

COPY app ./app

RUN mkdir -p /data

# MySQL vive en el HOST del sistema, no en este contenedor
EXPOSE 9010

HEALTHCHECK --interval=20s --timeout=5s --start-period=30s --retries=3 \
  CMD curl -fsS http://127.0.0.1:9010/health || exit 1

CMD ["uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "9010", "--workers", "1"]
