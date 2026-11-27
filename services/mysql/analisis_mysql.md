# Análisis `ztrack_mysql`

API FastAPI orientada a MySQL para el ecosistema ZTRACK: usuarios, contenedores/telemetría y (legado) notificaciones. Puerto local por defecto **9010**.

---

## 1. Resumen ejecutivo

| Aspecto | Detalle |
|---------|---------|
| Stack | FastAPI 0.100 + Uvicorn, MySQLdb (`mysqlclient`), DBUtils `PooledDB`, Pydantic 2, `python-decouple` |
| Rol | Backend de lectura/escritura sobre BD MySQL `zgroupztrack` (usuarios + contenedores en vivo) |
| Entrada | `app/main.py` → `uvicorn.run("server.app:app", host=0.0.0.0, port=9010, reload=True)` |
| Deploy | Docker Compose (`DOCKER.md`) puerto **9010**; MySQL en el **host**, no en el contenedor. `Procfile` legado Heroku |
| Módulos activos | `/usuarios`, `/contenedores` |
| Módulo huérfano | `routes/notificaciones.py` + funciones Mongo (**no montado** en `app.py`) |
| Config | Variables `.env`: `HOST`, `USER_DB`, `PASS_DB`, `DB` (pool MySQL) |

---

## 2. Arquitectura

```
Cliente (web / otro servicio ZTRACK)
        │  HTTP
        ▼
┌───────────────────────────────────┐
│  FastAPI  (app/server/app.py)     │
│  CORS *                           │
│  /usuarios  /contenedores         │
└───────────────┬───────────────────┘
                │
        routes → funciones (CRUD)
                │
                ▼
┌───────────────────────────────────┐
│  database.py                      │
│  PooledDB(MySQLdb) max=32         │
│  get_connection() context manager │
└───────────────┬───────────────────┘
                │
                ▼
         MySQL zgroupztrack
         (usuarios, usuario_empresa,
          contenedores, …)
```

Patrón por dominio:

1. **routes/** — endpoints HTTP + `ResponseModel` / `ErrorResponseModel`
2. **models/** — esquemas Pydantic
3. **funciones/** — SQL síncrono envuelto con `asyncio.to_thread(...)` para no bloquear el event loop

---

## 3. Funcionamiento por módulo

### 3.1 Bootstrap (`app.py` / `main.py`)

- Crea app FastAPI con título *Integracion ZTRACK MYSQL*.
- CORS abierto: `allow_origins=["*"]`, methods/headers `*`, `allow_credentials=True`.
- Registra routers:
  - `UsuariosRouter` → prefijo `/usuarios`
  - `ContenedoresRouter` → prefijo `/contenedores`
- **No** incluye el router de notificaciones.
- Root `GET /` → mensaje de bienvenida.

### 3.2 Conexión MySQL (`database.py`)

- Lee credenciales con `decouple.config`.
- Pool `PooledDB`: hasta 32 conexiones, `blocking=True`, charset `utf8mb4`.
- `get_connection()` entrega una conexión del pool y la devuelve con `close()` al salir del `with`.

Fortaleza clara frente a una conexión global compartida (comentada en el propio archivo).

### 3.3 Usuarios (`/usuarios`)

| Método | Ruta | Función | Comportamiento |
|--------|------|---------|----------------|
| GET | `/usuarios/` | `retrieve_usuarios` | `SELECT * FROM usuarios` |
| GET | `/usuarios/{user}` | `retrieve_usuario` | Usuario + `empresa_id` vía `usuario_empresa`; si no hay join, solo `usuarios` |
| POST | `/usuarios/` | `add_usuario` | Inserta `usuario, apellidos, nombres, password` |
| GET | `/usuarios/extraerPass/{user}` | `extraer_pass` | Devuelve el campo `password` del usuario |

Detalles:

- Consultas de usuario usan parámetros `%s` (bien).
- Alta no setea `estado`, `permiso`, `correo` (quedan defaults de BD).
- El modelo exige `id` en el body de alta, pero el INSERT no lo usa (inconsistencia de contrato).

### 3.4 Contenedores / telemetría (`/contenedores`)

Es el núcleo de negocio: estado en vivo de contenedores refrigerados / maduradores.

| Método | Ruta | Función | Comportamiento |
|--------|------|---------|----------------|
| GET | `/contenedores/` | `retrieve_contenedores` | Todos con `nombre_contenedor IS NOT NULL` |
| GET | `/ListaContenedores/{id}` | `lista_contenedores` | Si `id != 1`, filtra por `empresa_id` del usuario; `id==1` = ver todo |
| GET | `/ListaDispositivoEmpresa/{id}` | `lista_contenedores_empresa` | Activos (`estado=1`); `id==1` sin filtro de empresa |
| GET | `/ListaDispositivoEmpresa2xl/{id}?gmt=-5` | `lista_contenedores_empresa_2xl` | Igual + ajuste GMT de `ultima_fecha` y horas servidor/cliente |
| GET | `/ExtraerDatos/{id}` | `lista_contenedores_data` | Solo `telemetria_id`, `ultima_fecha` |
| GET | `/ContenedorData/{id}` | `contenedor_data` | Por `nombre_contenedor` (string) |
| GET | `/DatoTelemetria/{id}` | `contenedor_telemetria` | Por `telemetria_id` |
| GET | `/validar_telemetria/{id}` | `validar_telemetria` | ¿Existe contenedor con ese `telemetria_id`? |
| POST | `/actualizar_data` | `actualizar_data` | UPDATE masivo de sensores/estado por `telemetria_id` |
| POST | `/VerificarLive/` | `validar_live` | Compara fechas del cliente vs BD; devuelve registros desactualizados |

#### Flujo `actualizar_data`

1. Recibe `contenedor_base` (temperaturas, humedad, CO₂/O₂, etileno, potencia, IMEI, etc.).
2. Fuerza `stateProcess = None`.
3. `UPDATE contenedores SET … WHERE estado=1 AND telemetria_id=?`.
4. Mapea campos de telemetría (incluye `defrost_prueba` ← `inyeccion_pwm`, `ripener_prueba` ← `inyeccion_hora`).

Uso típico: otro servicio (p. ej. gateway UDP / ingestión) empuja la última trama al “estado actual” del contenedor en MySQL.

#### Flujo `VerificarLive`

1. Cliente envía lista `{ telemetria_id, ultima_fecha }`.
2. Por cada ítem consulta el registro en BD.
3. Si la fecha difiere, lo agrega al array de respuesta (payload “live” para refrescar UI).

#### Flujo GMT (`…2xl`)

- Base asumida servidor GMT-5.
- Si `gmt != "-5"`, suma `int(gmt)+5` horas a cada `ultima_fecha` y a la hora cliente reportada.

### 3.5 Notificaciones (legado Mongo — inactivo)

- Código en `routes/notificaciones.py` + `funciones/notificaciones.py` + `models/notificaciones.py`.
- CRUD sobre colección Mongo `notificaciones` (asunto, OT, solicitud, perfil, estado).
- **No está registrado** en `app.py` → no hay endpoints públicos.
- `funciones/notificaciones.py` importa `collection` desde `database1`, pero `database1.py` solo define SQLAlchemy `engine`/`SessionLocal`/`Base` y **no exporta `collection`** → módulo roto si se intentara montar.
- `database1.py` es remanente (SQLAlchemy + `DB_URL`); no lo usa el camino MySQL activo.

### 3.6 Esquema SQL incluido

`zgroupztrack_usuarios.sql` dump parcial de la tabla `usuarios` (estructura + datos de clientes ZTRACK). Relaciona con `usuario_empresa` y `contenedores` en código, pero esas tablas **no** están en el dump del repo.

---

## 4. Mapa de endpoints activos

```
GET  /                              Welcome
GET  /usuarios/                     Listar usuarios
GET  /usuarios/{user}               Usuario (+ empresa)
POST /usuarios/                     Crear usuario
GET  /usuarios/extraerPass/{user}   Extraer password   ⚠ orden de ruta

GET  /contenedores/
GET  /contenedores/ListaContenedores/{id}
GET  /contenedores/ListaDispositivoEmpresa/{id}
GET  /contenedores/ListaDispositivoEmpresa2xl/{id}?gmt=-5
GET  /contenedores/ExtraerDatos/{id}
GET  /contenedores/ContenedorData/{id}
GET  /contenedores/DatoTelemetria/{id}
GET  /contenedores/validar_telemetria/{id}
POST /contenedores/actualizar_data
POST /contenedores/VerificarLive/
```

Docs interactivas: `/docs` (Swagger) y `/redoc` vía FastAPI.

---

## 5. Fortalezas

1. **Pool de conexiones MySQL** (`PooledDB`) — apto para concurrencia; evita conexión global insegura.
2. **`asyncio.to_thread`** — las queries síncronas no congelan el event loop de FastAPI.
3. **Separación routes / models / funciones** — legible y extensible por dominio.
4. **Consultas parametrizadas en usuarios** — buen patrón anti-inyección donde se aplica.
5. **API de telemetría en vivo** — `actualizar_data` + `VerificarLive` cubren push y pull diferencial para dashboards.
6. **Soporte multi-empresa** — filtro por `empresa_id` / `usuario_empresa`; super-vista con `id==1`.
7. **Ajuste GMT** en endpoint `2xl` — útil para clientes en distintas zonas.
8. **Contrato Pydantic** en varios bodies — validación básica de tipos en entrada.
9. **CORS habilitado** — facilita consumo desde frontends.
10. **Procfile** — despliegue tipo Heroku/Railway listo.

---

## 6. Debilidades

### 6.1 Seguridad (críticas)

| Problema | Dónde | Impacto |
|----------|-------|---------|
| **Sin autenticación ni API keys** | Toda la API | Cualquiera con red puede leer/escribir usuarios y telemetría |
| **Endpoint que expone passwords** | `GET /usuarios/extraerPass/{user}` | Filtración de hashes/credenciales |
| **SQL por concatenación** | `lista_contenedores*`, `contenedor_data`, `contenedor_telemetria`, `validar_live` | Riesgo de **SQL injection** |
| **`id==1` = superusuario** | Listados por empresa | Escalada trivial sin auth (pedir id=1) |
| **CORS `*` + credentials** | `app.py` | Configuración inválida/peligrosa en navegadores |
| **Dump SQL con hashes reales** | `zgroupztrack_usuarios.sql` | Credenciales de clientes en el repositorio |
| **Alta de usuario sin hash forzado** | `add_usuario` | Puede persistir passwords en texto plano si el cliente no hashea |

### 6.2 Bugs / inconsistencias

1. **Orden de rutas usuarios**: `GET /{user}` se registra **antes** de `GET /extraerPass/{user}`. Una petición a `/usuarios/extraerPass/admin` puede interpretarse como `user="extraerPass"` y nunca llegar a `extraer_pass`.
2. **`stateProcess` siempre `None`** en `actualizar_data` — se pierde el valor enviado.
3. **Mapeo dudoso**: `evaporator_speed` recibe `inyeccion_hora` (posible copy-paste erróneo).
4. **Modelo `contenedor_base`**: `cargo_2_temp` duplicado; ejemplo JSON no corresponde a los campos del schema.
5. **`UsuariosSchema` exige `id`** en POST, pero el INSERT no lo usa.
6. **`validar_live`**: si `fetchone()` es `None`, acceso a `dataz["ultima_fecha"]` lanza excepción.
7. **`gmt`**: `int(gmt)` falla si llega valor no numérico (`+0`, vacío, etc.).
8. **Notificaciones**: imports rotos (`collection`) y router no montado — código muerto confuso.
9. **`database1.py`**: `DB_URL = DB_URL = …` y dependencia `dotenv`/`sqlalchemy` no listadas claramente como camino activo en `requirements.txt`.
10. **README desactualizado**: habla de FastAPI–MongoDB y `MONGO_DETAILS`; el servicio real es MySQL.

### 6.3 Calidad / operación

- `print()` de debug en queries de producción.
- `commit()` innecesario tras `SELECT`.
- Sin tests, sin logging estructurado, sin healthcheck dedicado.
- Respuestas inconsistentes: a veces `ResponseModel`, a veces `0` / lista cruda (`validar_telemetria`, `actualizar_data`).
- Tipado incorrecto en firmas (`-> dict` cuando puede ser `list`/`None`).
- Nombres de variables genéricos (`notificacion` para contenedores/usuarios) dificultan lectura.
- Dependencias: README pide `sqlalchemy`/`pymysql`/`dotenv`; `requirements.txt` usa `mysqlclient` + `DBUtils` + `python-decouple` (divergencia).
- `reload=True` en `main.py` no es ideal en producción.

---

## 7. Flujo de datos típico (telemetría)

```
Dispositivo / UDP Gateway / otro ingest
        │
        │  POST /contenedores/actualizar_data
        ▼
  UPDATE contenedores (última foto de sensores)
        │
        │  UI / cliente
        │  GET ListaDispositivoEmpresa…  ó  POST VerificarLive
        ▼
  Dashboard muestra estado / solo deltas
```

Usuarios y empresas:

```
GET /usuarios/{user}  →  usuario + empresa_id
GET /contenedores/ListaContenedores/{usuario_id}
        → si usuario_id≠1: filtra contenedores de su empresa
```

---

## 8. Dependencias (`requirements.txt`)

| Paquete | Uso |
|---------|-----|
| `fastapi==0.100.0` | Framework HTTP |
| `uvicorn==0.22.0` | Servidor ASGI |
| `motor==3.2.0` | Cliente async Mongo (legado; no usado en app activa) |
| `pydantic[email]==2.0.3` | Validación |
| `python-decouple==3.8` | `.env` MySQL |
| `DBUtils>=3.0.0` | Pool |
| `mysqlclient>=2.1.0` | Driver MySQL |

`motor` queda como dependencia huérfana del diseño Mongo original.

---

## 9. Estructura de archivos

```
ztrack_mysql/
├── app/
│   ├── main.py                 # Arranque local :9010
│   └── server/
│       ├── app.py              # FastAPI + routers activos
│       ├── database.py         # Pool MySQL (activo)
│       ├── database1.py        # SQLAlchemy legado (inactivo)
│       ├── routes/
│       │   ├── usuarios.py
│       │   ├── contenedores.py
│       │   └── notificaciones.py   # no montado
│       ├── funciones/
│       │   ├── usuarios.py
│       │   ├── contenedores.py
│       │   └── notificaciones.py   # Mongo roto
│       └── models/
│           ├── usuarios.py
│           ├── contenedores.py
│           └── notificaciones.py
├── zgroupztrack_usuarios.sql
├── requirements.txt
├── Procfile
├── README.md
└── analisis_mysql.md           # este documento
```

---

## 10. Recomendaciones prioritarias

1. Añadir autenticación (JWT/API key) y quitar o proteger `extraerPass`.
2. Parametrizar **todas** las queries SQL; eliminar concatenación de `id`/`nombre`.
3. Reordenar rutas: declarar `/extraerPass/{user}` **antes** de `/{user}` (o eliminarla).
4. No tratar `id==1` como magia de admin; usar roles/permisos reales.
5. Montar o borrar el módulo notificaciones; limpiar `motor` / `database1` si MySQL es el único camino.
6. Corregir mapeo `actualizar_data` (`stateProcess`, `evaporator_speed`) y alinear el schema Pydantic.
7. Sacar datos sensibles del SQL dump del repo; rotar credenciales expuestas.
8. Unificar respuestas (`ResponseModel`), logging y healthcheck; actualizar README a MySQL real.
9. Ajustar CORS a orígenes conocidos; no usar `*` con credentials.

---

## 11. Conclusión

`ztrack_mysql` es una **API de integración FastAPI↔MySQL** enfocada en **usuarios multi-empresa** y el **estado actual de contenedores/telemetría** (lectura filtrada, actualización desde ingestión y verificación live para UI). Su diseño con pool + `to_thread` es sólido para carga concurrente moderada.

Las mayores brechas son de **seguridad** (API abierta, SQL dinámico, exposición de passwords, dump con hashes) y de **higiene de código** (módulo Mongo roto/no montado, bugs de rutas y mapeos, documentación desfasada). Para producción estable conviene cerrar auth, parametrizar SQL y depurar el camino de telemetría antes de ampliar funcionalidades.
