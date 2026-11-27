# Plan de integración total — ZTRACK (compose unificado en `ztrack_api`)

Objetivo: que **`ztrack_mysql` (:9010)**, **`ztrack_mongodb` (:9020)**, **`ztrack_industria` (:9040)** y **`ztrack_api` (:9112)** se levanten con **un solo `docker compose`** anclado en el proyecto `ztrack_api/`, **conservando puerto, rutas y lógica de cada servicio**, sin fundir todo en un único proceso FastAPI.

Documento de planificación (no implementa aún el compose unificado).

---

## 1. Resumen ejecutivo

| Decisión | Elección recomendada |
|----------|----------------------|
| Modelo de unión | **Multi-servicio** (5 contenedores) en un compose, no monolito de código |
| Ancla del compose | `ztrack_api/docker-compose.yml` |
| Código fuente | **Asimilado dentro de `ztrack_api/services/`** (+ `app/` para :9112). Ya no depende de `../ztrack_*` |
| Bases de datos | Siguen en el **host** (Mongo + MySQL del sistema); **no** meterlas en el stack |
| Puertos públicos | **9010 / 9020 / 9040 / 9112 / 7111 + 5050/udp** |
| Serial / reinicio | Cada servicio mantiene su panel serial/health/restart y volumen propio |

### Evaluación: ¿por qué asimilar archivos y no solo `context: ../`?

| Enfoque | Pros | Contras | Veredicto |
|---------|------|---------|-----------|
| A) Compose con `context: ../ztrack_mysql` | Rápido de cablear | `ztrack_api` **vacío** de código ajeno; clonar solo esa carpeta no despliega el stack; dos fuentes de verdad | Insuficiente como “proyecto definitivo” |
| B) **Copiar/asimilar a `ztrack_api/services/*`** | Un solo árbol versionable; `docker compose` self-contained; UDP incluido; onboarding claro | Hay que sincronizar si alguien edita aún las carpetas hermanas | **Elegido** |
| C) Fusionar todo en un solo FastAPI | — | Colisión de rutas/puertos; un crash tumba todo | Rechazado |

**Estado:** B implementado. Las carpetas hermanas `linux/ztrack_*` y `linux/udp` quedan como histórico; la operación debe hacerse desde `ztrack_api`.

**Veredicto de bases de datos:** comparten la **misma instancia** de MySQL y de Mongo del host, pero **no** son “una sola BD de aplicación”. Hay solapes reales en MySQL (`zgroupztrack`) y en algunas BD Mongo compartidas (`ztrack_ja`, `config_ztrack`). Eso es compatible con multi-servicio si se unifican credenciales/env y se evita pelear por puertos.

---

## 2. Inventario actual (estado post-dockerización)

| Servicio | Puerto | Rol | Persistencia principal | Serial | Reinicio |
|----------|--------|-----|------------------------|--------|----------|
| `ztrack_mysql` | **9010** | Usuarios + contenedores live | MySQL `zgroupztrack` | `/serial` | auto + manual |
| `ztrack_mongodb` | **9020** | Homologación maduradores/StarCool/Nestlé/túnel (cron + UDP) | Mongo multi-BD + MySQL live | `/serial` | (serial; reforzar watchdog al unificar) |
| `ztrack_industria` | **9040** | Sensores de suelo | Mongo `ztrack_industria` | `/serial` | auto + manual |
| `ztrack_api` | **9112** | Comandos, recetas, Maersk genset, control | Mongo `integrado` (+ otras) + MySQL | `/serial` | auto + manual |

### Rutas que el cron ya asume (`cron_procesos.md`)

| Puerto | Rutas críticas |
|--------|----------------|
| 9010 | `/usuarios/wonderful` |
| 9020 | `/maduradores/...`, `/starcool/...`, `/starcoolapi/...` |
| 9112 | `/Maersk/livegenerador`, `/Comandos/sintonizar_jhon_vena/` |
| 9040 | (no en ese cron; servicio systemd separado) |

Cualquier integración que cambie puertos o paths **rompe producción**. El plan debe ser *puerto-estable*.

---

## 3. ¿Comparten la misma base de datos?

### 3.1 MySQL (host `:3306`)

| Proyecto | BD típica | Tablas / uso |
|----------|-----------|--------------|
| `ztrack_mysql` | **`zgroupztrack`** | `usuarios`, `contenedores`, live UI |
| `ztrack_mongodb` | **`zgroupztrack`** | UPDATE live `contenedores` + lecturas telemetría; SQLAlchemy `DB_URL` |
| `ztrack_api` | **`zgroupztrack`** | Homologación / comandos / validaciones |
| `ztrack_industria` | — | **No usa MySQL** |

**Conclusión MySQL:** sí, **misma base lógica `zgroupztrack`** para tres de cuatro APIs. Es un recurso compartido de lectura/escritura concurrente → hay que unificar usuario/password/host y cuidar pools (no abrir 4×N conexiones sin límite).

### 3.2 MongoDB (host `:27017`)

| Proyecto | BD(s) principales | Notas |
|----------|-------------------|-------|
| `ztrack_api` | **`integrado`** (env `BD_DETAILS`) + `ztrack_ja`, `config_ztrack`, colecciones mensuales `D_*` / `G_*` | Control/operación |
| `ztrack_mongodb` | **Muchas BD dinámicas** (por IMEI/mes/repositorio) + `ztrack_ja`, `config_ztrack` | Homologación masiva; el client Motor no fija una sola BD |
| `ztrack_industria` | **`ztrack_industria`** (+ `ztrack_ja` en externa) | Dominio aislado de sensores |
| `ztrack_mysql` | — | Solo MySQL |

**Conclusión Mongo:** misma **instancia** del host; BD de aplicación **distintas** en lo principal (`integrado` ≠ `ztrack_industria` ≠ repos mensuales de mongodb). **Solape real:** `ztrack_ja` y `config_ztrack` las tocan `api` y `mongodb` (y a veces industria vía externa). No es conflicto de compose; es riesgo de datos cruzados ya existente.

### 3.3 Serial SQLite

Cada contenedor tiene su propio `/data/serial_log.db` (volumen Docker distinto). **No se comparten** y así debe seguir.

```
                    ┌─────────────────────────────┐
   HOST             │  MySQL  zgroupztrack :3306  │
                    │  Mongo  :27017              │
                    └──────────────▲──────────────┘
                                   │ host.docker.internal
        ┌──────────────────────────┼──────────────────────────┐
        │                          │                          │
   ┌────┴────┐   ┌────┴────┐   ┌────┴────┐   ┌────┴────┐
   │ :9010   │   │ :9020   │   │ :9040   │   │ :9112   │
   │ mysql   │   │ mongodb │   │ indust. │   │ api     │
   │ API     │   │ API     │   │ API     │   │ API     │
   └────┬────┘   └────┬────┘   └────┬────┘   └────┬────┘
        │             │             │             │
     serial SQLite (volumen por servicio, aislado)
```

---

## 4. Estrategias evaluadas

### A) Fusionar todo el código en un solo FastAPI / un solo puerto

- **Desventaja crítica:** colisión de rutas (`/Datos` industria vs api; `/Starcool` vs `/starcool`; `/serial`, `/health`).
- Un solo proceso = un reinicio tumba cron de **todos** los puertos.
- Dependencias conflictivas (mysqlclient vs connector, Python 3.11 vs 3.12 en Dockerfiles).
- **Rechazada** para la fase de integración operativa.

### B) Un solo contenedor, 4 procesos supervisados (supervisord)

- Conserva puertos con varios uvicorn.
- Reinicio “por servicio” es más frágil; healthchecks Docker por proceso complicados.
- Imagen monstruo (deps de los cuatro).
- **No recomendada** como diseño principal.

### C) **Compose multi-servicio con 4 contenedores** (recomendada)

- Cada uno: su Dockerfile, puerto, serial, watchdog, health.
- Un `docker compose up -d --build` levanta el ecosistema.
- Fallo/reinicio de `:9112` **no** baja `:9010`/`:9020`/`:9040`.
- Cron y systemd actuales siguen válidos a nivel puerto.
- Build `context: ../ztrack_*` desde `ztrack_api` (monorepo hermano).

### D) Copiar código a `ztrack_api/services/{mysql,mongodb,...}`

- Útil a largo plazo (repo único empaquetado).
- Hoy duplica mantenimiento; mejor **fase 2** tras estabilizar C.

**Elección: C ahora; D opcional después.**

---

## 5. Diseño propuesto del stack en `ztrack_api`

### 5.1 Estructura objetivo (implementada)

```
ztrack_api/                          # PROYECTO DEFINITIVO
├── app/                             # API :9112
├── services/
│   ├── mysql/                       # :9010  (ex ztrack_mysql)
│   ├── mongodb/                     # :9020  (ex ztrack_mongodb)
│   ├── industria/                   # :9040  (ex ztrack_industria)
│   ├── udp/                         # :7111 + :5050/udp (ex udp/)
│   └── README.md
├── docker-compose.yml               # 5 services, contexts ./services/* y .
├── docker-compose.host-network.yml
├── .env / .env.example
├── Dockerfile                       # solo imagen :9112
├── integracion_total.md
└── api_z.md
```

### 5.2 Esqueleto de servicios (implementado)

```yaml
services:
  ztrack-mysql:      # build: ./services/mysql      :9010
  ztrack-mongodb:    # build: ./services/mongodb    :9020
  ztrack-industria:  # build: ./services/industria  :9040
  ztrack-api:        # build: . (app/)              :9112
  ztrack-udp:        # build: ./services/udp        :7111 + :5050/udp
                     # ZTRACK_MONGODB_BASE=http://ztrack-mongodb:9020
```

Comunes a todos:

- `extra_hosts: host.docker.internal:host-gateway`
- `restart: unless-stopped`
- volumen serial propio
- misma red bridge del compose (comunicación opcional service-to-service)
- **sin** servicios `mongo`/`mysql` en el YAML

### 5.3 Qué NO hacer en v1

- No poner Nginx/gateway delante (salvo necesidad explícita).
- No renombrar paths del cron.
- No compartir un único volumen `/data` entre los cuatro (mezclaría seriales).
- No forzar `network_mode: host` por defecto (solo overlay opcional si LAN/firewall lo exige).

---

## 6. Variables de entorno — unificación

Hoy los nombres **divergen** y es un punto bloqueante de integración limpia:

| Concepto | mysql (:9010) | mongodb (:9020) | industria (:9040) | api (:9112) |
|----------|---------------|-----------------|-------------------|-------------|
| MySQL host | `HOST` | `MYSQL_HOST` + `DB_URL` | — | `MYSQL_HOST` |
| MySQL user | `USER_DB` | `MYSQL_USER` | — | `MYSQL_USER` |
| MySQL pass | `PASS_DB` | `MYSQL_PASSWORD` | — | `MYSQL_PASSWORD` |
| MySQL db | `DB` | `MYSQL_DATABASE` | — | `MYSQL_DATABASE` |
| Mongo URI | — | `MONGO_DETAILS` | `MONGO_DETAILS` | `MONGO_DETAILS` |
| Mongo DB app | — | (dinámico en código) | `BD_DETAILS=ztrack_industria` | `BD_DETAILS=integrado` |
| Restart token | `RESTART_TOKEN` | (si falta, añadir) | `RESTART_TOKEN` | `RESTART_TOKEN` |

**Plan env unificado (`.env` en `ztrack_api`):**

```env
# Host DBs
MONGO_DETAILS=mongodb://host.docker.internal:27017
MYSQL_HOST=host.docker.internal
MYSQL_PORT=3306
MYSQL_USER=ztrack2023
MYSQL_PASSWORD=...
MYSQL_DATABASE=zgroupztrack

# Alias para ztrack_mysql (mapeo en compose)
HOST=${MYSQL_HOST}
PORT_DB=${MYSQL_PORT}
USER_DB=${MYSQL_USER}
PASS_DB=${MYSQL_PASSWORD}
DB=${MYSQL_DATABASE}

# Mongo por servicio
BD_DETAILS_API=integrado
BD_DETAILS_INDUSTRIA=ztrack_industria

DB_URL=mysql+mysqlconnector://${MYSQL_USER}:${MYSQL_PASSWORD}@${MYSQL_HOST}:3306/${MYSQL_DATABASE}

RESTART_TOKEN=Proyecto2026!
AUTO_RESTART=1
```

En el compose, cada service recibe solo las vars que necesita (y el mapeo `HOST←MYSQL_HOST` para mysql).

---

## 7. Solapes funcionales y cómo conviven

| Tema | Riesgo | Mitigación |
|------|--------|------------|
| `/Starcool` (9112) vs `/starcool` (9020) | Confusión humana; cron usa 9020 | Documentar matriz puerto↔ruta; no unificar paths en v1 |
| `/Datos` (9112) vs `/Datos` (9040) | Mismo path, distinto dominio | Separación por puerto es suficiente |
| `/Nestle` vs `/nestle` | Idem | Idem |
| Escritura concurrente MySQL `contenedores` | Contención / locks | Pools acotados; unificar connector; evitar N pools enormes |
| Mongo `ztrack_ja` compartido | Datos cruzados api↔mongodb | Inventario de colecciones; no mezclar jobs de homologación |
| Contenedores viejos sueltos | Conflicto de nombre/puerto al unificar | `docker rm -f` de stacks previos; nombres fijos en compose |
| `INTERNAL_BASE_URL` mongodb | Self-call a 9020 | Debe ser `http://127.0.0.1:9020` **dentro** de su contenedor (sigue OK) |

---

## 8. Desafíos y puntos a resolver (checklist de éxito)

### P0 — Bloqueantes antes del compose unificado

Detalle ampliado en **§8.1–§8.4** más abajo.

1. **MySQL en `ztrack_mongodb` (legado localhost → riesgo actual de import-time)** — ver §8.1  
2. **Env naming divergente (`HOST` vs `MYSQL_HOST`)** — ver §8.2  
3. **Cutover contenedores/puertos/systemd** — ver §8.3 (**hoy `:9010` lo tiene MinIO**)  
4. **Health/watchdog vs MySQL caído (restart-loop)** — ver §8.4  

---

## 8.1 Desafío 1 — MySQL en `ztrack_mongodb` (hardcodes / conexión al arranque)

### Estado real (nov 2026)

`mongo_ok.md` hablaba de `host="localhost"` hardcodeado en muchos archivos. **Eso ya se mitigó en gran parte:** el código usa `server/generico/mysql_env.py` → `connect_mysql()` con `MYSQL_HOST` (default `host.docker.internal`).

El desafío **ya no es “localhost literal en cada connect”**, sino estos residuos que **sí rompen o degradan** el stack unificado:

| Residuo | Dónde | Efecto |
|---------|-------|--------|
| Conexión **al importar el módulo** | `madurador.py`, `starcool.py`, `starcool_api.py`, `nestle.py`, `simular.py`, `fresmark.py`: `db_connection = connect_mysql()` en `try/except` a nivel módulo | Al cargar la app (o la 1ª ruta que importe el módulo) intenta MySQL del host. Si falla → `db_connection=None`. Rutas que usen esa global **fallan en runtime** o escriben a medias. |
| Pool **al importar** | `starcool_api.py`: `MySQLConnectionPool(**mysql_kwargs())` en try/except | Si MySQL no está, `mysql_pool=None`. Jobs `/starcoolapi/...` del cron quedan rotos aunque el contenedor “suba”. |
| Defaults con password en código | `mysql_env.py`, `DB_URL` default en `database.py` | Funciona en lab; en producción un `.env` mal mapeado cae a credenciales viejas sin aviso claro. |
| Self-call interno | `INTERNAL_BASE_URL` default `http://127.0.0.1:9020` en túnel | Correcto **dentro** del contenedor 9020; incorrecto si alguien lo apunta al host sin cuidado. |

### Cómo afecta a la integración

1. **El contenedor `:9020` puede verse “healthy”** aunque MySQL esté mal: el `/health` actual solo responde `{"status":"ok"}` sin pingear MySQL.  
2. **El cron de homologación** (`/starcool/...`, `/starcoolapi/...`, maduradores) **depende de MySQL live** (`contenedores`). Sin MySQL alcanzable vía `MYSQL_HOST`, el job “corre” (HTTP 200/500 según ruta) pero **no homologa bien**.  
3. En compose unificado, si el `.env` pone `MYSQL_HOST=host.docker.internal` pero el MySQL del sistema no escucha en la interfaz que Docker ve, **solo mongodb/api se degradan**; mysql:9010 ni siquiera arranca útil.  
4. Varias conexiones/pools por módulo (no un pool único compartido) → más presión a `max_connections` cuando convivan 9010+9020+9112.

### Qué hay que resolver (éxito)

- [ ] Auditar que **ningún** `connect` quede con host fijo; todo vía `mysql_env` / `DB_URL`.  
- [ ] Eliminar o hacer **lazy** las conexiones a nivel de módulo (`db_connection = connect_mysql()` al import).  
- [ ] Pool único lazy (o reutilizar el de `mysql_env`) con `pool_size` acotado.  
- [ ] `/health` de mongodb: reportar mongo + mysql (mysql degradado ≠ tumbar liveness si se decide así).  
- [ ] Actualizar `mongo_ok.md` (hoy exagera el problema de `localhost` literal).

---

## 8.2 Desafío 2 — Unificar nombres de variables de entorno

### Problema

El **mismo concepto** (host MySQL del sistema) tiene **nombres distintos** según proyecto:

| Servicio | Variables que realmente lee el código |
|----------|----------------------------------------|
| `ztrack_mysql` (:9010) | `HOST`, `PORT_DB`, `USER_DB`, `PASS_DB`, `DB` |
| `ztrack_mongodb` (:9020) | `MYSQL_HOST`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_DATABASE`, `MYSQL_PORT` + `DB_URL` (SQLAlchemy) |
| `ztrack_api` (:9112) | `MYSQL_HOST`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_DATABASE`, `MYSQL_PORT` |
| `ztrack_industria` | no MySQL; `MONGO_DETAILS`, `BD_DETAILS` |

Si el compose unificado solo define `MYSQL_HOST=...` y **no** exporta también `HOST=...` al servicio mysql, **`:9010` no conecta** aunque 9020/9112 sí.

### Cómo afecta

- Un solo `.env` “bonito” con `MYSQL_*` **no basta**: hay que **mapear aliases en el YAML** del service `ztrack-mysql`, o renombrar el código de mysql a `MYSQL_*`.  
- `DB_URL` de mongodb debe construirse con el **mismo** user/pass/host; si se desincroniza del `MYSQL_*`, el túnel SQLAlchemy va a un sitio y `connect_mysql()` a otro.  
- `BD_DETAILS` choca semánticamente: en api = `integrado`, en industria = `ztrack_industria`. En un `.env` compartido **no** puede existir un solo `BD_DETAILS` global sin override por servicio.

### Qué hay que resolver

- [ ] `.env` canónico `MYSQL_*` + `MONGO_DETAILS`.  
- [ ] En compose, service mysql: `HOST: ${MYSQL_HOST}`, `USER_DB: ${MYSQL_USER}`, etc.  
- [ ] Overrides por servicio: `BD_DETAILS` distinto en api vs industria.  
- [ ] Smoke: cada contenedor imprime/consulta `/admin/status` o equivalent y muestra el host efectivo.

---

## 8.3 Desafío 3 — Cutover (contenedores, puertos, systemd)

### Problema

Hoy conviven stacks **sueltos** y **otros productos** en los mismos puertos. Evidencia en este host (nov 2026):

| Puerto | Quién lo usa ahora | Implicación |
|--------|--------------------|-------------|
| **9010** | **`zgroup_minio`** (`9010→9000`) | **Bloqueante:** no se puede publicar `ztrack_mysql` en 9010 sin mover MinIO o elegir otro puerto (pero el cron exige 9010). |
| 9020 | `ztrack_mongodb_api` | Habrá que **recrear** bajo el compose unificado (mismo nombre/puerto → conflicto si no se baja antes). |
| 9040 | `ztrack_industria_api` | Idem. |
| 9112 | `ztrack_api` | Idem. |
| systemd | `ztrack_*.service` en `cron_procesos.md` | Si systemd y Docker pelean el mismo puerto → flapping / bind error. |

Además hay restos: `ztrack_apiok`, `ztrack_mongo` en **27018**, `apiztrackok-mongo` en **27019** — confusión de “cuál Mongo es el del sistema”.

### Cómo afecta

1. `docker compose up` del stack unificado **falla** con “port already allocated” o “container name in use”.  
2. Si se fuerza recreate sin bajar MinIO, **se pierde** el mapeo 9010 de MinIO o no arranca mysql-api.  
3. El cron sigue pegándole a `:9010/usuarios/wonderful` — si 9010 es MinIO, el cron **ya no habla con ztrack_mysql** (posible fallo silencioso o basura en logs).  
4. Doble supervisión (systemd + Docker `restart: unless-stopped`) puede reiniciar “el otro” proceso al detectar puerto caído.

### Qué hay que resolver

- [ ] Decisión explícita: **¿9010 es ZTRACK mysql-api o MinIO?** En producción del cron debe ser ZTRACK; MinIO debe mudarse (p.ej. 9000/9011 ya parcial).  
- [ ] Runbook cutover: `compose down` de stacks individuales → liberar nombres/puertos → `compose -f ztrack_api/docker-compose.yml up -d`.  
- [ ] Desactivar o enmascarar `ztrack_*.service` en el host que use Docker.  
- [ ] Documentar URI Mongo real del host (27017 vs 27018/27019) en el `.env` unificado.

---

## 8.4 Desafío 4 — Healthcheck / watchdog y restart-loop si MySQL falla

### Problema

Cada servicio puede “suicidarse” (`os._exit`) para que Docker lo relance. Si la condición de suicidio es **“MySQL no responde”** y MySQL está caído o inalcanzable desde Docker, el contenedor entra en **bucle de reinicio**.

Comportamiento actual desigual:

| Servicio | Health | Watchdog auto-restart |
|----------|--------|------------------------|
| mysql :9010 | Depende de MySQL | Sí, umbral fallos DB |
| mongodb :9020 | `/health` **siempre ok** (no chequea DB) | No alineado al patrón api/industria |
| industria :9040 | Mongo | Sí, Mongo |
| api :9112 | Mongo crítico; MySQL se reporta degradado | Sí, sobre **Mongo** (no solo MySQL) |

### Cómo afecta

1. En stack unificado, un MySQL host caído puede:  
   - tumbar **solo** `:9010` en loop (esperado pero ruidoso), y/o  
   - si se “alinea” mal mongodb/api para exigir MySQL en health → **tumbar 9020/9112** aunque Mongo esté bien → **rompe el cron de maduradores/Maersk**.  
2. Healthcheck Docker (`curl /health`) distinto de la lógica de negocio: mongodb “healthy” con MySQL muerto **engaña** al operador.  
3. `restart: unless-stopped` + watchdog agresivo = CPU/logs saturados y ventanas sin servicio cada N segundos.

### Política recomendada (para tener éxito)

| Servicio | Liveness Docker (`/health` → 200) | Ready / status | Auto-restart |
|----------|-----------------------------------|----------------|--------------|
| :9010 mysql | MySQL OK | MySQL | Sí si MySQL falla N veces |
| :9020 mongodb | Proceso up (+ Mongo OK ideal) | Mongo + MySQL detallado | Auto por **Mongo** o errores de ruta; MySQL degradado **sin** matar proceso |
| :9040 industria | Mongo OK | Mongo | Sí si Mongo falla |
| :9112 api | Mongo OK | Mongo + MySQL | Igual que ahora: Mongo/rutas; MySQL degradado visible |

### Qué hay que resolver

- [ ] Congelar esa matriz en código antes del compose unificado.  
- [ ] Umbrales (`DB_FAIL_THRESHOLD`, `ROUTE_FAIL_THRESHOLD`) iguales y documentados.  
- [ ] Prueba de caos: cortar MySQL 2 minutos y verificar que **9020/9040/9112 siguen al pie** y solo 9010 cicla o queda unhealthy.

### P1 — Robustez operativa

5. **Límites de pool MySQL**  
   - 3 servicios × pool (10–32) pueden saturar `max_connections` del host.  
   - Definir `DB_MAX_CONNECTIONS` / `pool_size` bajos y documentar suma ≤ margen del servidor.

6. **Watchdog asimétrico**  
   - industria/mysql/api tienen resilience; mongodb serial sí, watchdog auto-restart menos maduro.  
   - Alinear mongodb al mismo patrón al integrar.

7. **Imágenes / Python**  
   - mysql: 3.11 + `mysqlclient` (apt headers).  
   - mongodb: 3.12-slim.  
   - industria/api: 3.11.  
   - Compose multi-build lo tolera; no unificar base image en v1.

8. **Build contexts relativos**  
   - Compose en `ztrack_api` con `context: ../ztrack_mysql` exige clonar/mantener el monorepo completo.  
   - Documentar: no funciona si solo se copia la carpeta `ztrack_api` suelta.

9. **Secretos en `.env`**  
   - Un solo `.env` con password real; no commitear.  
   - Rotar `RESTART_TOKEN` en despliegue.

10. **Cron / systemd**  
    - Tras unificar compose, los `systemctl restart ztrack_*.service` pueden pelear con Docker (doble supervisor).  
    - **Resolver:** en el host de producción, **o** systemd **o** Docker compose; no ambos sobre el mismo puerto.

### P2 — Mejora / fase 2

11. Panel índice en `:9112/` o `:9112/stack` con links a seriales 9010/9020/9040/9112.  
12. Overlay `host-network` documentado para Mongo LAN.  
13. Mover código a `ztrack_api/services/*` (opción D) si se quiere un solo artefacto desplegable.  
14. Observabilidad: unificar formato de logs serial o export métricas.  
15. Inventario formal de BD Mongo usadas por homologación (lista de nombres `*_MM_YYYY`).

---

## 9. Plan de implementación por fases

### Fase 0 — Preparación (sin cortar servicio)

- [ ] Congelar inventario de contenedores/puertos en el host.
- [ ] Crear `.env.stack.example` unificado en `ztrack_api`.
- [ ] Auditar y eliminar hardcodes MySQL `localhost` en `ztrack_mongodb` (P0).
- [ ] Confirmar que cada servicio solo arranca bien en solitario con `host.docker.internal`.

### Fase 1 — Compose unificado (MVP)

- [ ] Escribir `ztrack_api/docker-compose.yml` con 4 services + 4 volúmenes serial.
- [ ] Mapear env por servicio (§6).
- [ ] Probar: `docker compose up -d --build` → curl 9010/9020/9040/9112 `/` y `/serial`.
- [ ] Probar rutas cron: wonderful, un madurador, livegenerador, sintonizar (aunque sea smoke).
- [ ] Documentar cutover (bajar compose viejos).

### Fase 2 — Endurecimiento

- [ ] Alinear watchdog mongodb.
- [ ] Ajustar pools MySQL.
- [ ] Health policies por servicio.
- [ ] Script `stack.sh` (up/down/status/logs).
- [ ] Decidir: desactivar unit files systemd que dupliquen puertos.

### Fase 3 — (Opcional) Consolidación de repo

- [ ] Copiar o submodulear apps bajo `ztrack_api/services/`.
- [ ] Un solo pipeline CI que buildee las 4 imágenes.
- [ ] Índice HTML de operaciones.

---

## 10. Criterios de éxito

1. Un comando desde `ztrack_api/`: `docker compose up -d --build` deja **cuatro** healthchecks en verde (o degraded controlado documentado).
2. Puertos **9010, 9020, 9040, 9112** responden con su API y su `/serial`.
3. Jobs del cron (`cron_procesos.md`) no requieren cambio de URL.
4. Reinicio manual de un servicio **no** apaga los otros tres.
5. MySQL/Mongo siguen siendo del **host**; el compose no inventa otra copia de datos.
6. Seriales quedan aislados por volumen.

---

## 11. Riesgos residuales (aceptar o atacar)

| Riesgo | Impacto | Notas |
|--------|---------|-------|
| Misma MySQL `zgroupztrack` con escritura concurrente | Medio | Ya ocurre hoy con procesos separados; el stack no lo empeora si se limitan pools |
| BD Mongo compartidas (`ztrack_ja`) | Medio | Deuda previa; inventariar antes de “optimizar” colecciones |
| Dependencia del monorepo completo | Bajo–medio | Context `../` |
| Operador confunde StarCool 9020 vs 9112 | Bajo | Matriz de rutas en runbook |
| MySQL host caído | Alto para 9010; medio para 9020/9112 | Health/policy distintos |

---

## 12. Recomendación final

**Unificar en compose multi-contenedor dentro de `ztrack_api`, sin fusionar código ni puertos.**  
Es la forma más eficiente y robusta: reutiliza Dockerfiles ya hechos, respeta el cron, aísla fallos y mantiene DBs del host.

**Antes de implementar el YAML unificado, cerrar P0:** hardcodes MySQL en `ztrack_mongodb`, mapeo env de `ztrack_mysql`, y procedimiento de cutover de contenedores sueltos.

Cuando se apruebe este plan, el siguiente paso concreto es implementar `docker-compose.yml` (4 services) + `.env.stack.example` + checklist de smoke en este mismo directorio.

---

## 13. Avance de implementación (nov 2026)

| Ítem | Estado |
|------|--------|
| Env canónico `HOST/USER_DB/PASS_DB/DB/PORT_DB` en api + mongodb | Hecho (`mysql_config` / `mysql_env`; aliases `MYSQL_*` fallback) |
| Sin connect MySQL al import en mongodb | Hecho (lazy + pool lazy en `starcool_api`) |
| Compose unificado 4 services en `ztrack_api/docker-compose.yml` | Hecho |
| Cutover MinIO `:9010` → `:19010` (`coti_zgroup`) | Hecho |
| Health/watchdog P4 (Mongo crítico en 9020/9112/9040; MySQL crítico solo 9010) | Hecho |
| MySQL host alcanzable desde Docker en este WSL | Pendiente de red/host (9020/9112 degradan MySQL sin tumbarse; 9010 queda unhealthy hasta que MySQL responda) |
| Código asimilado en `ztrack_api/services/{mysql,mongodb,industria,udp}` | Hecho |
| UDP en el mismo compose (:7111 / :5050) + `/health` | Hecho |
| Compose contexts locales (`./services/*`) sin depender de `../` | Hecho |
