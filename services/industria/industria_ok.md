# Análisis `ztrack_industria`

API FastAPI orientada a **sensores industriales de suelo** (humedad, temperatura, EC, pH, NPK, power): recibe tramas por IMEI, las guarda en **MongoDB** por mes y expone consultas de estado, recientes y por rango.

Documentación operativa previa en el repo: `api_inductria.md` (typo en el nombre). Este archivo consolida alcance, rutas, fortalezas y debilidades.

---

## 1. Resumen ejecutivo

| Aspecto | Detalle |
|---------|---------|
| Stack | FastAPI 0.100, Uvicorn, Motor 3.2, Pydantic 2, `python-decouple` |
| Persistencia | **Solo MongoDB** (`MONGO_DETAILS` + `BD_DETAILS`) |
| Puerto local | **9040** (`app/main.py`) |
| Prefijo API | `/Datos` |
| Auth | Ninguna |
| Tests | `tests/test_fechas.py`, `tests/test_consultas.py` (unittest + mocks) |
| Docker | Sí — puerto **9040**, Mongo del **host**, serial + reinicio auto/manual (`DOCKER.md`) |
| Relación ecosistema | Independiente de maduradores/UDP; dominio “industria / sensores de suelo”. En `ztrack_mongodb` existe otro módulo `/industria` distinto (gráficas madurador). |

---

## 2. Alcance funcional

### Qué sí hace

1. **Ingestión** de lecturas de sensores vía `POST /Datos/`.
2. **Particionado mensual** en colecciones `D_{IMEI}_{MM}_{AAAA}`.
3. **Registro de equipos** en colección fija `dispositivos` (último estado).
4. **Consultas**:
   - listado de dispositivos conectados
   - último estado por IMEI
   - “live” (última lectura)
   - recientes (12 h o fallback 100)
   - rango de fechas con límite
   - todas las lecturas del mes actual
5. **Validación** de IMEI y fechas (`fechas.py`) con HTTP 400 claro.
6. **Índices** automáticos: `(estado, fecha_recepcion)` por colección de lecturas; `imei` único en `dispositivos`.

### Qué no hace (aunque el código/README lo sugiera)

- No usa MySQL (README habla de mysqlclient/sqlalchemy; no aplica).
- No monta routers de Comandos / Recetas / Procesos / Supervisador / Control (comentados en `app.py`).
- No es el endpoint de gráficas industria de `ztrack_mongodb` (`/industria/...`).
- `GET /Datos/validarComando/` está declarada pero **rota** (función no importada).

---

## 3. Arquitectura

```
Sensor / gateway
      │  POST /Datos/
      ▼
┌─────────────────────────────────────┐
│  FastAPI  :9040                     │
│  routes/datos.py                    │
│  funciones/datos.py + fechas.py     │
└─────────────────┬───────────────────┘
                  │ Motor async
                  ▼
            MongoDB [BD_DETAILS]
   ┌──────────────────────────────┐
   │ dispositivos                 │  ← catálogo / último estado
   │ D_{IMEI}_{MM}_{YYYY}         │  ← series mensuales
   │ D_dispositivos_{MM}_{YYYY}   │  ← registro paralelo (legacy)
   └──────────────────────────────┘
```

### Modelo de datos de lectura (`DatosSchema`)

| Campo | Tipo | Notas |
|-------|------|-------|
| `id` | str | Id de trama |
| `IMEI` | str | Equipo |
| `time` | str | Reloj del sensor |
| `humidity`, `temperature`, `EC`, `PH`, `N`, `P`, `K`, `power` | float | Sensores |
| `estado` | float opcional | Default `1`; consultas filtran `estado=1` |

Al guardar se añade `fecha_recepcion` (hora del servidor). Esa fecha define el mes de la colección y los filtros temporales (no el campo `time` del sensor).

### Colecciones

| Nombre | Rol |
|--------|-----|
| `D_{IMEI}_{mm}_{yyyy}` | Lecturas del equipo en ese mes |
| `dispositivos` | Inventario: `imei`, `ultimo_dato`, `ultimo_estado`, `fecha_alta` |
| `D_dispositivos_{mm}_{yyyy}` | Actualización/inserción adicional en `Guardar_Datos` (duplicidad / legado) |

---

## 4. Rutas

Base: `http://<host>:9040`

### Root

| Método | Ruta | Descripción |
|--------|------|-------------|
| GET | `/` | Health textual de bienvenida |
| — | `/docs`, `/redoc` | OpenAPI |

### Prefijo `/Datos`

| Método | Ruta | Función | Descripción |
|--------|------|---------|-------------|
| POST | `/Datos/` | `Guardar_Datos` | Inserta lectura + actualiza `dispositivos`. Respuesta: texto `"sin comandos pendientes"` (no el documento) |
| GET | `/Datos/dispositivos` | `listar_dispositivos` | Equipos `estado=1`, orden `ultimo_dato` DESC |
| GET | `/Datos/estado/{imei}` | `obtener_ultimo_estado` | Último estado; si falta en catálogo, reconstruye desde lecturas |
| GET | `/Datos/reciente/{imei}` | `consultar_recientes` | Ventana 12 h (tope 5000); si vacío → últimos 100 en hasta 36 meses. Extra: `criterio`, `total` |
| GET | `/Datos/rango/{imei}?desde&hasta&limite` | `consultar_rango` | Rango por `fecha_recepcion` (máx. 366 días, límite 1–2000). Extra: `desde`, `hasta`, `total`, `limite` |
| GET | `/Datos/{imei}` | `retrieve_datos` | Todas las lecturas `estado=1` del **mes actual** (sin paginar) |
| GET | `/Datos/Live/{imei}` | `retrieve_datos_unico` | Última lectura como lista de 1 elemento |
| GET | `/Datos/validarComando/` | *(rota)* | Llama `validar_comando` no importada → `NameError` si se alcanzara |

Orden de registro relevante: rutas estáticas/específicas (`dispositivos`, `estado`, `reciente`, `rango`) van antes de `/{imei}`.  
`/Datos/validarComando/` choca con `/{imei}` (`imei="validarComando"`) por ser un solo segmento → la ruta dedicada es inalcanzable.

---

## 5. Lógica de consulta (fechas)

Módulo bien encapsulado en `funciones/fechas.py`:

| Constante / regla | Valor |
|-------------------|-------|
| Ventana reciente | 12 horas |
| Fallback recientes | 100 docs |
| Tope ventana | 5000 |
| Límite rango default/máx | 2000 |
| Rango máximo | 366 días |
| Meses hacia atrás (fallback) | 36 |
| IMEI | 8–20 alfanuméricos |

Planes:

- `plan_ventana` / `plan_rango` → listas de colecciones mensuales (mes nuevo → antiguo) + filtro `estado` + `fecha_recepcion`.
- `recolectar` → lee colección a colección hasta llenar el límite.
- `parse_fecha` acepta ISO, `YYYY-MM-DD`, `YYYY/MM/DD [HH:MM:SS]`, con/sin `Z` u offset.

---

## 6. Fortalezas

1. **Dominio claro y acotado**: ingestión + consulta de sensores de suelo por IMEI.
2. **Particionado mensual** predecible y documentado (`D_IMEI_MM_YYYY`).
3. **Catálogo `dispositivos`** con último estado → dashboards “live” baratos.
4. **Validación seria** de IMEI/fechas/límites con 400 estructurado.
5. **Consultas eficientes en diseño**: solo meses del rango + índice compuesto.
6. **Tests unitarios** de fechas y consultas (mocks de Motor) — raro y valioso frente a otros módulos ZTRACK.
7. **`api_inductria.md`** describe contratos con ejemplos JSON útiles.
8. **Motor async** alineado con FastAPI.
9. CORS abierto facilita frontends (con el riesgo de seguridad habitual).

---

## 7. Debilidades

### Seguridad / operación

| Problema | Impacto |
|----------|---------|
| Sin autenticación | Cualquiera puede escribir/leer telemetría |
| CORS `*` + credentials | Configuración laxa |
| Sin Docker / healthcheck / reinicio | Operación manual; cron solo reinicia systemd |
| README desactualizado | Habla de MySQL e intranet; el servicio es Mongo puro |

### Bugs / inconsistencias

1. **`validarComando`**: ruta presente, función no importada + conflicto con `/{imei}`.
2. **Doble registro de dispositivo** en `Guardar_Datos`: colección fija `dispositivos` y además `D_dispositivos_{mes}` — lógica redundante y confusa.
3. **Respuesta POST** en texto plano (`sin comandos pendientes`) mientras el resto usa `ResponseModel` — contrato irregular.
4. **Código muerto** en `datos.py`: `data_madurador`, `config`, `retrieve_datos_e` (referencias a `client` no definido / `collection[...]` incorrecto).
5. **`conexion_externa` / `collectionTotal`** en `database.py` poco usados; `collection_names()` es API antigua de pymongo.
6. **`reload=True`** en `main.py` no ideal en producción.
7. **Typo** en doc: `api_inductria.md`.
8. Comentarios/basura en el handler POST (textos de “cerveza”, `Trama_Readout`) ensucian el código.

### Diseño

- `GET /Datos/{imei}` puede volverse pesado (mes completo sin paginación).
- Mezcla de responsabilidades: archivo `datos.py` aún arrastra lógica de madurador/gráficas no montada.
- Sin rate limiting en ingestión.
- `estado` tipado como `float` opcional (semánticamente es flag entero).

---

## 8. Mapa de archivos

```
ztrack_industria/
├── app/
│   ├── main.py                 # :9040
│   └── server/
│       ├── app.py              # FastAPI + router /Datos
│       ├── database.py         # Motor + BD_DETAILS
│       ├── routes/datos.py     # Endpoints
│       ├── funciones/
│       │   ├── datos.py        # CRUD / consultas
│       │   └── fechas.py       # Validación y planes de colección
│       └── models/datos.py     # Pydantic + ResponseModel
├── tests/
│   ├── test_fechas.py
│   └── test_consultas.py
├── api_inductria.md            # Contrato API (detalle)
├── config.json                 # Ejemplo config gráficas (legado madurador)
├── data_estructura.txt         # Campos tipo reefer (no usados aquí)
├── requirements.txt
├── Procfile
├── README.md
└── industria_ok.md             # este documento
```

---

## 9. Variables de entorno

| Variable | Uso |
|----------|-----|
| `MONGO_DETAILS` | URI Mongo, p. ej. `mongodb://localhost:27017` |
| `BD_DETAILS` | Nombre de la base (p. ej. `ztrack_industria`) |

Sin `.env.example` en el repo.

---

## 10. Flujos típicos

### Ingestión

```
POST /Datos/  { IMEI, sensores... }
  → fecha_recepcion = now()
  → insert en D_{IMEI}_{mm}_{yyyy}
  → upsert dispositivos (ultimo_estado)
  → "sin comandos pendientes"
```

### Dashboard / live

```
GET /Datos/dispositivos
GET /Datos/estado/{imei}
GET /Datos/Live/{imei}
GET /Datos/reciente/{imei}   # 12h o últimos 100
GET /Datos/rango/{imei}?desde=...&hasta=...
```

---

## 11. Relación con otros proyectos ZTRACK

| Proyecto | Relación |
|----------|----------|
| `ztrack_mongodb` | Otro servicio; su `/industria` es gráficas de maduradores, no esta API de suelo |
| `ztrack_mysql` | Estado live de contenedores; no reemplaza esta BD Mongo |
| `udp` / gateway | No enruta aquí por defecto (puerto 9040 ≠ 9020) |
| Cron (`cron_procesos.md`) | Reinicia `ztrack_industria.service` cada hora; no hay curls específicos a `:9040` en el fragmento visto |

---

## 12. Recomendaciones

1. Eliminar o reparar `validarComando`; quitar código muerto de madurador en `datos.py`.
2. Unificar respuesta POST a `ResponseModel` (o documentar el string como protocolo de dispositivo).
3. Usar solo la colección `dispositivos` (dejar de escribir `D_dispositivos_*` salvo justificación).
4. Añadir auth (API key) al menos en POST.
5. Dockerizar con Mongo del host + health/serial (alineado al resto del ecosistema).
6. Paginación en `GET /Datos/{imei}` o deprecarla a favor de `/rango` y `/reciente`.
7. Crear `.env.example` y actualizar README (quitar MySQL).
8. Renombrar `api_inductria.md` → `api_industria.md`.

---

## 13. Conclusión

`ztrack_industria` es una **API Mongo de telemetría industrial de sensores de suelo**: recepción por IMEI, almacenamiento mensual y consultas de estado/recientes/rango bien pensadas, con validación y tests. Su alcance es más limpio y pequeño que `ztrack_mongodb`, pero arrastra restos de madurador, una ruta rota, respuesta de ingestión inconsistente y falta de auth/Docker. Para producción conviene limpiar el código muerto, unificar contratos y endurecer seguridad/operación.
