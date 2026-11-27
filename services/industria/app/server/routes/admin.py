"""Health, estado del watchdog y reinicio manual."""

from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException
from decouple import config

from server.database import BD_DETAILS, MONGO_DETAILS, check_mongo
from server.resilience import controller

router = APIRouter()

RESTART_TOKEN = config("RESTART_TOKEN", default="Proyecto2026!")


@router.get("/health", tags=["admin"])
async def health():
    ok, msg = check_mongo()
    if ok:
        controller.mark_db_ok()
        return {
            "status": "ok",
            "database": "up",
            "mongo_db": BD_DETAILS,
            "detail": msg,
            "port": 9040,
        }
    controller.mark_db_fail(msg)
    raise HTTPException(
        status_code=503,
        detail={"status": "degraded", "database": "down", "detail": msg},
    )


@router.get("/admin/status", tags=["admin"])
async def admin_status():
    ok, msg = check_mongo()
    return {
        "mongo": {
            "ok": ok,
            "detail": msg,
            "uri_host": MONGO_DETAILS.split("@")[-1] if "@" in MONGO_DETAILS else MONGO_DETAILS,
            "database": BD_DETAILS,
        },
        "resilience": controller.status(),
    }


@router.post("/admin/restart", tags=["admin"])
async def admin_restart(x_restart_token: str = Header(default="")):
    """
    Reinicio a voluntad. El proceso sale y Docker (`restart: unless-stopped`)
    vuelve a levantar el contenedor en :9040.
    Header: X-Restart-Token
    """
    if x_restart_token != RESTART_TOKEN:
        raise HTTPException(status_code=401, detail="token inválido")
    controller.request_restart("manual: usuario de la aplicación")
    return {
        "ok": True,
        "message": "Reinicio en curso. Docker relanzará el servicio en :9040",
    }
