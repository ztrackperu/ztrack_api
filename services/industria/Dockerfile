FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/ztrack_industria/app \
    SERIAL_DATA_DIR=/data

WORKDIR /ztrack_industria

RUN apt-get -o Acquire::Check-Valid-Until=false -o Acquire::Retries=5 update \
    && apt-get -o Acquire::Check-Valid-Until=false install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY app ./app

RUN mkdir -p /data

# MongoDB vive en el HOST del sistema. Serial SQLite: volumen /data
EXPOSE 9040

HEALTHCHECK --interval=20s --timeout=5s --start-period=30s --retries=3 \
  CMD curl -fsS http://127.0.0.1:9040/health || exit 1

CMD ["uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "9040", "--workers", "1"]
