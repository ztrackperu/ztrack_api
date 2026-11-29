"""Panel web en puerto 7111: login, serial, rutas y control del servicio."""

from __future__ import annotations

import json
import queue
import threading
import time
from functools import wraps

from flask import (
    Flask,
    Response,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

from . import config, db
from .udp_engine import engine

PROFILES = [
    "mirror_procede",
    "raw_data",
    "viticola",
    "genset_1b50",
    "genset_1b19",
    "reefer_1b01",
    "madurador_1b02",
    "madurador_1b92",
    "madurador_1ba2",
    "madurador_1bc2",
    "prueba_1b30",
    "genset_parts",
    "genset_parts_1b",
    "enel_1c",
]


def create_app() -> Flask:
    app = Flask(
        __name__,
        template_folder=str(__import__("os").path.join(config.BASE_DIR, "templates")),
        static_folder=str(__import__("os").path.join(config.BASE_DIR, "static")),
    )
    app.secret_key = config.SECRET_KEY

    db.init_db()

    def login_required(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not session.get("user"):
                if request.path.startswith("/api/"):
                    return jsonify({"error": "unauthorized"}), 401
                return redirect(url_for("login", next=request.path))
            return fn(*args, **kwargs)

        return wrapper

    # ---- liveness (sin auth; Docker HEALTHCHECK) ----

    @app.route("/health")
    def health():
        st = engine.status()
        return jsonify(
            {
                "status": "ok",
                "service": "ztrack_udp_gateway",
                "port_web": config.WEB_PORT,
                "udp_listening": bool(st.get("listening") or st.get("running")),
                "detail": st,
            }
        )

    # ---- auth ----

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if session.get("user"):
            return redirect(url_for("serial_view"))
        error = None
        if request.method == "POST":
            username = (request.form.get("username") or "").strip()
            password = request.form.get("password") or ""
            user = db.get_user(username)
            if user and check_password_hash(user["password_hash"], password):
                session["user"] = username
                session.permanent = True
                return redirect(request.args.get("next") or url_for("serial_view"))
            error = "Usuario o contraseña incorrectos"
        return render_template("login.html", error=error)

    @app.route("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    # ---- pages ----

    @app.route("/")
    @login_required
    def index():
        return redirect(url_for("serial_view"))

    @app.route("/serial")
    @login_required
    def serial_view():
        return render_template("serial.html", status=engine.status())

    @app.route("/routes")
    @login_required
    def routes_page():
        return render_template(
            "routes.html", routes=db.list_routes(), profiles=PROFILES
        )

    @app.route("/settings")
    @login_required
    def settings_page():
        return render_template(
            "settings.html", settings=db.get_settings(), status=engine.status()
        )

    # ---- API status / control ----

    @app.route("/api/status")
    @login_required
    def api_status():
        return jsonify(engine.status())

    @app.route("/api/service/restart", methods=["POST"])
    @login_required
    def api_restart():
        """Reinicia el motor UDP in-process. Para reinicio total del contenedor usar /api/container/restart."""
        reason = (request.json or {}).get("reason", "manual")
        try:
            engine.restart(reason=reason)
            return jsonify({"ok": True, "status": engine.status()})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/api/container/restart", methods=["POST"])
    def api_container_restart():
        """Sale del proceso; Docker (`restart: unless-stopped`) relanza el contenedor."""
        import os
        import threading
        import time as _time

        token = request.headers.get("X-Restart-Token") or ""
        body = request.get_json(silent=True) or {}
        if not token:
            token = body.get("token") or ""
        expected = __import__("os").environ.get("RESTART_TOKEN", "Proyecto2026!")
        # también permite sesión admin logueada
        authed = bool(session.get("user")) or token == expected
        if not authed:
            return jsonify({"ok": False, "error": "unauthorized"}), 401

        def _die():
            _time.sleep(0.4)
            os._exit(1)

        threading.Thread(target=_die, daemon=True).start()
        return jsonify(
            {
                "ok": True,
                "message": "Reinicio de contenedor en curso (:7111 / :5050)",
            }
        )

    @app.route("/api/service/start", methods=["POST"])
    @login_required
    def api_start():
        try:
            engine.start()
            return jsonify({"ok": True, "status": engine.status()})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/api/service/stop", methods=["POST"])
    @login_required
    def api_stop():
        engine.stop()
        return jsonify({"ok": True, "status": engine.status()})

    # ---- settings API ----

    @app.route("/api/settings", methods=["GET", "POST"])
    @login_required
    def api_settings():
        if request.method == "GET":
            return jsonify(db.get_settings())
        data = request.get_json(silent=True) or request.form.to_dict()
        allowed = set(config.DEFAULTS.keys())
        cleaned = {k: v for k, v in data.items() if k in allowed}
        # checkboxes
        for flag in ("auto_restart_enabled", "udp_reply_enabled"):
            if flag in data:
                cleaned[flag] = "1" if str(data[flag]) in ("1", "true", "on", "True") else "0"
            elif request.method == "POST" and request.form:
                cleaned[flag] = "1" if flag in request.form else "0"
        db.set_settings(cleaned)
        flash("Configuración guardada. Reinicia el servicio UDP para aplicar bind/workers/cola.", "ok")
        if request.accept_mimetypes.best == "application/json" or request.is_json:
            return jsonify({"ok": True, "settings": db.get_settings()})
        return redirect(url_for("settings_page"))

    # ---- routes CRUD ----

    @app.route("/api/routes", methods=["GET"])
    @login_required
    def api_routes_list():
        rows = [dict(r) for r in db.list_routes()]
        return jsonify(rows)

    @app.route("/api/routes", methods=["POST"])
    @login_required
    def api_routes_create():
        data = _route_from_request()
        rid = db.create_route(data)
        return jsonify({"ok": True, "id": rid})

    @app.route("/api/routes/<int:route_id>", methods=["PUT", "POST"])
    @login_required
    def api_routes_update(route_id):
        if not db.get_route(route_id):
            return jsonify({"error": "not found"}), 404
        data = _route_from_request()
        db.update_route(route_id, data)
        if request.form:
            flash("Ruta actualizada", "ok")
            return redirect(url_for("routes_page"))
        return jsonify({"ok": True})

    @app.route("/api/routes/<int:route_id>/delete", methods=["POST", "DELETE"])
    @login_required
    def api_routes_delete(route_id):
        db.delete_route(route_id)
        if request.form or request.args.get("redirect"):
            flash("Ruta eliminada", "ok")
            return redirect(url_for("routes_page"))
        return jsonify({"ok": True})

    def _route_from_request() -> dict:
        src = request.get_json(silent=True) or request.form
        return {
            "name": (src.get("name") or "").strip() or "Sin nombre",
            "prefix": (src.get("prefix") or "").strip() or "*",
            "match_extra": (src.get("match_extra") or "").strip(),
            "url": (src.get("url") or "").strip(),
            "profile": (src.get("profile") or "raw_data").strip(),
            "is_mirror": 1 if str(src.get("is_mirror", "")) in ("1", "true", "on") else 0,
            "enabled": 1 if str(src.get("enabled", "1")) in ("1", "true", "on") else 0,
            "priority": int(src.get("priority") or 100),
            "timeout_sec": float(src["timeout_sec"]) if src.get("timeout_sec") else None,
            "notes": (src.get("notes") or "").strip(),
        }

    # ---- serial / frames ----

    @app.route("/api/frames")
    @login_required
    def api_frames():
        since = int(request.args.get("since", 0))
        limit = int(request.args.get("limit", 100))
        rows = [dict(r) for r in db.recent_frames(since_id=since, limit=limit)]
        return jsonify(rows)

    @app.route("/api/frames/clear", methods=["POST"])
    @login_required
    def api_frames_clear():
        db.clear_frames()
        return jsonify({"ok": True})

    @app.route("/api/serial/stream")
    @login_required
    def api_serial_stream():
        """SSE en vivo de tramas / eventos del motor."""
        q: queue.Queue = queue.Queue(maxsize=500)

        def on_event(ev: dict):
            try:
                q.put_nowait(ev)
            except queue.Full:
                try:
                    q.get_nowait()
                    q.put_nowait(ev)
                except Exception:
                    pass

        engine.add_listener(on_event)

        def gen():
            try:
                yield f"data: {json.dumps({'type': 'hello', 'message': 'serial conectado'})}\n\n"
                while True:
                    try:
                        ev = q.get(timeout=15)
                        yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                    except queue.Empty:
                        yield f"data: {json.dumps({'type': 'ping', 'ts': time.strftime('%H:%M:%S')})}\n\n"
            finally:
                engine.remove_listener(on_event)

        return Response(
            gen(),
            mimetype="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "Connection": "keep-alive",
            },
        )

    return app
