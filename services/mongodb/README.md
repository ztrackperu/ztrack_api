# ZTrack MongoDB

API FastAPI de telemetría (maduradores, túnel, StarCool, etc.).  
**Puerto: 9020.** MongoDB y MySQL son del **sistema host**, no del contenedor.

## Docker (recomendado)

```bash
cp .env.example .env
# Ajustar usuario/password MySQL y URI Mongo del host

docker compose up -d --build
```

| Recurso | URL |
|---------|-----|
| API | http://localhost:9020 |
| Serial (procesos/rutas) | http://localhost:9020/serial |
| Health | http://localhost:9020/health |
| Docs | http://localhost:9020/docs |

- Log de procesos: SQLite en volumen Docker `/data/serial_log.db`
- Últimas 100 tramas + filtro por fecha/hora en la UI serial
- `extra_hosts: host.docker.internal` → MySQL/Mongo del host

## Serial

La interfaz muestra en vivo cada hit a rutas (`/maduradores/...`, `/starcool/...`, crons, etc.) y guarda el historial para validar ejecuciones.  
API: `GET /serial/api/logs?limit=100&date_from=...&date_to=...`

## Local (sin Docker)

```bash
cp .env.example .env
# HOST → 127.0.0.1 en MONGO_DETAILS / MYSQL_HOST / DB_URL
pip install -r requirements.txt
cd app && PYTHONPATH=. uvicorn server.app:app --host 0.0.0.0 --port 9020
```

Ver también `mongo_ok.md` (análisis funcional).
