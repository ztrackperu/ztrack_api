# Conclusiones del `docker compose up` (producción / zgroupserver)

Confirmado por `ztrack_db_probe` el **29-nov-2026 21:11**. Hay **dos fallos independientes**. El stack Docker **sí arranca**; las APIs quedan degradadas.

---

## Resultado del probe (fuente de verdad)

```text
MONGO veredicto=RED
  host.docker.internal → 172.17.0.1:27017  TCP fail (Connection refused)
  192.168.1.30:27017                      TCP ok   ← usar esta URI
  URI actual: mongodb://host.docker.internal:27017
  BD configurada: integrado

MYSQL veredicto=AUTH
  host.docker.internal → 172.17.0.1:3306   TCP ok
  192.168.1.30:3306                       TCP ok
  Error: 1044 Access denied for user 'ztrack2023'@'%' to database 'zgroupztrack'
```

---

## 1) MongoDB → **RED** (bindIp / host mal — no es password)

`host.docker.internal` resuelve a `172.17.0.1`. Mongod **no** escucha ahí; sí en `192.168.1.30:27017` (probe: `tcp: ok`).

**En el `.env` de producción** (`/var/www/html/produccion/ztrack_api/.env`):

```bash
MONGO_DETAILS=mongodb://192.168.1.30:27017
# Tras conectar, confirma el nombre real (puede no ser "integrado"):
BD_DETAILS_API=integrado
```

```bash
cd /var/www/html/produccion/ztrack_api
# editar .env como arriba
docker compose up -d --force-recreate ztrack-api ztrack-mongodb ztrack-industria db-probe
docker compose run --rm db-probe   # debe pasar a MONGO=OK (o DB si el nombre de BD está mal)
```

---

## 2) MySQL → **AUTH** (TCP OK, sin GRANT)

MySQL **sí** es alcanzable desde Docker (`172.17.0.1:3306` y `192.168.1.30:3306`). El user autentica pero **no tiene permiso** sobre `zgroupztrack` (`1044`).

En el MySQL del host (como root / admin):

```sql
SHOW GRANTS FOR 'ztrack2023'@'%';
GRANT ALL PRIVILEGES ON zgroupztrack.* TO 'ztrack2023'@'%';
FLUSH PRIVILEGES;
```

Si el user correcto es otro, ajusta `USER_DB` / `PASS_DB` / `DB` en `.env`.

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
