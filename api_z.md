# Análisis `ztrack_api`

API FastAPI central del ecosistema ZTRACK “TEST”: **comandos a dispositivos**, **recetas/procesos de maduración**, **telemetría/control**, **generadores (Maersk)**, **StarCool**, **Nestlé** y consultas de gráficas. Puerto local **9112**. Usa **MongoDB** (principal) y **MySQL** (estado de contenedores / homologación).

En cron (`cron_procesos.md`) se invoca de forma recurrente:

- `GET :9112/Maersk/livegenerador`
- `GET :9112/Comandos/sintonizar_jhon_vena/`
- systemd: `ztrack_api.service`

---

## 1. Resumen ejecutivo

| Aspecto | Detalle |
|---------|---------|
| Stack | FastAPI 0.111, Uvicorn, Motor 3.4, Pydantic 2, `python-decouple`, `mysql-connector` |
| Puerto | **9112** (`app/main.py`, Docker `EXPOSE 9112`) |
| Mongo | Del **host** — `MONGO_DETAILS` + `BD_DETAILS` (default `integrado`) |
| MySQL | Del **host** — `MYSQL_HOST/USER/PASSWORD/DATABASE` vía `mysql_config.py` |
| Auth | Ninguna (reinicio manual con `RESTART_TOKEN`) |
| Docker | Sí — serial `/serial`, health, reinicio auto/manual, DBs host |
| Posición en ecosistema | API de **control/operación** y paneles (comandos, Maersk genset, madurador UI). Distinta de `ztrack_mongodb` (homologación UDP masiva), `ztrack_mysql` (live contenedores :9010) e `industria` (sensores suelo :9040). |

---

## 2. Alcance funcional

### Qué cubre

1. **Comandos remotes** a telemetrías (cola Mongo por IMEI/mes, demonio Jhon Vena, Pabesca, Guardia Civil, homologación batch ↔ MySQL).
2. **Recetas y procesos** de maduración (CRUD Mongo).
3. **Supervisión / control** de estados y comandos “libre / super_libre”.
4. **Datos genéricos** por IMEI (colecciones `D_{imei}_{mm}_{yyyy}`) + validación de comandos vs MySQL.
5. **Madurador UI**: gráficas/tablas e integración test.
6. **Generadores Maersk**: live, pre-proceso, gráfica, tabla, GPS, config empresa.
7. **StarCool**: ingestión, último estado dispositivos, búsqueda oficial.
8. **Nestlé**: endpoint de procesamiento/homologación.
9. **Generador** (módulo aparte): POST/GET por IMEI.

### Qué no monta (código presente)

| Router | Prefijo potencial | Estado |
|--------|-------------------|--------|
| `usuarios` | `/usuarios` | Comentado en `app.py` |
| `contenedores` | (estilo mysql) | Archivo existe, **no** incluido |
| `notificaciones` | `/notificaciones` | Archivo existe, **no** incluido |

---

## 3. Arquitectura

```
Cron / UI / dispositivos
         │  HTTP :9112
         ▼
┌────────────────────────────────────────────┐
│  FastAPI  app/server/app.py                │
│  /Madurador /Datos /Comandos /Recetas      │
│  /Procesos /Supervisador /Control          │
│  /Generador /Starcool /Maersk /Nestle      │
└───────────────┬──────────────┬─────────────┘
                │              │
         Motor Mongo      mysql.connector
         BD_DETAILS       MYSQL_* (host o servicio compose)
                │              │
         Colecciones      contenedores / telemetría
         D_* , control,   (homologación, validar comando)
         recetas, ids…
```

Patrón habitual de almacenamiento:

- Colección mensual: `D_{imei}_{MM}_{YYYY}` (a veces `D_control_{MM}_{YYYY}` para comandos).
- Contadores en colección `ids`.
- Cruzamiento con MySQL `contenedores` en jobs de homologación / validación.

---

## 4. Routers activos y rutas

Base: `http://<host>:9112`

### 4.1 Root

| Método | Ruta | Descripción |
|--------|------|-------------|
| GET | `/` | Welcome |
| — | `/docs` | Swagger |

### 4.2 `/Madurador`

| Método | Ruta | Función | Alcance |
|--------|------|---------|---------|
| POST | `/Madurador/TestIntegracion/` | `test_integrador` | Prueba de integración ZTRACK |
| POST | `/Madurador/DatosGraficaTabla/` | `data_madurador` | Serie gráfica + tabla madurador (Mongo + config empresa) |
| GET | `/Madurador/` | `obtener_madurador` | Listado (firma Page inconsistente con ResponseModel) |

### 4.3 `/Datos`

| Método | Ruta | Función | Alcance |
|--------|------|---------|---------|
| POST | `/Datos/` | `Guardar_Datos` | Ingestión trama → colección mensual; responde string (no ResponseModel) |
| GET | `/Datos/{imei}` | `retrieve_datos` | Lecturas del mes actual |
| GET | `/Datos/validarComando/` | `validar_comando` | Cruza MySQL contenedores vs comandos; **conflicto de orden** con `/{imei}` (`imei=validarComando`) |

### 4.4 `/Comandos` — núcleo operativo / cron

| Método | Ruta | Función | Alcance |
|--------|------|---------|---------|
| GET | `/Comandos/sintonizar_jhon_vena/` | `procesar_jhon_vena` | **Cron */5**: inserta comando recurrente `MP4000_REQUEST` |
| POST | `/Comandos/` | `GuardarComandos` | Alta comando estándar |
| POST | `/Comandos/libre/` | `GuardarComandos_libre` | Variante libre |
| POST | `/Comandos/super_libre/` | `GuardarComandos_super_libre` | Variante super libre |
| GET | `/Comandos/buscar/{imei}` | `RetrieveComandos` | Pendientes/histórico comandos |
| GET | `/Comandos/buscar/testapi/{imei}` | `RetrieveComandos_test` | Canal test |
| GET | `/Comandos/buscar/oficial/{imei}` | `RetrieveComandos_oficial` | Canal oficial |
| GET | `/Comandos/Homologar/` | `ProcesarData` | Homologación batch comandos ↔ MySQL |
| GET | `/Comandos/Supervisar_Demonio/` | `GuardarComandos_super_libre_supervisado` | Demonio con `MANUAL_RIPE(...)` |
| GET | `/Comandos/JhonVena/{imei}` | `comando_jhon_vena` | Lógica específica IMEI |
| GET | `/Comandos/Pabesca_on/` / `Pabesca_off/` | on/off Pabesca | Automatismos por cliente |
| GET | `/Comandos/Guardia_on/` / `Guardia_off/` | on/off Guardia Civil | Idem |

### 4.5 `/Recetas`

CRUD completo: `POST /`, `GET /`, `GET /{id}`, `PUT /{id}`, `DELETE /{id}` sobre recetas de maduración en Mongo.

### 4.6 `/Procesos`

| Método | Ruta | Notas |
|--------|------|-------|
| GET | `/Procesos/analisis/proceso` | Análisis de proceso |
| POST/GET/PUT/DELETE | `/`, `/{id}` | CRUD procesos |

### 4.7 `/Supervisador`

Similar a Comandos: guardar libre/super_libre, buscar test/oficial/imei, Homologar, JhonVena, Analizar.

### 4.8 `/Control`

| Método | Ruta | Alcance |
|--------|------|---------|
| POST | `/Control/` | Guardar control |
| GET | `/Control/buscar/libre/{imei}` | Controles libre |
| GET | `/Control/buscar/oficial/{imei}/{user}` | Controles oficiales |
| GET | `/Control/buscar/procesar` | Procesar control oficial |

### 4.9 `/Generador`

| Método | Ruta | Alcance |
|--------|------|---------|
| POST | `/Generador/` | Guardar datos genset |
| GET | `/Generador/{imei}` | Recuperar mes actual |

### 4.10 `/Starcool`

| Método | Ruta | Alcance |
|--------|------|---------|
| POST | `/Starcool/` | Ingestión StarCool |
| GET | `/Starcool/{imei}` | Datos mes |
| GET | `/Starcool/ultimo_estado_dispositivos/` | Resumen tabla (conexión, defrost, rangos) |
| GET | `/Starcool/buscar_datos_oficiales/{imei}` | Serie oficial por fechas |

**Orden:** `/{imei}` está **antes** de rutas estáticas de dos segmentos; `ultimo_estado_dispositivos` y `buscar_datos_oficiales` tienen más segmentos → OK. Una sola ruta estática de un segmento tras `/{imei}` sería problemática.

### 4.11 `/Maersk` — genset / cron

| Método | Ruta | Función | Alcance |
|--------|------|---------|---------|
| GET | `/Maersk/pre` | `procesar_maersk` | Preproceso / homologación Maersk |
| GET | `/Maersk/livegenerador` | `live_generador` | **Cron cada minuto**: estado live generadores |
| POST | `/Maersk/DatosGrafica/` | `procesar_grafico_datos` | Gráfica UI |
| POST | `/Maersk/DatosTabla/` | `procesar_tabla_datos` | Tabla UI |
| POST | `/Maersk/DatosGps/` | `procesar_gps_datos` | Trayectoria GPS |
| GET | `/Maersk/datos/empresa/{id}` | `empresa` | Datos empresa |
| GET | `/Maersk/datos/config/{id}` | `config` | Config gráfica genset |

### 4.12 `/Nestle`

| Método | Ruta | Alcance |
|--------|------|---------|
| GET | `/Nestle/` | `procesar_nestle` — procesamiento/homologación Nestlé |

---

## 5. Funciones por dominio (capa `funciones/`)

| Módulo | Rol principal |
|--------|----------------|
| `comando.py` | Cola de comandos Mongo, demonio Jhon Vena, Pabesca/Guardia, `ProcesarData` batch + MySQL pool |
| `control.py` | Persistencia/consulta de controles y procesamiento oficial |
| `datos.py` | Ingestión genérica IMEI, `validar_comando` vs MySQL, restos de madurador |
| `madurador.py` | Agregaciones gráfica/tabla + test integración |
| `maersk.py` | Decodificación genset (endian/hex), live, GPS, gráficas, empresa/config |
| `generador.py` | CRUD simple genset por colección mensual |
| `starcool.py` | Guardar/recuperar + resumen dispositivos + oficiales |
| `nestle.py` | Homologación Nestlé (temperaturas/fechas) |
| `receta.py` / `proceso.py` / `supervisado.py` | CRUD y flujos de supervisión |
| `notificaciones.py` | CRUD notificaciones (router no montado) |

Utilidad compartida: `bd_gene(imei)` → colección mensual con `strftime('_%m_%Y')` (dinámico).

En **Maersk** (`funciones/maersk.py`):
- `bd_gene(imei)` → `G_{imei}_{MM}_{YYYY}` (antes hardcodeado `_04_2026`; corregido a mes/año actual).
- `bd_gene_1(imei)` → `pre_1_{imei}_{MM}_{YYYY}` (misma corrección).
- `GET /Maersk/livegenerador` → `live_generador()` → `procesar_genset(imei)` usa ambas colecciones del mes vigente.

Config MySQL centralizada (parcial): `mysql_config.mysql_connection_config()`; aún hay hardcodes `localhost` en `datos.validar_comando` y tramos de `comando.py`.

---

## 6. Docker y despliegue

| Pieza | Comportamiento |
|-------|----------------|
| `Dockerfile` | Python 3.11, uvicorn `:9112`, healthcheck `/health`, `PYTHONPATH=/ztrack_api/app` |
| `docker-compose.yml` | Solo servicio **ztrack_api** en **:9112**; **Mongo + MySQL del host** (`host.docker.internal`); volumen serial `/data`; `restart: unless-stopped` |
| `docker-compose.host-network.yml` | Overlay `network_mode: host` si hace falta alcanzar DBs en LAN |
| Serial | UI `/serial` (SSE + histórico SQLite), logs de cada ruta ejecutada |
| Reinicio | Auto: watchdog DB/rutas → `os._exit(1)` + Docker relanza. Manual: `POST /admin/restart` (header `X-Restart-Token`) o botón en `/serial` |
| `.env.example` | Mongo/MySQL host, `RESTART_TOKEN`, umbrales watchdog, `SERIAL_*` |

```bash
cd ztrack_api
cp -n .env.example .env   # ajustar MONGO_DETAILS / MYSQL_*
docker compose up -d --build
# UI: http://localhost:9112/serial
# Health: http://localhost:9112/health
```

---

## 7. Fortalezas

1. **Cobertura operativa amplia**: comandos, recetas, procesos, Maersk, StarCool, Nestlé, madurador UI.
2. **Integración con cron real** documentada (`livegenerador`, `sintonizar_jhon_vena`).
3. **Dual store** Mongo histórico + MySQL live cuando hace falta homologar.
4. **Docker operativo** con DBs del host, serial, health y reinicio auto/manual (mismo patrón que industria/mysql/mongodb).
5. **`mysql_config.py`** externaliza credenciales vía env.
6. Separación routes / models / funciones por dominio.
7. Endpoints de UI (gráfica/tabla/GPS) listos para frontends de generadores y maduradores.

---

## 8. Debilidades

### Seguridad / operación

| Problema | Impacto |
|----------|---------|
| Sin autenticación | Cualquiera puede encolar comandos o leer telemetría |
| Jobs GET sin auth | Cron y abuso externo comparten superficie |
| Credenciales default / hardcode | `lpmp2018`; aún hay hardcodes `localhost` en tramos de `comando.py` / `datos` |
| CORS `*` + credentials | Laxo |
| `RESTART_TOKEN` por defecto | Cambiar en producción |

### Bugs / deuda

1. **Orden de rutas** `/Datos/validarComando/` tras `/{imei}` → inalcanzable.
2. **Handlers duplicados** con el mismo nombre (`get_notificacions`, `add_comando_2`, `supervisar`) — confuso al depurar.
3. Routers huérfanos (`usuarios`, `contenedores`, `notificaciones`).
4. Respuestas inconsistentes (string vs `ResponseModel`).
5. Código comentado / prints / textos basura en `Datos` POST.
6. Monolitos grandes (`comando.py`, `maersk.py`) difíciles de testear.
7. README genérico (copia intranet) poco alineado al servicio real.
8. Hardcodes MySQL `localhost` residuales fuera de `mysql_config` (en Docker conviene unificar).

---

## 9. Relación con el resto del monorepo

| Proyecto | Relación con `ztrack_api` |
|----------|---------------------------|
| `udp` / gateway | Ingestión UDP → suele ir a `:9020` (`ztrack_mongodb`), no a 9112 |
| `ztrack_mongodb` | Homologación masiva ThermoKing/StarCool; solapa conceptos pero otro puerto/código |
| `ztrack_mysql` | Live contenedores `:9010`; `ztrack_api` lee/escribe MySQL en jobs de comandos |
| `ztrack_industria` | Sensores suelo `:9040`; independiente |
| Cron | Depende de `:9112` para Maersk y Comandos |

---

## 10. Estructura de archivos

```
ztrack_api/
├── app/
│   ├── main.py                 # :9112
│   ├── templates/serial.html   # UI serial
│   └── server/
│       ├── app.py              # Routers + middleware serial/resilience
│       ├── database.py         # Motor Mongo + check_mongo/mysql
│       ├── serial_log.py       # SQLite del contenedor
│       ├── resilience.py       # Watchdog auto-restart
│       ├── mysql_config.py     # Env MySQL
│       ├── routes/             # + serial.py, admin.py
│       ├── funciones/
│       └── models/
├── Dockerfile / docker-compose*.yml
├── .env.example
├── requirements.txt
└── api_z.md
```

---

## 11. Variables de entorno (resumen)

| Variable | Uso |
|----------|-----|
| `MONGO_DETAILS` | URI Mongo del host (`host.docker.internal` desde Docker) |
| `BD_DETAILS` | Nombre BD Mongo |
| `MYSQL_HOST` | Host MySQL (`host.docker.internal` desde Docker) |
| `RESTART_TOKEN` | Token para `POST /admin/restart` |
| `AUTO_RESTART` | `1` = watchdog puede matar el proceso |
| `DB_FAIL_THRESHOLD` / `ROUTE_FAIL_THRESHOLD` | Umbrales de reinicio auto |
| `SERIAL_DATA_DIR` | Dir SQLite serial (default `/data`) |
| `MYSQL_USER` / `MYSQL_PASSWORD` / `MYSQL_DATABASE` | Credenciales |
| `MYSQL_ROOT_PASSWORD` | Solo contenedor MySQL Compose |

---

## 12. Flujos típicos

### Cron comandos

```
*/5 * * * *  GET /Comandos/sintonizar_jhon_vena/
  → inserta MP4000_REQUEST en D_control_{mes}
  → incrementa ids.comando_id
```

### Cron Maersk

```
* * * * *  GET /Maersk/livegenerador
  → actualiza/consulta estado live de generadores
```

### Encolar comando desde UI

```
POST /Comandos/  { imei, comando, … }
GET  /Comandos/buscar/{imei}   # dispositivo o supervisor lee cola
GET  /Comandos/Homologar/      # batch cruza con MySQL
```

### Panel genset

```
POST /Maersk/DatosGrafica|DatosTabla|DatosGps/
GET  /Maersk/datos/empresa|{config}/{id}
```

---

## 13. Recomendaciones

1. Corregir `requirements.txt` y fijar `mysql-connector-python` + `fastapi-pagination`.
2. Añadir autenticación (API key) en POST de comandos y en jobs GET sensibles.
3. Reordenar `/Datos/validarComando/` antes de `/{imei}`; limpiar hardcodes MySQL.
4. Unificar uso de `mysql_connection_config()` en todo el código.
5. Montar o eliminar routers muertos; añadir `/health` + serial + reinicio (como industria/mysql).
6. Documentar contrato de cada prefijo (OpenAPI tags ya ayudan; falta README real).
7. Evaluar si MySQL debe ser del **host** (alineado al resto) o seguir en Compose.

---

## 14. Conclusión

`ztrack_api` es la **API de operación ZTRACK en :9112**: orquesta comandos a campo, recetas/procesos, paneles Maersk/StarCool/Nestlé/madurador y jobs que el cron dispara cada minuto o cada 5 minutos. Su fortaleza es la **amplitud funcional** y el **Docker existente**; sus riesgos son la **superficie abierta sin auth**, la **deuda en dependencias/rutas**, y la **mezcla Mongo+MySQL** con credenciales aún dispersas. Es el complemento natural de `ztrack_mongodb` (ingesta/homologación) y `ztrack_mysql` (estado live de contenedores).
