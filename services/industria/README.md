# ZTrack Industria

API FastAPI de sensores de suelo (humedad, temp, EC, pH, NPK).  
**Puerto: 9040.** MongoDB es del **host**, no del contenedor.

## Docker

```bash
cp .env.example .env
docker compose up -d --build
```

| Recurso | URL |
|---------|-----|
| API | http://localhost:9040 |
| Serial | http://localhost:9040/serial |
| Health | http://localhost:9040/health |

Reinicio manual:

```bash
curl -X POST http://localhost:9040/admin/restart \
  -H "X-Restart-Token: Proyecto2026!"
```

Detalle: [`DOCKER.md`](DOCKER.md) · Análisis: [`industria_ok.md`](industria_ok.md) · Contrato: [`api_inductria.md`](api_inductria.md)

## Local

```bash
cp .env.example .env
# MONGO_DETAILS=mongodb://127.0.0.1:27017
pip install -r requirements.txt
cd app && PYTHONPATH=. uvicorn server.app:app --host 0.0.0.0 --port 9040
```
