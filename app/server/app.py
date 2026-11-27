import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from server import serial_log as slog
from server.database import check_dbs
from server.resilience import controller
from server.routes.admin import router as AdminRouter
from server.routes.comando import router as ComandosRouter
from server.routes.control import router as ControlRouter
from server.routes.datos import router as DatosRouter
from server.routes.generadores import router as GeneradorRouter
from server.routes.madurador import router as MaduradorRouter
from server.routes.maersk import router as MaerskRouter
from server.routes.nestle import router as NestleRouter
from server.routes.proceso import router as ProcesosRouter
from server.routes.receta import router as RecetasRouter
from server.routes.serial import router as SerialRouter
from server.routes.starcool import router as StarcoolRouter
from server.routes.supervisado import router as SupervisadosRouter

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("ztrack.api")

SKIP_LOG_PREFIXES = (
    "/serial/api/stream",
    "/docs",
    "/openapi.json",
    "/redoc",
    "/favicon",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    slog.init_serial_db()
    ok, msg = check_dbs()
    if ok:
        log.info("Mongo + MySQL del host OK")
        controller.mark_db_ok()
    else:
        log.error("DBs del host no responden al arrancar: %s", msg)
    controller.start_watchdog()
    log.info("Serial SQLite listo en %s", slog.DB_PATH)
    yield
    controller.stop_watchdog()


app = FastAPI(
    title="Integracion ZTRACK API",
    summary="Modulos de datos bidireccional + serial + reinicio",
    version="0.0.2",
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
    try:
        response = await call_next(request)
        status = response.status_code
        if not skip_watch:
            if status >= 500:
                controller.mark_route_fail(f"{request.method} {path} -> {status}")
            else:
                controller.mark_route_ok()
        return response
    except Exception as e:
        error = str(e)
        status = 500
        if not skip_watch:
            controller.mark_route_fail(f"{request.method} {path} -> {e}")
        return JSONResponse(
            status_code=500,
            content={"error": "internal_error", "detail": error},
        )
    finally:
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
app.include_router(MaduradorRouter, tags=["Madurador"], prefix="/Madurador")
app.include_router(DatosRouter, tags=["Datos"], prefix="/Datos")
app.include_router(ComandosRouter, tags=["Comandos"], prefix="/Comandos")
app.include_router(RecetasRouter, tags=["Recetas"], prefix="/Recetas")
app.include_router(ProcesosRouter, tags=["Procesos"], prefix="/Procesos")
app.include_router(SupervisadosRouter, tags=["Supervisador"], prefix="/Supervisador")
app.include_router(ControlRouter, tags=["Control"], prefix="/Control")
app.include_router(GeneradorRouter, tags=["Generador"], prefix="/Generador")
app.include_router(StarcoolRouter, tags=["Starcool"], prefix="/Starcool")
app.include_router(MaerskRouter, tags=["Maersk"], prefix="/Maersk")
app.include_router(NestleRouter, tags=["Nestle"], prefix="/Nestle")


@app.get("/", tags=["Root"])
async def read_root():
    return {
        "message": "Welcome to this fantastic app ztrack by test!",
        "port": 9112,
        "serial": "/serial",
        "health": "/health",
        "restart": "POST /admin/restart (header X-Restart-Token)",
        "note": "MongoDB y MySQL son del host del sistema, no del contenedor",
    }
