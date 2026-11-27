# Análisis `ztrack_mongodb`

API FastAPI de integración ZTRACK orientada a **MongoDB** (histórico/series de telemetría) con escrituras/lecturas complementarias en **MySQL** (estado vivo de contenedores). Es el backend que suele recibir tramas ya enrutadas desde el gateway UDP (`:9020` en local).

---

## 1. Resumen ejecutivo

| Aspecto | Detalle |
|---------|---------|
| Stack | FastAPI 0.111, Uvicorn, Motor (Mongo async), SQLAlchemy 2, `mysql-connector-python`, `fastapi-pagination`, Pydantic 2, `python-decouple` |
| Rol | Ingestión + homologación + consultas de gráficas/tablas para maduradores, túneles, StarCool, Nestlé, industria, simulación |
| Puerto local | **9020** (`app/main.py`) |
| Puerto Docker | **9020** (compose sin Mongo/MySQL en contenedor; DBs del **host**) |
| Mongo | `MONGO_DETAILS` → `AsyncIOMotorClient` en `database.py` |
| MySQL | `DB_URL` (SQLAlchemy) + muchas conexiones directas `mysql.connector` (a menudo hardcodeadas a `localhost`) |
| Auth | **Ninguna** |

---

## 2. Arquitectura

```
  UDP Gateway / clientes / cron
            │  HTTP
            ▼
┌──────────────────────────────────────────────┐
│  FastAPI  app/server/app.py                  │
│  Prefijos activos:                           │
│   /maduradores  /tunel  /starcool            │
│   /simular  /starcoolapi  /nestle /industria │
└───────────────┬──────────────────────────────┘
                │
     routes  →  funciones/  (lógica de negocio)
                │
        ┌───────┴────────┐
        ▼                ▼
   MongoDB            MySQL
   (series,           (contenedores,
    control,           telemetria_id,
    madurador,         estado live)
    tunel, …)
```

Patrón típico de ingestión:

1. POST con trama CSV / payload JSON.
2. Parseo y limpieza de sensores (filtros de valores “basura” tipo `32767`, rangos térmicos).
3. `insert_one` / `insert_many` en colecciones Mongo (histórico).
4. `UPDATE` en MySQL `contenedores` (última foto).
5. A veces registro en colecciones `control` / `control_starcool`.

Homologación (GET): jobs que leen MySQL/Mongo, transforman y vuelven a persistir.

---

## 3. Routers montados vs huérfanos

### Activos (`app.py`)

| Prefijo | Router | Dominio |
|---------|--------|---------|
| `/maduradores` | `madurador.py` | Maduradores, Wonderful, Vitícola, túnel vía madurador, gráficas ZTRACK/Pollitos/Filadelfia, homologaciones por contenedor |
| `/tunel` | `tunel.py` | Hortifruit + ORM contenedor MySQL |
| `/starcool` | `starcool.py` | Homologación StarCool + Camposol USDA gráficas/tablas |
| `/simular` | `simular.py` | Simulación Ransa |
| `/starcoolapi` | `starcool_api.py` | Homologación API StarCool (incluye variante optimizada en código) |
| `/nestle` | `nestle.py` | Control Nestlé + gráfica |
| `/industria` | `industria.py` | Gráficas/tablas industria |

### No montados (código presente, sin tráfico)

| Prefijo potencial | Archivo | Notas |
|-------------------|---------|-------|
| `/usuarios` | `routes/usuarios.py` | Comentado en `app.py` |
| `/contenedores` | `routes/contenedores.py` | No incluido (lógica similar a `ztrack_mysql`) |
| `/notificaciones` | `routes/notificaciones.py` | CRUD Mongo; `collection()` en `database.py` está comentada → **roto** si se montara |

---

## 4. Catálogo de rutas activas

Base local: `http://<host>:9020`  
Base Docker documentada: `http://<host>:8033`

### 4.1 Root

| Método | Ruta | Descripción |
|--------|------|-------------|
| GET | `/` | Welcome ZTRACK MongoDB |
| — | `/docs`, `/redoc` | OpenAPI (FastAPI) |

### 4.2 `/maduradores` — núcleo de negocio

| Método | Ruta | Función | Descripción |
|--------|------|---------|-------------|
| POST | `/maduradores/viticola/` | `proceso_viticola` | Ingestión madurador Vitícola |
| POST | `/maduradores/Wonderful/` | `data_wonderful` | Ingestión Wonderful (respuesta directa, no siempre `ResponseModel`) |
| POST | `/maduradores/Tunel/` | `data_tunel` | Ingestión túnel vía módulo madurador |
| POST | `/maduradores/TablaZtrack/` | `tabla_ztrack_ja` | Tabla datos ZTRACK |
| POST | `/maduradores/DatosZtrack/` | `data_ztrack_ja` | Serie/datos ZTRACK |
| POST | `/maduradores/DatosGraficaTabla/` | `data_madurador` | Gráfica + tabla madurador |
| POST | `/maduradores/DatosGraficaTablaF/` | `data_madurador_filadelfia` | Variante Filadelfia |
| POST | `/maduradores/DatosTablaF/` | `data_madurador_tabla` | Tabla Filadelfia |
| POST | `/maduradores/DatosPollitos/` | `data_pollito` | Serie “pollitos” |
| POST | `/maduradores/DatosPollitosTabla/` | `data_pollito_tabla` | Tabla pollitos |
| POST | `/maduradores/ProcesarWonderful/` | `homologar_datos_wonderful` | Procesamiento/homologación Wonderful por solicitud |
| GET | `/maduradores/` | `obtener_madurador` | Listado/paginación madurador (firma Page inconsistente con `ResponseModel`) |
| GET | `/maduradores/homologar` | `homologar_tunel_2` | Homologación túnel genérica |
| GET | `/maduradores/zgru1090804` | `homologar_wonderful_zgru1090804_2` | Homologación contenedor fijo |
| GET | `/maduradores/zgru2009227` | `homologar_wonderful_zgru2009227_2` | Idem |
| GET | `/maduradores/zgru2008220` | `homologar_wonderful_zgru2008220_2` | Idem |
| GET | `/maduradores/zgru2232647` | `homologar_wonderful_zgru2232647_2` | Idem |
| GET | `/maduradores/starcool_ZGRU1092515` | `starcool_ZGRU1092515` | Homologación StarCool contenedor fijo |

**Relación con UDP Gateway:** el gateway legacy/`udp` apunta a rutas como  
`/maduradores/Wonderful/`, `/maduradores/viticola/`, `/maduradores/Tunel/` en `:9020`.

### 4.3 `/tunel`

| Método | Ruta | Función | Descripción |
|--------|------|---------|-------------|
| POST | `/tunel/Hortifruit/` | `data_hortifruit` | Ingestión túnel Hortifruit |
| GET | `/tunel/HortifruitA/123321` | `homologar_hortifruit_123321` | Homologación; además hace `requests.get` a `http://localhost:9020/tunel/users/471` |
| GET | `/tunel/users/{user_id}` | `get_user` (SQLAlchemy) | Lee contenedor MySQL por id ORM |

Al importar el router: `Base.metadata.create_all(bind=engine)` — crea tablas ORM al arrancar.

### 4.4 `/starcool`

| Método | Ruta | Función | Descripción |
|--------|------|---------|-------------|
| GET | `/starcool/homologar_starcool01` | `homologar_starcool01` | Homologación StarCool v01 |
| GET | `/starcool/starcool_general` | `homologar_starcool_general` | Homologación general |
| GET | `/starcool/camposol` | `camposol_datos` | Datos Camposol |
| POST | `/starcool/camposol_grafica/` | `data_usda` | Gráfica USDA Camposol |
| POST | `/starcool/camposol_grafica_validar/` | `data_usda_validar` | Validación gráfica |
| POST | `/starcool/camposol_tabla_validar/` | `data_tabla_validar` | Validación tabla |

### 4.5 `/starcoolapi`

| Método | Ruta | Función | Descripción |
|--------|------|---------|-------------|
| GET | `/starcoolapi/homologar_api_starcool` | `homologar_api_starcool_general` | Homologación vía API StarCool (existe también `procesar_starcool_optimizado` con pool/batch, no usado por defecto en la ruta) |

### 4.6 `/simular`

| Método | Ruta | Función | Descripción |
|--------|------|---------|-------------|
| GET | `/simular/simular_ransa` | `homologar_simular_ransa` | Simulación / homologación Ransa → escribe en `madurador` |

### 4.7 `/nestle`

| Método | Ruta | Función | Descripción |
|--------|------|---------|-------------|
| GET | `/nestle/control_nestle` | `proceso_control_nestle` | Control Nestlé |
| POST | `/nestle/grafica_nestle/` | `pedir_grafica` | Datos para gráfica |

### 4.8 `/industria`

| Método | Ruta | Función | Descripción |
|--------|------|---------|-------------|
| GET | `/industria/industria` | `data_industria_grafica()` | Llama gráfica **sin body** (riesgo de firma incompatible) |
| POST | `/industria/industria_grafica/` | `data_industria_grafica(payload)` | Gráfica con filtros |
| POST | `/industria/industria_tabla/` | `data_industria_tabla` | Tabla industria |

---

## 5. Funcionalidades por dominio

### 5.1 Ingestión de telemetría

- Recibe tramas de maduradores (Wonderful, Vitícola), túneles (Hortifruit / Tunel) y flujos StarCool.
- Limpia valores inválidos de sensores (`datosDepurar`, rangos -40…240, etc.).
- Persiste histórico en Mongo (`madurador`, `tunel`, colecciones por IMEI/periodo).
- Actualiza estado live en MySQL `contenedores`.

### 5.2 Homologación / jobs

- Endpoints GET disparan procesos batch (por cliente o por contenedor `ZGRU…`).
- Cruzan MySQL (telemetrías, contenedores) con colecciones Mongo de control.
- StarCool incluye decodificación hex/binaria de tramas (`Get_Number_starcool`, etc.).

### 5.3 Consultas UI (gráficas / tablas)

- Madurador, Filadelfia, Pollitos, ZTRACK, Camposol USDA, Nestlé, Industria.
- Entrada tipada con schemas Pydantic (`SolicitudMaduradorSchema`, `SolicitudCamposolSchema`, …).
- Respuesta estándar `ResponseModel(data, message)` en la mayoría.

### 5.4 Dual store Mongo + MySQL

- Mongo: series temporales y control de procesamiento.
- MySQL: catálogo/estado actual (SQLAlchemy en túnel + connectors crudos en el resto).
- `database.py` expone Motor client + engine SQLAlchemy.

### 5.5 Docker

- Compose levanta **app + Mongo + MySQL** en contenedores (puerto app **8033**).
- Contrasta con `ztrack_mysql`, donde MySQL es del host: aquí el README asume DBs en Docker.
- `main.py` local sigue en **9020** → divergencia operativa.

### 5.6 Scripts / satélites (fuera de la API)

| Archivo | Rol aparente |
|---------|----------------|
| `programado.py` | Append a `programado.txt` (cron/log simple) |
| `procesar_atmos.py`, `atmos.json`, `resultado.json` | Procesamiento Atmos / utilidades |
| `numpy.py`, `test_one.py`, `config.json` | Experimentos / tests sueltos |
| `funciones/jajaja.py`, `madurador_original.py` | Código muerto / backup |
| CSV en `funciones/data/` | Datos de prueba por contenedor |

---

## 6. Fortalezas

1. **Cobertura de negocio amplia**: maduradores, Wonderful, Vitícola, Hortifruit, StarCool, Camposol, Nestlé, industria, simulación.
2. **FastAPI + Motor**: rutas async naturales para Mongo.
3. **Separación routes / models / funciones** (aunque las funciones están sobrecargadas).
4. **Schemas Pydantic** en ingestión y consultas UI.
5. **Histórico + live**: Mongo para series, MySQL para estado actual — útil para dashboards y telemetría.
6. **Limpieza de sensores**: filtros de outliers conocidos de controladores ThermoKing/StarCool.
7. **Paginación** integrada (`fastapi-pagination`).
8. **Variante StarCool optimizada** (`procesar_starcool_optimizado`): pool MySQL, semáforo, `insert_many`, batch update — muestra dirección correcta de escalado.
9. **Docker Compose** listo para entorno autocontenido.
10. **Alineación con gateway UDP**: rutas `/maduradores/*` y `/tunel/Hortifruit/` son el destino natural del enrutador UDP.

---

## 7. Debilidades

### 7.1 Seguridad (críticas)

| Problema | Dónde | Impacto |
|----------|-------|---------|
| API sin autenticación | Toda la app | Cualquiera puede escribir telemetría / disparar homologaciones costosas |
| Credenciales hardcodeadas | `madurador.py`, `starcool*.py`, `nestle.py`, `simular.py`, … | Password MySQL en código fuente |
| Defaults sensibles | `base_mysql.py`, `.env.example` | Credenciales reales de ejemplo en repo |
| CORS `*` + credentials | `app.py` | Configuración insegura / inválida en browsers |
| Jobs GET sin control | `/maduradores/zgru…`, `/starcool/...` | DoS o abuso de CPU/DB con un simple GET |

### 7.2 Conexión a datos (operación)

1. **`mysql.connector.connect(...)` a nivel de módulo** en varios archivos: conexión global al importar; no es pool seguro; falla si MySQL no está en `localhost` (rompe en Docker salvo que se reescriba el host).
2. **`base_mysql.py`**: una sola conexión global compartida (mismo antipatrón que se corrigió en `ztrack_mysql`).
3. **Inconsistencia de config**: parte usa `decouple`/`DB_URL`; la mayor parte ignora env y usa `localhost` + user fijo.
4. **Puerto dual 9020 vs 8033**: clientes UDP/docs pueden apuntar al puerto equivocado.
5. **Self-call HTTP** en `/tunel/HortifruitA/123321` a `localhost:9020` — frágil dentro de Docker (debería ser llamada interna/ORM).

### 7.3 Diseño / mantenibilidad

1. **`madurador.py` ~2500+ líneas** — monolito difícil de testear.
2. **Copy-paste masivo** entre `starcool.py`, `starcool_api.py`, `nestle.py`, `simular.py` (decodificadores hex repetidos).
3. **Endpoints por contenedor hardcodeados** (`zgru1090804`, …) en lugar de `/homologar/{nombre}`.
4. **Código muerto**: routers no montados, `jajaja.py`, `madurador_original.py`, `collection()` comentada.
5. **Respuestas inconsistentes**: a veces `ResponseModel`, a veces dict crudo (`Wonderful`, `viticola`).
6. **Nombres engañosos**: handlers llamados `add_notificacion_data` / `camposol` en industria; tags “notificacion” en rutas de telemetría.
7. **Firma Page vs ResponseModel** en `GET /maduradores/`.
8. **`create_all` en import** del router túnel — side effect de arranque.
9. **Sin healthcheck / reinicio / resiliencia** comparable a lo hecho en `ztrack_mysql` Docker.
10. **Sin tests automatizados** serios; scripts sueltos en la raíz.

### 7.4 Bugs / riesgos puntuales

- `GET /industria/industria` llama `data_industria_grafica()` sin argumentos mientras el POST sí envía schema → posible `TypeError`.
- Homologación Hortifruit depende de un GET externo que puede fallar silenciosamente (solo `print`).
- `echo=True` en SQLAlchemy → ruido y posible fuga de datos en logs.
- Motor 3.4 + FastAPI 0.111 OK, pero mezclar sync MySQL blocking dentro de `async def` sin `to_thread` bloquea el event loop (salvo caminos que ya usan hilos/pools).

---

## 8. Estructura de archivos relevante

```
ztrack_mongodb/
├── app/
│   ├── main.py                 # :9020 local
│   └── server/
│       ├── app.py              # Routers activos
│       ├── database.py         # Motor + SQLAlchemy
│       ├── routes/             # madurador, tunel, starcool, …
│       ├── funciones/          # Lógica (madurador monolítico, starcool_api, …)
│       ├── models/             # Pydantic
│       ├── models_orm/         # SQLAlchemy Contenedores
│       ├── schemas_orm/
│       └── generico/           # base_mysql (conexión global)
├── Dockerfile                  # :8033
├── docker-compose.yml          # app + mongo + mysql
├── .env.example
├── requirements.txt
├── programado.py / procesar_atmos.py / …
└── mongo_ok.md                 # este documento
```

---

## 9. Dependencias (`requirements.txt`)

| Paquete | Uso |
|---------|-----|
| `fastapi`, `uvicorn` | API HTTP |
| `motor` | MongoDB async |
| `sqlalchemy` | ORM MySQL (túnel/users) |
| `mysql-connector-python` | Conexiones MySQL directas (mayoría del código) |
| `pydantic` | Schemas |
| `python-decouple` | Env |
| `fastapi-pagination` | Paginación |

No aparece `requests` en `requirements.txt`, pero **sí se importa** en `routes/tunel.py` → riesgo de fallo en imagen Docker limpia.

---

## 10. Flujos típicos

### Ingestión Wonderful (desde UDP)

```
Dispositivo → UDP :5050 → Gateway → POST :9020/maduradores/Wonderful/
                                      → parse CSV
                                      → Mongo madurador
                                      → MySQL contenedores UPDATE
                                      → respuesta al gateway
```

### Homologación StarCool

```
GET /starcoolapi/homologar_api_starcool
  → lee dispositivos / tramas en Mongo
  → decodifica payload StarCool
  → inserta en madurador (+ opcional colección por IMEI)
  → actualiza MySQL live
```

### Dashboard Camposol

```
POST /starcool/camposol_grafica/  { filtros }
  → agrega series USDA desde Mongo/MySQL
  → ResponseModel para UI
```

---

## 11. Recomendaciones prioritarias

1. **Externalizar todas** las credenciales MySQL a env; eliminar hardcodes; usar un pool único (como en `ztrack_mysql`).
2. No abrir conexión MySQL en import; crear lazy + `asyncio.to_thread` o pool async-friendly.
3. Unificar puerto (**9020** o **8033**) entre local, Docker y clientes UDP.
4. Añadir autenticación (API key/JWT) al menos en POST de ingestión y GET de homologación.
5. Parametrizar homologaciones: `/maduradores/homologar/{contenedor}` en lugar de una ruta por ZGRU.
6. Extraer decodificadores StarCool a un módulo compartido; activar el camino `procesar_starcool_optimizado` tras pruebas.
7. Limpiar routers muertos o montarlos conscientemente; añadir `requests` a requirements o quitar el self-HTTP.
8. Healthcheck + política de reinicio (Docker) alineada con el MySQL/Mongo reales del entorno.
9. Sacar secretos de `.env.example`; rotar passwords expuestos.
10. Tests mínimos de ingestión Wonderful/Hortifruit y de una homologación StarCool.

---

## 12. Conclusión

`ztrack_mongodb` es el **hub de telemetría histórica y homologación** del ecosistema ZTRACK: recibe tramas (especialmente desde el gateway UDP), las normaliza, las guarda en Mongo y refleja el estado actual en MySQL, además de exponer consultas para gráficas por cliente (Wonderful, Camposol, Nestlé, industria, etc.).

Sus fortalezas son la **cobertura funcional** y el encaje con el flujo UDP→API. Sus debilidades centrales son **seguridad abierta**, **credenciales y conexiones MySQL hardcodeadas**, **monolitos/duplicación**, y la **divergencia de puertos/Docker** que complica operar el mismo código en local y contenedor. Ordenar configuración, pool MySQL y auth debería ser el primer paso antes de seguir añadiendo rutas por contenedor.
