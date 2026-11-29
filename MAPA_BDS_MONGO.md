# Mapa de bases Mongo — `:9112` vs `:9020`

Mongo **no** usa una sola BD del `.env` para todo. Muchas rutas eligen la BD **dentro del código**.

## Resumen ejecutivo (producción)

| Necesidad | BD real | Cómo se elige |
|-----------|---------|---------------|
| Flota StarCool `:9112` (`S_dispositivos_*`, `*_STARCOOL_OFICIAL_*`) | **`ZTRACK_API`** | Env `BD_DETAILS` / `BD_DETAILS_API` → `collection()` |
| Homologación StarCool `:9020` (lee flota/oficial) | **`ZTRACK_API`** | Hardcode `baseD = "ZTRACK_API"` |
| Homologado / gráficas madurador | **`ztrack_ja`** | Hardcode |
| Config empresas | **`config_ztrack`** | Hardcode |
| Industria sensores | **`ZTRACK_INDUSTRIA`** | Hardcode `:9020` / env `:9040` |
| Repos mensuales ingest | **`REPOSITORIO_MM_YYYY`**, `WONDERFUL_*`, `HORTIFRUIT_*` | Hardcode dinámico |

**Por eso la flota daba 0:** `:9112` miraba `integrado` / `ztrack_db` vía `.env`, mientras los datos StarCool viven en **`ZTRACK_API`**.

```bash
# Producción — .env
MONGO_DETAILS=mongodb://192.168.1.30:27017
BD_DETAILS_API=ZTRACK_API
BD_DETAILS_INDUSTRIA=ZTRACK_INDUSTRIA
```

---

## Puerto **9112** (`app/`)

Patrón principal: casi todo pasa por `collection()` → BD = **`BD_DETAILS`**.

| BD | Origen | Uso |
|----|--------|-----|
| **`BD_DETAILS`** (debe ser `ZTRACK_API` en prod) | `.env` → compose | StarCool flota/histórico, comandos, nestle, generador, maersk (colecciones `S_*`, etc.) |
| **`ztrack_ja`** | hardcode | `conexion_externa`, `test_integrador` |
| **`config_ztrack`** | hardcode | `madurador.config` |
| **`{equipo}_{M}_{YYYY}`** | dinámico | series madurador / maersk |

Colecciones StarCool (dentro de `BD_DETAILS`):

- `S_dispositivos_MM_YYYY`
- `S_{imei}_MM_YYYY`
- `{imei}_STARCOOL_OFICIAL_{año}`

---

## Puerto **9020** (`services/mongodb/`)

**No usa `BD_DETAILS` del código** (compose lo inyecta pero `database.py` lo ignora). Todo es explícito:

| BD | Archivo típico | Uso |
|----|----------------|-----|
| **`ZTRACK_API`** | `starcool_api.py`, `nestle.py` | Fuente StarCool API / oficial |
| **`ztrack_ja`** | muchos | Destino `madurador` homologado |
| **`REPOSITORIO_MM_YYYY`** | `starcool.py`, `fresmark.py`, … | Ingest crudo |
| **`WONDERFUL_MM_YYYY`** | `madurador.py` | Wonderful |
| **`HORTIFRUIT_MM_YYYY`** | `tunel.py` | Túnel |
| **`ZTRACK_INDUSTRIA`** | `industria.py` | Sensores (mismo nombre que `:9040`) |
| **`config_ztrack`** | `madurador.py` | Config |
| **`viticola`** | `madurador.py` | Vitícola |

---

## Case-sensitive (Mongo)

| Correcto en prod | Incorrecto |
|------------------|------------|
| `ZTRACK_API` | `ztrack_api`, `integrado` (si los datos no están ahí) |
| `ZTRACK_INDUSTRIA` | `ztrack_industria` |
| `ztrack_ja` | `ZTRACK_JA` |

---

## Verificación

```bash
curl -s http://127.0.0.1:9112/admin/starcool_diag
# Esperado: bd_details_configurada=ZTRACK_API, con_estado_1 > 0
```
