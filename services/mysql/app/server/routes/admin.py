"""Health, estado del watchdog y reinicio manual (Docker reinicia el contenedor)."""

from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException
from decouple import config

from server.database import check_db, reset_pool
from server.resilience import controller

router = APIRouter()

RESTART_TOKEN = config("RESTART_TOKEN", default="Proyecto2026!")


@router.get("/health", tags=["admin"])
async def health():
    """Healthcheck para Docker: 200 si MySQL del host responde."""
    ok, msg = check_db()
    if ok:
        controller.mark_db_ok()
        return {"status": "ok", "database": "up", "detail": msg}
    controller.mark_db_fail(msg)
    raise HTTPException(status_code=503, detail={"status": "degraded", "database": "down", "detail": msg})


@router.get("/admin/status", tags=["admin"])
async def admin_status():
    ok, msg = check_db()
    return {
        "database": {"ok": ok, "detail": msg},
        "resilience": controller.status(),
    }


@router.post("/admin/reset-pool", tags=["admin"])
async def admin_reset_pool(x_restart_token: str = Header(default="")):
    if x_restart_token != RESTART_TOKEN:
        raise HTTPException(status_code=401, detail="token inválido")
    try:
        reset_pool()
        ok, msg = check_db()
        return {"ok": ok, "detail": msg, "action": "pool_reset"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/admin/restart", tags=["admin"])
async def admin_restart(x_restart_token: str = Header(default="")):
    """
    Reinicio a voluntad: el proceso sale y Docker (`restart: unless-stopped`)
    vuelve a levantar el contenedor en el puerto 9010.
    Header: X-Restart-Token
    """
    if x_restart_token != RESTART_TOKEN:
        raise HTTPException(status_code=401, detail="token inválido")
    controller.request_restart("manual: usuario de la aplicación")
    return {
        "ok": True,
        "message": "Reinicio en curso. Docker relanzará el servicio en :9010",
    }
