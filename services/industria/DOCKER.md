# Docker — ztrack_industria (puerto 9040)

La API corre en Docker; **MongoDB es del host del sistema** (no hay servicio Mongo en Compose).

## Arranque

```bash
cp .env.example .env
# Ajustar MONGO_DETAILS / BD_DETAILS si hace falta
docker compose up -d --build
```

| Recurso | URL |
|---------|-----|
| API | http://localhost:9040 |
| Serial | http://localhost:9040/serial |
| Health | http://localhost:9040/health |
| Docs | http://localhost:9040/docs |
| Status | http://localhost:9040/admin/status |

## Serial

- Monitor en vivo de rutas (`/Datos/...`)
- Historial SQLite en volumen `/data/serial_log.db`
- Últimas 100 + filtro fecha/hora: UI o `GET /serial/api/logs?limit=100&date_from=...`

## Reinicios

| Tipo | Cómo |
|------|------|
| Automático | Watchdog: si Mongo falla N veces (`DB_FAIL_THRESHOLD`) o hay muchos 5xx, el proceso sale y Docker lo relanza |
| Manual (app) | `curl -X POST http://localhost:9040/admin/restart -H "X-Restart-Token: Proyecto2026!"` |
| Manual (Docker) | `docker compose restart ztrack-industria-api` |

## Mongo del host

Mongo debe escuchar en `0.0.0.0:27017`. Desde el contenedor se usa `host.docker.internal`.

Si falla la red:

```env
MONGO_DETAILS=mongodb://172.17.0.1:27017
```
