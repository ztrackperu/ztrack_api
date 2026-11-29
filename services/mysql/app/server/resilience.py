"""Watchdog: DB crítica, errores de ruta y stall (petición bloqueada / event loop colgado)."""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Optional

from decouple import config

log = logging.getLogger("ztrack.mysql.resilience")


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

        self.in_flight = 0
        self.request_started_at: Optional[float] = None

        self.db_fail_threshold = int(config("DB_FAIL_THRESHOLD", default="5"))
        self.route_fail_threshold = int(config("ROUTE_FAIL_THRESHOLD", default="25"))
        self.check_interval = float(config("DB_CHECK_INTERVAL", default="15"))
        self.auto_restart = config("AUTO_RESTART", default="1") == "1"
        self.stall_timeout = float(config("STALL_TIMEOUT_SEC", default="120"))
        self.request_timeout = float(config("REQUEST_TIMEOUT_SEC", default="90"))

    def status(self) -> dict:
        with self._lock:
            stall_age = None
            if self.request_started_at is not None:
                stall_age = round(time.time() - self.request_started_at, 1)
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
                "in_flight": self.in_flight,
                "stall_age_sec": stall_age,
                "stall_timeout_sec": self.stall_timeout,
                "request_timeout_sec": self.request_timeout,
            }

    def mark_request_start(self):
        with self._lock:
            self.in_flight += 1
            if self.request_started_at is None:
                self.request_started_at = time.time()

    def mark_request_end(self):
        with self._lock:
            self.in_flight = max(0, self.in_flight - 1)
            if self.in_flight == 0:
                self.request_started_at = None
            else:
                self.request_started_at = time.time()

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
        log.warning("Fallo DB host (%s/%s): %s", streak, threshold, err)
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
        log.error("Reinicio solicitado (%s). Saliendo para que Docker relance…", reason)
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
            "Watchdog activo: interval=%ss stall=%ss req_timeout=%ss auto=%s",
            self.check_interval,
            self.stall_timeout,
            self.request_timeout,
            self.auto_restart,
        )

    def stop_watchdog(self):
        self._stop.set()

    def _check_stall(self):
        with self._lock:
            started = self.request_started_at
            inflight = self.in_flight
            limit = self.stall_timeout
        if inflight > 0 and started is not None:
            age = time.time() - started
            if age >= limit:
                self.request_restart(
                    f"auto: stall {age:.0f}s con {inflight} request(s) en vuelo"
                )

    def _watch_loop(self):
        from server.database import check_db, reset_pool

        while not self._stop.wait(self.check_interval):
            self._check_stall()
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
