"""Watchdog: reinicio automático si MySQL cae o hay demasiados errores de ruta."""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Optional

from decouple import config

log = logging.getLogger("ztrack.resilience")


class ResilienceController:
    def __init__(self):
        self._lock = threading.Lock()
        self.db_fail_streak = 0
        self.route_fail_streak = 0
        self.last_db_ok: Optional[float] = None
        self.last_db_error: str = ""
        self.last_route_error: str = ""
        self.restarts_requested = 0
        self.started_at = time.time()
        self._watchdog: Optional[threading.Thread] = None
        self._stop = threading.Event()

        self.db_fail_threshold = int(config("DB_FAIL_THRESHOLD", default="5"))
        self.route_fail_threshold = int(config("ROUTE_FAIL_THRESHOLD", default="25"))
        self.check_interval = float(config("DB_CHECK_INTERVAL", default="15"))
        self.auto_restart = config("AUTO_RESTART", default="1") == "1"

    def status(self) -> dict:
        with self._lock:
            return {
                "uptime_sec": int(time.time() - self.started_at),
                "auto_restart": self.auto_restart,
                "db_fail_streak": self.db_fail_streak,
                "db_fail_threshold": self.db_fail_threshold,
                "route_fail_streak": self.route_fail_streak,
                "route_fail_threshold": self.route_fail_threshold,
                "last_db_ok": self.last_db_ok,
                "last_db_error": self.last_db_error,
                "last_route_error": self.last_route_error,
                "check_interval_sec": self.check_interval,
                "restarts_requested": self.restarts_requested,
            }

    def mark_db_ok(self):
        with self._lock:
            self.db_fail_streak = 0
            self.last_db_ok = time.time()
            self.last_db_error = ""

    def mark_db_fail(self, err: str):
        with self._lock:
            self.db_fail_streak += 1
            self.last_db_error = err[:500]
            streak = self.db_fail_streak
            threshold = self.db_fail_threshold
        log.warning("Fallo MySQL (%s/%s): %s", streak, threshold, err)
        if self.auto_restart and streak >= threshold:
            self.request_restart(f"auto: MySQL falló {streak} veces seguidas")

    def mark_route_ok(self):
        with self._lock:
            self.route_fail_streak = 0

    def mark_route_fail(self, err: str):
        with self._lock:
            self.route_fail_streak += 1
            self.last_route_error = err[:500]
            streak = self.route_fail_streak
            threshold = self.route_fail_threshold
        log.warning("Fallo de ruta (%s/%s): %s", streak, threshold, err)
        if self.auto_restart and streak >= threshold:
            self.request_restart(f"auto: {streak} errores de ruta seguidos")

    def request_restart(self, reason: str):
        with self._lock:
            self.restarts_requested += 1
        log.error("Reinicio solicitado (%s). Saliendo para que Docker levante de nuevo…", reason)
        # Hilo aparte: permite responder HTTP antes de morir
        threading.Thread(target=self._die, args=(reason,), daemon=True).start()

    def _die(self, reason: str):
        time.sleep(0.4)
        log.error("Exit process: %s", reason)
        os._exit(1)

    def start_watchdog(self):
        if self._watchdog and self._watchdog.is_alive():
            return
        self._stop.clear()
        self._watchdog = threading.Thread(
            target=self._watch_loop, name="db-watchdog", daemon=True
        )
        self._watchdog.start()
        log.info(
            "Watchdog activo: interval=%ss db_threshold=%s route_threshold=%s auto=%s",
            self.check_interval,
            self.db_fail_threshold,
            self.route_fail_threshold,
            self.auto_restart,
        )

    def stop_watchdog(self):
        self._stop.set()

    def _watch_loop(self):
        # Import diferido para evitar ciclos
        from server.database import check_db, reset_pool

        while not self._stop.wait(self.check_interval):
            ok, msg = check_db()
            if ok:
                self.mark_db_ok()
            else:
                try:
                    reset_pool()
                except Exception as e:
                    msg = f"{msg} | reset_pool: {e}"
                self.mark_db_fail(msg)


controller = ResilienceController()
