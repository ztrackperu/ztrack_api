FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UDP_DATA_DIR=/data \
    UDP_WEB_HOST=0.0.0.0 \
    UDP_WEB_PORT=7111

WORKDIR /udp

RUN apt-get -o Acquire::Check-Valid-Until=false -o Acquire::Retries=5 update \
    && apt-get -o Acquire::Check-Valid-Until=false install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY run.py .
COPY gateway ./gateway
COPY templates ./templates
COPY static ./static

RUN mkdir -p /data /udp/data

EXPOSE 7111 5050/udp

HEALTHCHECK --interval=20s --timeout=5s --start-period=25s --retries=3 \
  CMD curl -fsS http://127.0.0.1:7111/health || exit 1

CMD ["python", "run.py"]
