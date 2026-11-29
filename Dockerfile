FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/ztrack_api/app \
    SERIAL_DATA_DIR=/data

WORKDIR /ztrack_api

RUN apt-get -o Acquire::Check-Valid-Until=false -o Acquire::Retries=5 update \
    && apt-get -o Acquire::Check-Valid-Until=false install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY scripts ./scripts

RUN mkdir -p /data

# MongoDB y MySQL viven en el HOST. Serial SQLite: volumen /data
EXPOSE 9112

HEALTHCHECK --interval=20s --timeout=5s --start-period=40s --retries=3 \
  CMD curl -fsS http://127.0.0.1:9112/health || exit 1

CMD ["uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "9112", "--workers", "1"]
