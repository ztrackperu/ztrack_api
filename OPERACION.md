# Operación del stack ZTRACK (`ztrack_api`)

## Serial por puerto

| Puerto | Serial | Health | Reinicio manual |
|--------|--------|--------|-----------------|
| **9010** mysql | http://HOST:9010/serial | `/health` | botón UI o `POST /admin/restart` + `X-Restart-Token` |
| **9020** mongodb | http://HOST:9020/serial | `/health` | igual |
| **9040** industria | http://HOST:9040/serial | `/health` | igual |
| **9112** api | http://HOST:9112/serial | `/health` | igual · hub en `/` |
| **7111** udp | http://HOST:7111/serial (login) | `/health` | UI: contenedor (`/api/container/restart`) o motor (`/api/service/restart`) |

Token default: `RESTART_TOKEN` / `Proyecto2026!`

## Reinicio automático (no cuelga eterno)

Cada API FastAPI tiene watchdog en **hilo aparte**:

1. **DB crítica** cae N veces → `os._exit(1)` → Docker `restart: unless-stopped` relanza.
2. **Errores 500** de ruta en racha → mismo reinicio.
3. **Stall**: si una petición no termina en `STALL_TIMEOUT_SEC` (default 120s) → reinicio (cubre event loop bloqueado por MySQL sync).
4. **Timeout HTTP** `REQUEST_TIMEOUT_SEC` (default 90s) → responde 504 (excepto SSE `/stream`).

MySQL `:9010` ya usa `asyncio.to_thread` en rutas de negocio (no bloquea el loop).  
Mongo/API aún tienen MySQL sync en algunos jobs: el **stall detector** mitiga cuelgues.

Pool MySQL `:9010`: `blocking=False` + `connect_timeout` → falla rápido si no hay conexión.

## Arranque tras apagado / encendido

1. Compose ya tiene `restart: unless-stopped` en los 5 servicios → si **Docker arranca**, los contenedores vuelven solos.
2. Para forzar el stack al boot del SO (Linux con systemd + docker engine):

```bash
chmod +x scripts/boot-up.sh
sudo cp deploy/ztrack-stack.service /etc/systemd/system/
# ajustar User/WorkingDirectory si hace falta
sudo systemctl daemon-reload
sudo systemctl enable --now ztrack-stack.service
```

3. **WSL2 / Docker Desktop**: habilitar “Start Docker Desktop when you log in”. Los contenedores `unless-stopped` se recuperan al abrir Docker. El unit systemd solo aplica si usas Docker Engine dentro de la distro.

## Funciones bloqueantes identificadas

| Zona | Riesgo | Mitigación actual |
|------|--------|-------------------|
| `services/mongodb/**/funciones/*.py` `connect_mysql()` dentro de `async def` | Bloquea event loop | Stall watchdog + request timeout + connect_timeout corto |
| `app/server/funciones/{comando,datos,…}.py` MySQL sync | Igual | Igual |
| Pool `PooledDB(blocking=True)` (antes) | Espera infinita | Cambiado a `blocking=False` |
| SSE serial | Timeout mataría el stream | Exento de `wait_for` |
| UDP workers HTTP a `:9020` | Cola saturada | motor UDP: cola, drop, auto_restart interno + reinicio contenedor |

## Mongo/MySQL del host: red vs credenciales

En producción (`zgroupserver`) `mongod` suele escuchar **solo** `127.0.0.1:27017` y `192.168.1.30:27017` (no `0.0.0.0`).  
Los contenedores resuelven `host.docker.internal` → gateway Docker (`172.x`), que **no** está en el `bindIp` → `Connection refused` (fallo de **RED**, no de password).

| Veredicto probe | Significado | Acción |
|-----------------|-------------|--------|
| `RED` | TCP no llega | `MONGO_DETAILS=mongodb://192.168.1.30:27017` (o incluir la IP Docker en `bindIp` / firewall) |
| `AUTH` | TCP OK, login/GRANT fallan | Revisar user/pass o `GRANT` |
| `OK` | usable | — |

Probe interno (sin salir a Internet):

```bash
docker compose exec ztrack-api python /ztrack_api/scripts/db_probe_internal.py
# o sin rebuild:
docker cp scripts/db_probe_internal.py ztrack_api:/tmp/db_probe_internal.py
docker exec ztrack_api python /tmp/db_probe_internal.py
```

## StarCool flota `:9112` (homologación `para_9112.md`)

| URL | Uso |
|-----|-----|
| `GET /Starcool/ultimo_estado_dispositivos/` | Default **full** → `ultimo_dato` documento oficial completo |
| `GET /Starcool/ultimo_estado_dispositivos/?view=compact` | 23 claves livianas |
| `GET /Starcool/dispositivos/?view=full` | Alias |
| `GET /Starcool/buscar_datos_oficiales/{imei}` | Histórico alineado (mismas claves full) |

Detalle y criterio de cierre: [`para_9112.md`](para_9112.md).

## Comandos útiles

```bash
cd ztrack_api
docker compose up -d --build
docker compose ps
curl -s localhost:9112/          # hub
curl -s localhost:9020/admin/status
curl -s 'localhost:9112/Starcool/ultimo_estado_dispositivos/?view=full' | head
curl -s 'localhost:9112/Starcool/ultimo_estado_dispositivos/?view=compact' | head
```
