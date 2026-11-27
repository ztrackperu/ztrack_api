# Docker — ztrack_mysql (puerto 9010)

La API corre en Docker; **MySQL sigue en el sistema host** (no hay servicio MySQL en Compose).

## 1. Preparar MySQL del host

MySQL debe aceptar conexiones desde la red Docker:

```sql
-- Ejemplo: permitir al usuario desde cualquier host (ajusta privilegios)
CREATE USER IF NOT EXISTS 'ztrack'@'%' IDENTIFIED BY 'tu_password';
GRANT ALL ON zgroupztrack.* TO 'ztrack'@'%';
FLUSH PRIVILEGES;
```

En `my.cnf` / `mysqld.cnf` conviene:

```ini
bind-address = 0.0.0.0
```

Luego reinicia el servicio MySQL del sistema.

## 2. Configurar `.env`

```bash
cp .env.example .env
# Editar USER_DB, PASS_DB, DB
# HOST=host.docker.internal  (default en compose)
```

## 3. Levantar

```bash
docker compose up -d --build
```

> Si el puerto **9010** ya está ocupado en el host (p. ej. MinIO), libera ese puerto o cambia el mapeo en `docker-compose.yml` (`"9012:9010"`).

API: `http://localhost:9010`  
Serial: `http://localhost:9010/serial`  
Swagger: `http://localhost:9010/docs`  
Health: `http://localhost:9010/health`  

### Serial (monitor de rutas)

- Vista en vivo de cada hit a `/usuarios`, `/contenedores`, etc. (status + ms + error)
- Historial en SQLite del contenedor (`/data/serial_log.db`, volumen Docker)
- Últimas 100 + filtro por fecha/hora: UI o `GET /serial/api/logs?limit=100&date_from=...`

## 4. Reinicios

| Tipo | Cómo |
|------|------|
| Automático | Watchdog: si MySQL falla N veces (`DB_FAIL_THRESHOLD`) o hay demasiados 5xx de rutas (`ROUTE_FAIL_THRESHOLD`), el proceso sale y Docker (`restart: unless-stopped`) lo vuelve a levantar |
| Manual (app) | `curl -X POST http://localhost:9010/admin/restart -H "X-Restart-Token: Proyecto2026!"` |
| Recrear pool | `curl -X POST http://localhost:9010/admin/reset-pool -H "X-Restart-Token: Proyecto2026!"` |
| Manual (Docker) | `docker compose restart ztrack-mysql-api` |

Estado del watchdog: `GET /admin/status`

## 5. Logs

```bash
docker compose logs -f ztrack-mysql-api
```

## 6. Nota WSL2 / Linux

`extra_hosts: host.docker.internal:host-gateway` hace que el contenedor llegue al MySQL del host. Si falla la conexión, prueba en `.env`:

```env
HOST=172.17.0.1
```

(o la IP de `docker bridge` / `ip route | grep default`).
