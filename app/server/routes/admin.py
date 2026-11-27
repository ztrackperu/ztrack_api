"""Health, estado del watchdog y reinicio manual."""

from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException
from decouple import config

from server.database import (
    BD_DETAILS,
    MONGO_DETAILS,
    MYSQL_DATABASE,
    MYSQL_HOST,
    check_mongo,
    check_mysql,
)
from server.resilience import controller

router = APIRouter()

RESTART_TOKEN = config("RESTART_TOKEN", default="Proyecto2026!")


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
