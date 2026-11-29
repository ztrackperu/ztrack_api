"""Health, estado del watchdog y reinicio manual."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Header, HTTPException
from decouple import config
from pymongo import MongoClient

from server.database import (
    BD_DETAILS,
    MONGO_DETAILS,
    MONGO_TIMEOUT_MS,
    MYSQL_DATABASE,
    MYSQL_HOST,
    check_mongo,
    check_mysql,
)
from server.resilience import controller

router = APIRouter()

RESTART_TOKEN = config("RESTART_TOKEN", default="Proyecto2026!")


def _redact_mongo(uri: str) -> str:
    if "@" not in uri:
        return uri
    try:
        scheme, rest = uri.split("://", 1)
        _, hostpart = rest.rsplit("@", 1)
        return f"{scheme}://***@{hostpart}"
    except Exception:
        return "***"


@router.get("/health", tags=["admin"])
async def health():
    mongo_ok, mongo_msg = check_mongo()
    mysql_ok, mysql_msg = check_mysql()
    # Liveness Docker: Mongo crítico. MySQL puede ir degradado sin tumbar health.
    payload = {
        "status": "ok" if mongo_ok else "degraded",
        "mongo": {"ok": mongo_ok, "detail": mongo_msg, "database": BD_DETAILS},
        "mysql": {"ok": mysql_ok, "detail": mysql_msg, "database": MYSQL_DATABASE},
        "detail": "ok" if mongo_ok else mongo_msg,
        "port": 9112,
    }
    if mongo_ok:
        controller.mark_db_ok()
        return payload
    controller.mark_db_fail(mongo_msg)
    raise HTTPException(status_code=503, detail=payload)


@router.get("/admin/status", tags=["admin"])
async def admin_status():
    mongo_ok, mongo_msg = check_mongo()
    mysql_ok, mysql_msg = check_mysql()
    return {
        "mongo": {
            "ok": mongo_ok,
            "detail": mongo_msg,
            "uri_host": MONGO_DETAILS.split("@")[-1]
            if "@" in MONGO_DETAILS
            else MONGO_DETAILS,
            "database": BD_DETAILS,
        },
        "mysql": {
            "ok": mysql_ok,
            "detail": mysql_msg,
            "host": MYSQL_HOST,
            "database": MYSQL_DATABASE,
        },
        "resilience": controller.status(),
    }


@router.get("/admin/starcool_diag", tags=["admin"])
async def starcool_diag():
    """
    Por qué la flota puede devolver 0 dispositivos:
    lee BD_DETAILS + colección S_dispositivos_MM_YYYY y busca la misma
    colección en otras bases del mongod (sin modificar datos).
    """
    coll_name = "S_dispositivos" + datetime.now().strftime("_%m_%Y")
    out = {
        "mongo_uri": _redact_mongo(MONGO_DETAILS),
        "bd_details_configurada": BD_DETAILS,
        "coleccion_esperada": coll_name,
        "filtro_flota": {"estado": 1},
        "en_bd_actual": {},
        "otras_bd_con_coleccion": [],
        "hint": None,
    }
    try:
        client = MongoClient(MONGO_DETAILS, serverSelectionTimeoutMS=MONGO_TIMEOUT_MS)
        try:
            client.admin.command("ping")
            db = client[BD_DETAILS]
            cols = db.list_collection_names()
            total = db[coll_name].count_documents({}) if coll_name in cols else 0
            activos = (
                db[coll_name].count_documents({"estado": 1}) if coll_name in cols else 0
            )
            sample = []
            if activos:
                sample = list(
                    db[coll_name]
                    .find({"estado": 1}, {"_id": 0, "imei": 1, "estado": 1})
                    .limit(3)
                )
            out["en_bd_actual"] = {
                "coleccion_existe": coll_name in cols,
                "total_docs": total,
                "con_estado_1": activos,
                "sample_imei": sample,
                "otras_colecciones_S_dispositivos": sorted(
                    c for c in cols if c.startswith("S_dispositivos")
                )[:12],
            }

            # buscar la colección en otras BD (máx. 40 BD no-sistema)
            hits = []
            for name in client.list_database_names():
                if name in ("admin", "config", "local"):
                    continue
                if name == BD_DETAILS:
                    continue
                try:
                    cnames = client[name].list_collection_names()
                except Exception:
                    continue
                if coll_name in cnames:
                    n1 = client[name][coll_name].count_documents({"estado": 1})
                    hits.append(
                        {
                            "database": name,
                            "coleccion": coll_name,
                            "con_estado_1": n1,
                            "total": client[name][coll_name].count_documents({}),
                        }
                    )
                if len(hits) >= 15:
                    break
            out["otras_bd_con_coleccion"] = hits

            if activos == 0 and hits:
                best = max(hits, key=lambda h: h.get("con_estado_1", 0))
                out["hint"] = (
                    f"La flota mira BD '{BD_DETAILS}' (0 activos). "
                    f"Hay datos en '{best['database']}' "
                    f"({best['con_estado_1']} con estado=1). "
                    f"Pon BD_DETAILS_API={best['database']} en .env y recrea ztrack-api."
                )
            elif activos == 0 and coll_name not in cols:
                out["hint"] = (
                    f"En '{BD_DETAILS}' no existe {coll_name}. "
                    "Revisa mes/año del servidor o el nombre de BD (case-sensitive)."
                )
            elif activos == 0:
                out["hint"] = (
                    f"{coll_name} existe en '{BD_DETAILS}' pero ningún doc con estado=1."
                )
            else:
                out["hint"] = "OK: la flota debería listar dispositivos."
        finally:
            client.close()
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"
        out["hint"] = "No se pudo consultar Mongo (URI/red/auth)."
    return out


@router.post("/admin/restart", tags=["admin"])
async def admin_restart(x_restart_token: str = Header(default="")):
    """
    Reinicio a voluntad. El proceso sale y Docker (`restart: unless-stopped`)
    vuelve a levantar el contenedor en :9112.
    Header: X-Restart-Token
    """
    if x_restart_token != RESTART_TOKEN:
        raise HTTPException(status_code=401, detail="token inválido")
    controller.request_restart("manual: usuario de la aplicación")
    return {
        "ok": True,
        "message": "Reinicio en curso. Docker relanzará el servicio en :9112",
    }
