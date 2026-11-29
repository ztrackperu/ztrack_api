# Conclusiones del `docker compose up` (producción / zgroupserver)

Medido en los logs que compartiste (29-nov-2026 ~21:08). Hay **dos fallos independientes**. El stack Docker **sí arranca**; las APIs quedan degradadas porque no pueden usar las BD del host.

---

## 1) MongoDB → veredicto **RED** (no es password)

| Señal en el log | Significado |
|-----------------|-------------|
| `host.docker.internal:27017: [Errno 111] Connection refused` | El contenedor **no abre TCP** al mongod |
| `/health` → **503** en `:9112` / `:9020` / `:9040` | Health exige Mongo OK |
| `GET /Starcool/...` y `POST /Datos/` → **500** | Misma causa |

En el host, `mongod` escucha solo:

- `127.0.0.1:27017`
- `192.168.1.30:27017`

**No** escucha en la IP del gateway Docker (`host.docker.internal` → `172.x`). Por eso es **red/bindIp**, no credenciales.

**Fix en `.env` del servidor:**

```bash
MONGO_DETAILS=mongodb://192.168.1.30:27017
BD_DETAILS_API=<nombre real de la BD en ese mongod>
```

Luego `docker compose up -d` (o recreate de api/mongodb/industria).

---

## 2) MySQL → veredicto **AUTH** (TCP sí llega)

| Señal en el log | Significado |
|-----------------|-------------|
| `(1044, "Access denied for user 'ztrack2023'@'%' to database 'zgroupztrack'")` | Login llega al server; **sin privilegio** sobre esa BD |
| `create_all omitido: ... 1044` en mongodb_api | Misma causa vía SQLAlchemy |
| Watchdog reinicia `:9010` tras 5 fallos | Loop de reinicio; no arregla el GRANT |

**No** es `Connection refused`: MySQL es alcanzable desde Docker. Falta:

```sql
GRANT ALL ON zgroupztrack.* TO 'ztrack2023'@'%';
FLUSH PRIVILEGES;
```

(o corregir `USER_DB` / `PASS_DB` / `DB` si el usuario real es otro).

Hasta entonces: `GET /usuarios/wonderful` y `POST /contenedores/...` → **500**, health `:9010` → **503**.

---

## 3) Qué NO es el problema

- El compose / Uvicorn / serial / UDP: arrancan bien.
- StarCool homologation (`view=full`): irrelevante mientras Mongo esté en RED.
- “Credenciales Mongo incorrectas”: con Connection refused **nunca** se llega a auth.

---

## 4) Cómo ver el veredicto al levantar

Cada API imprime al arranque líneas `[db-probe]` con `veredicto=OK|RED|AUTH|DB`.

```bash
docker compose up --build
# buscar: === DB PROBE al arranque ===

# solo el diagnóstico (one-shot):
docker compose --profile probe run --rm db-probe
```

| Veredicto | Acción |
|-----------|--------|
| `RED` Mongo | `MONGO_DETAILS=mongodb://192.168.1.30:27017` |
| `AUTH` MySQL | `GRANT` o user/pass/DB correctos |
| `OK` | listo |
