#!/usr/bin/env bash
# Arranque del stack tras reboot (Docker debe estar arriba).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "[ztrack-stack] waiting for docker…"
for i in $(seq 1 60); do
  if docker info >/dev/null 2>&1; then
    break
  fi
  sleep 2
done

if ! docker info >/dev/null 2>&1; then
  echo "[ztrack-stack] docker no disponible" >&2
  exit 1
fi

echo "[ztrack-stack] docker compose up -d"
docker compose up -d
docker compose ps
echo "[ztrack-stack] OK"
