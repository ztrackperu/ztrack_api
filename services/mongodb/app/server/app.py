import asyncio
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi_pagination import add_pagination

from server import serial_log as slog
from server.database import check_mongo
from server.resilience import controller
from server.routes.admin import router as AdminRouter
from server.routes.industria import router as IndustriaRouter
from server.routes.madurador import router as MaduradorRouter
from server.routes.nestle import router as NestleRouter
from server.routes.serial import router as SerialRouter
from server.routes.simular import router as SimularRouter
from server.routes.starcool import router as StarcoolRouter
from server.routes.starcool_api import router as StarcoolApiRouter
from server.routes.tunel import router as HortifruitRouter

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("ztrack.mongo")

SKIP_LOG_PREFIXES = ("/serial/api/stream", "/docs", "/openapi.json", "/redoc", "/favicon")


def _run_boot_probe() -> None:
    import os
    import sys

    for path in ("/probe", "/ztrack_api/scripts"):
        if path not in sys.path and os.path.isdir(path):
            sys.path.insert(0, path)
    try:
        from boot_probe import run_boot_probe

        run_boot_probe(log)
    except Exception as e:
        log.warning("DB probe al arranque no disponible: %s", e)


@asynccontextmanager
async def lifespan(app: FastAPI):
    slog.init_serial_db()
    _run_boot_probe()
    ok, msg = check_mongo()
    if ok:
        log.info("MongoDB del host OK")
        controller.mark_db_ok()
    else:
        log.error("MongoDB del host no responde al arrancar: %s", msg)
    controller.start_watchdog()
    log.info("Serial SQLite listo; MySQL env canónico HOST/USER_DB/PASS_DB/DB")
    yield
    controller.stop_watchdog()


app = FastAPI(
    title="Integracion ZTRACK MONGODB",
    summary="Modulos de datos bidireccional + serial + reinicio",
    version="0.0.3",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def serial_and_resilience(request: Request, call_next):
    path = request.url.path
    skip_log = any(path.startswith(p) for p in SKIP_LOG_PREFIXES)
    skip_watch = path in ("/health", "/admin/status", "/admin/restart", "/") or path.startswith(
        "/serial"
    )

    started = time.perf_counter()
    body_preview = ""
    if not skip_log and request.method in ("POST", "PUT", "PATCH"):
        try:
            raw = await request.body()
            body_preview = raw.decode("utf-8", errors="replace")[:2000]

            async def receive():
                return {"type": "http.request", "body": raw, "more_body": False}

            request = Request(request.scope, receive)
        except Exception:
            body_preview = ""

    error = ""
    status = 500
    track = not skip_watch
    if track:
        controller.mark_request_start()
    try:
        # SSE / streams no llevan timeout duro (se cortarían a los N s)
        is_stream = path.endswith("/stream") or path.startswith("/serial/api/stream")
        try:
            if is_stream:
                response = await call_next(request)
            else:
                response = await asyncio.wait_for(
                    call_next(request), timeout=controller.request_timeout
                )
        except asyncio.TimeoutError:
            error = f"request_timeout>{controller.request_timeout}s"
            status = 504
            if track:
                controller.mark_route_fail(f"{request.method} {path} -> timeout")
            return JSONResponse(
                status_code=504,
                content={"error": "timeout", "detail": error, "path": path},
            )
        status = response.status_code
        if track:
            if status >= 500:
                controller.mark_route_fail(f"{request.method} {path} -> {status}")
            else:
                controller.mark_route_ok()
        return response
    except Exception as e:
        error = str(e)
        status = 500
        if track:
            controller.mark_route_fail(f"{request.method} {path} -> {e}")
        return JSONResponse(
            status_code=500,
            content={"error": "internal_error", "detail": error},
        )
    finally:
        if track:
            controller.mark_request_end()
        if not skip_log:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            ok = status < 400 and not error
            try:
                slog.insert_log(
                    method=request.method,
                    path=path,
                    route_tag=slog.route_tag_from_path(path),
                    status=status,
                    duration_ms=duration_ms,
                    client_ip=request.client.host if request.client else "",
                    request_preview=body_preview,
                    response_preview="",
                    error=error,
                    ok=ok,
                )
            except Exception as log_err:
                log.warning("No se pudo escribir serial_log: %s", log_err)


app.include_router(SerialRouter, tags=["serial"])
app.include_router(AdminRouter, tags=["admin"])
app.include_router(MaduradorRouter, tags=["maduradores"], prefix="/maduradores")
app.include_router(HortifruitRouter, tags=["Tunel"], prefix="/tunel")
app.include_router(StarcoolRouter, tags=["StarCool"], prefix="/starcool")
app.include_router(SimularRouter, tags=["Simular"], prefix="/simular")
app.include_router(StarcoolApiRouter, tags=["StarCoolApi"], prefix="/starcoolapi")
app.include_router(NestleRouter, tags=["Nestle"], prefix="/nestle")
app.include_router(IndustriaRouter, tags=["Industria"], prefix="/industria")


@app.get("/", tags=["Root"])
async def read_root():
    return {
        "message": "Welcome to this fantastic app ztrack by mongodb!",
        "port": 9020,
        "serial": "/serial",
        "health": "/health",
        "restart": "POST /admin/restart (header X-Restart-Token)",
        "note": "MongoDB y MySQL son del host; MySQL env = HOST/USER_DB/PASS_DB/DB",
    }


add_pagination(app)
