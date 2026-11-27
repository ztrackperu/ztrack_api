"""Health (Mongo crítico), status y reinicio manual."""

from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException
from decouple import config

from server.database import MONGO_DETAILS, check_mongo, mysql_host_label
from server.generico.mysql_env import check_mysql, mysql_kwargs
from server.resilience import controller

router = APIRouter()
RESTART_TOKEN = config("RESTART_TOKEN", default="Proyecto2026!")


@router.get("/health", tags=["admin"])
async def health():
    mongo_ok, mongo_msg = check_mongo()
    mysql_ok, mysql_msg = check_mysql()
    payload = {
        "status": "ok" if mongo_ok else "degraded",
        "service": "ztrack_mongodb",
        "port": 9020,
        "mongo": {"ok": mongo_ok, "detail": mongo_msg},
        "mysql": {
            "ok": mysql_ok,
            "detail": mysql_msg,
            "host": mysql_host_label(),
            "database": mysql_kwargs().get("database"),
        },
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
            "uri": MONGO_DETAILS.split("@")[-1] if "@" in MONGO_DETAILS else MONGO_DETAILS,
        },
        "mysql": {
            "ok": mysql_ok,
            "detail": mysql_msg,
            **{k: mysql_kwargs()[k] for k in ("host", "port", "database", "user")},
        },
        "resilience": controller.status(),
    }


@router.post("/admin/restart", tags=["admin"])
async def admin_restart(x_restart_token: str = Header(default="")):
    if x_restart_token != RESTART_TOKEN:
        raise HTTPException(status_code=401, detail="token inválido")
    controller.request_restart("manual: usuario de la aplicación")
    return {
        "ok": True,
        "message": "Reinicio en curso. Docker relanzará el servicio en :9020",
    }
