import asyncio
import logging
import os
import sys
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


def _run_boot_probe() -> None:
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
    """Hub del stack: enlaces a seriales y health de cada puerto."""
    from fastapi.responses import HTMLResponse

    html = """<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<title>ZTRACK Stack</title>
<style>
 body{font-family:system-ui,sans-serif;max-width:900px;margin:2rem auto;padding:0 1rem;background:#eef2f6;color:#1a242b}
 h1{font-size:1.4rem} table{width:100%;border-collapse:collapse;background:#fff;border-radius:10px;overflow:hidden}
 th,td{padding:.65rem .75rem;border-bottom:1px solid #d5dee4;text-align:left;font-size:.92rem}
 th{font-size:.72rem;text-transform:uppercase;color:#5c6b75}
 a{color:#1a5f8a;font-weight:600;text-decoration:none}
 .meta{color:#5c6b75;font-size:.9rem}
</style></head><body>
<h1>ZTRACK — stack unificado</h1>
<p class="meta">Serial por puerto · reinicio manual/auto · <code>restart: unless-stopped</code> (sobrevive reboot si Docker arranca)</p>
<table>
<tr><th>Servicio</th><th>Puerto</th><th>Serial</th><th>Health</th><th>Restart</th></tr>
<tr><td>MySQL API</td><td>9010</td><td><a href="http://127.0.0.1:9010/serial">/serial</a></td><td><a href="http://127.0.0.1:9010/health">/health</a></td><td>POST /admin/restart</td></tr>
<tr><td>MongoDB API</td><td>9020</td><td><a href="http://127.0.0.1:9020/serial">/serial</a></td><td><a href="http://127.0.0.1:9020/health">/health</a></td><td>POST /admin/restart</td></tr>
<tr><td>Industria</td><td>9040</td><td><a href="http://127.0.0.1:9040/serial">/serial</a></td><td><a href="http://127.0.0.1:9040/health">/health</a></td><td>POST /admin/restart</td></tr>
<tr><td>API central</td><td>9112</td><td><a href="/serial">/serial</a></td><td><a href="/health">/health</a></td><td>POST /admin/restart</td></tr>
<tr><td>UDP Gateway</td><td>7111 / 5050</td><td><a href="http://127.0.0.1:7111/serial">/serial</a></td><td><a href="http://127.0.0.1:7111/health">/health</a></td><td>POST /api/container/restart</td></tr>
</table>
<p class="meta">Token reinicio: header <code>X-Restart-Token</code> (env <code>RESTART_TOKEN</code>). Docs: <a href="/docs">/docs</a></p>
</body></html>"""
    return HTMLResponse(html)
