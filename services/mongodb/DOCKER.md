# Docker — ztrack_mongodb (:9020)

La API corre en Docker. **MongoDB y MySQL son del host del sistema** (no hay servicios de BD en Compose).

## Arranque

```bash
cp .env.example .env
# Ajustar MONGO_DETAILS, MYSQL_* y DB_URL al MySQL/Mongo del host
docker compose up -d --build
```

- API: http://localhost:9020  
- Serial: http://localhost:9020/serial  
- Health: http://localhost:9020/health  

## Serial / logs propios

- UI en vivo de rutas y procesos (`/maduradores/...`, crons, etc.)
- Persistencia: SQLite en volumen Docker `ztrack_mongo_serial_data` → `/data/serial_log.db`
- Últimas 100 + filtro por fecha/hora en la misma pantalla
- API: `GET /serial/api/logs?limit=100&date_from=YYYY-MM-DD HH:MM:SS&date_to=...`

## MySQL / Mongo del host

Desde el contenedor el host se alcanza como `host.docker.internal` (Compose ya lo declara).

MySQL debe escuchar en `0.0.0.0:3306` y permitir el usuario desde la red Docker. Mongo en `0.0.0.0:27017`.

Si falla la resolución, prueba en `.env`:

```env
MYSQL_HOST=172.17.0.1
MONGO_DETAILS=mongodb://172.17.0.1:27017
DB_URL=mysql+mysqlconnector://USER:PASS@172.17.0.1:3306/zgroupztrack
```

## Logs del contenedor

```bash
docker compose logs -f ztrack-mongodb-api
docker compose restart ztrack-mongodb-api
```
