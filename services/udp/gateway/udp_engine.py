"""Motor UDP: recepción no bloqueante, cola, workers HTTP y reinicio."""

from __future__ import annotations

import logging
import queue
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

import requests

from . import db
from . import frame_processor as fp

log = logging.getLogger("udp.engine")


@dataclass
class EngineStats:
    received: int = 0
    queued: int = 0
    dropped: int = 0
    sent_ok: int = 0
    sent_fail: int = 0
    restarts: int = 0
    last_restart: str = ""
    last_error: str = ""
    started_at: float = field(default_factory=time.time)
    running: bool = False
    saturated: bool = False


class UdpEngine:
    def __init__(self):
        self._stop = threading.Event()
        self._restart_lock = threading.Lock()
        self._sock: Optional[socket.socket] = None
        self._rx_thread: Optional[threading.Thread] = None
        self._workers: list[threading.Thread] = []
        self._monitor: Optional[threading.Thread] = None
        self._q: queue.Queue = queue.Queue(maxsize=5000)
        self.stats = EngineStats()
        self._listeners: list[Callable[[dict], None]] = []
        self._last_auto_restart = 0.0
        self._settings_cache: dict = {}
        self._settings_ts = 0.0

    # ---- observers (serial live) ----

    def add_listener(self, cb: Callable[[dict], None]):
        self._listeners.append(cb)

    def remove_listener(self, cb: Callable[[dict], None]):
        if cb in self._listeners:
            self._listeners.remove(cb)

    def _notify(self, event: dict):
        for cb in list(self._listeners):
            try:
                cb(event)
            except Exception:
                pass

    def _reload_settings(self, force=False):
        if force or (time.time() - self._settings_ts > 2):
            self._settings_cache = db.get_settings()
            self._settings_ts = time.time()
        return self._settings_cache

    def status(self) -> dict:
        s = self._reload_settings()
        qsize = self._q.qsize()
        qmax = int(s.get("queue_maxsize", 5000))
        pct = (qsize / qmax * 100) if qmax else 0
        return {
            "running": self.stats.running,
            "received": self.stats.received,
            "queued": qsize,
            "queue_max": qmax,
            "queue_pct": round(pct, 1),
            "dropped": self.stats.dropped,
            "sent_ok": self.stats.sent_ok,
            "sent_fail": self.stats.sent_fail,
            "restarts": self.stats.restarts,
            "last_restart": self.stats.last_restart,
            "last_error": self.stats.last_error,
            "saturated": pct >= float(s.get("saturation_pct", 85)),
            "uptime_sec": int(time.time() - self.stats.started_at),
            "udp_bind": f"{s.get('udp_bind_ip')}:{s.get('udp_port')}",
            "workers": int(s.get("worker_count", 4)),
            "auto_restart": s.get("auto_restart_enabled") == "1",
        }

    # ---- lifecycle ----

    def start(self):
        with self._restart_lock:
            if self.stats.running:
                return
            self._start_unlocked()

    def stop(self):
        with self._restart_lock:
            self._stop_unlocked()

    def restart(self, reason: str = "manual"):
        with self._restart_lock:
            log.warning("Reinicio del motor UDP (%s)", reason)
            self._stop_unlocked()
            # drena cola opcionalmente: se conserva para no perder envíos pendientes
            self._start_unlocked()
            self.stats.restarts += 1
            self.stats.last_restart = time.strftime("%Y-%m-%d %H:%M:%S")
            self._notify(
                {
                    "type": "system",
                    "ts": self.stats.last_restart,
                    "message": f"Servicio reiniciado ({reason})",
                }
            )

    def _stop_unlocked(self):
        self._stop.set()
        self.stats.running = False
        if self._sock:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None
        if self._rx_thread and self._rx_thread.is_alive():
            self._rx_thread.join(timeout=2)
        for w in self._workers:
            if w.is_alive():
                w.join(timeout=2)
        self._workers.clear()
        if self._monitor and self._monitor.is_alive():
            self._monitor.join(timeout=2)
        self._monitor = None
        self._rx_thread = None

    def _start_unlocked(self):
        self._stop.clear()
        s = self._reload_settings(force=True)
        qmax = int(s.get("queue_maxsize", 5000))
        # Preserve pending items when resizing
        old_items = []
        while True:
            try:
                old_items.append(self._q.get_nowait())
            except queue.Empty:
                break
        self._q = queue.Queue(maxsize=qmax)
        for item in old_items:
            try:
                self._q.put_nowait(item)
            except queue.Full:
                self.stats.dropped += 1

        ip = s.get("udp_bind_ip", "0.0.0.0")
        port = int(s.get("udp_port", 5050))
        buf = int(s.get("udp_buffer", 4096))

        sock = socket.socket(family=socket.AF_INET, type=socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.settimeout(1.0)
        try:
            sock.bind((ip, port))
        except OSError as e:
            self.stats.last_error = f"Bind {ip}:{port} falló: {e}"
            log.error(self.stats.last_error)
            sock.close()
            raise

        self._sock = sock
        self.stats.running = True
        self.stats.started_at = time.time()
        self.stats.last_error = ""

        self._rx_thread = threading.Thread(
            target=self._rx_loop, args=(buf,), name="udp-rx", daemon=True
        )
        self._rx_thread.start()

        n_workers = max(1, int(s.get("worker_count", 4)))
        for i in range(n_workers):
            t = threading.Thread(
                target=self._worker_loop, name=f"udp-worker-{i}", daemon=True
            )
            t.start()
            self._workers.append(t)

        self._monitor = threading.Thread(
            target=self._monitor_loop, name="udp-monitor", daemon=True
        )
        self._monitor.start()
        log.info("UDP listening on %s:%s workers=%s qmax=%s", ip, port, n_workers, qmax)

    # ---- receive (nunca bloquea en HTTP) ----

    def _rx_loop(self, bufsize: int):
        while not self._stop.is_set():
            sock = self._sock
            if not sock:
                break
            try:
                data, addr = sock.recvfrom(bufsize)
            except socket.timeout:
                continue
            except OSError:
                if self._stop.is_set():
                    break
                continue

            self.stats.received += 1
            item = {
                "raw": data,
                "addr": addr,
                "ts": time.time(),
            }
            try:
                self._q.put_nowait(item)
            except queue.Full:
                # Intento de no perder: descarta el más viejo y mete el nuevo
                try:
                    self._q.get_nowait()
                    self.stats.dropped += 1
                    self._q.put_nowait(item)
                except Exception:
                    self.stats.dropped += 1
                    self._notify(
                        {
                            "type": "drop",
                            "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                            "message": "Cola saturada, trama descartada",
                            "client": f"{addr[0]}:{addr[1]}",
                        }
                    )
                    continue

            cleaned = fp.clean_udp_message(data)
            fields = fp.split_fields(cleaned)
            prefix = fp.extract_prefix(fields)
            event = {
                "type": "rx",
                "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                "client_ip": addr[0],
                "client_port": addr[1],
                "raw": data.decode("utf-8", errors="replace")[:2000],
                "cleaned": cleaned[:2000],
                "prefix": prefix,
                "status": "queued",
            }
            self._notify(event)
            try:
                db.insert_frame(
                    addr[0], addr[1], event["raw"], cleaned, prefix, "queued", ""
                )
            except Exception as e:
                log.debug("frame_log insert: %s", e)

    # ---- workers HTTP ----

    def _worker_loop(self):
        while not self._stop.is_set():
            try:
                item = self._q.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                self._process_item(item)
            except Exception as e:
                self.stats.sent_fail += 1
                self.stats.last_error = str(e)
                log.exception("Error procesando trama")
            finally:
                self._q.task_done()

    def _send_reply(self, addr, text: str):
        if self._sock and addr:
            try:
                self._sock.sendto(str(text).encode("utf-8", errors="replace"), addr)
            except OSError as e:
                log.debug("sendto: %s", e)

    def _process_item(self, item: dict):
        s = self._reload_settings()
        raw: bytes = item["raw"]
        addr = item["addr"]
        cleaned = fp.clean_udp_message(raw)
        fields = fp.split_fields(cleaned)
        prefix = fp.extract_prefix(fields)

        routes = db.enabled_routes()
        matched = [r for r in routes if fp.route_matches(r, prefix, fields)]

        reply_enabled = s.get("udp_reply_enabled", "1") == "1"
        reply_mode = s.get("udp_reply_mode", "immediate")
        default_reply = s.get("reply_default", "ok")

        if not matched:
            if reply_enabled:
                self._send_reply(addr, "TRAMA NO CLASIFICADA")
            detail = "sin ruta"
            self._notify_tx(addr, cleaned, prefix, "unclassified", detail)
            try:
                db.insert_frame(addr[0], addr[1], "", cleaned, prefix, "unclassified", detail)
            except Exception:
                pass
            return

        # Respuesta rápida al dispositivo: no espera HTTP (evita timeouts en campo)
        if reply_enabled and reply_mode == "immediate":
            self._send_reply(addr, default_reply)

        default_timeout = float(s.get("http_timeout", 3))
        retries = int(s.get("http_retries", 3))
        backoff = float(s.get("retry_backoff_sec", 1.5))

        jobs = []
        for route in matched:
            timeout = (
                float(route["timeout_sec"])
                if route["timeout_sec"] is not None
                else default_timeout
            )
            try:
                payload = fp.prepare_payload(route["profile"], cleaned, fields)
            except Exception as e:
                jobs.append(("err", route["name"], str(e), None, None, None, None))
                continue
            if isinstance(payload, str):
                jobs.append(("err", route["name"], payload, None, None, None, None))
                continue
            jobs.append(("post", route["name"], None, route["url"], payload, timeout, retries))

        details: list[str] = []
        replies: list[str] = []
        status = "ok"

        post_jobs = [j for j in jobs if j[0] == "post"]
        for j in jobs:
            if j[0] == "err":
                details.append(f"{j[1]}: {j[2]}")
                status = "error"

        def _do_post(job):
            _, name, _, url, payload, timeout, retries_n = job
            ok, body = self._post_with_retry(url, payload, timeout, retries_n, backoff)
            return name, ok, body

        if post_jobs:
            # Paralelo entre rutas de la misma trama (mirrors + específico)
            with ThreadPoolExecutor(max_workers=min(8, len(post_jobs))) as pool:
                futs = [pool.submit(_do_post, j) for j in post_jobs]
                for fut in as_completed(futs):
                    name, ok, body = fut.result()
                    if ok:
                        self.stats.sent_ok += 1
                        details.append(f"{name}: OK")
                        if body:
                            replies.append(str(body)[:500])
                    else:
                        self.stats.sent_fail += 1
                        status = "error"
                        details.append(f"{name}: FAIL {body}")

        if reply_enabled and reply_mode == "after_http":
            reply = replies[0] if replies else default_reply
            self._send_reply(addr, reply)

        detail = " | ".join(details)[:1000]
        self._notify_tx(addr, cleaned, prefix, status, detail)
        try:
            db.insert_frame(addr[0], addr[1], "", cleaned, prefix, status, detail)
        except Exception:
            pass

    def _notify_tx(self, addr, cleaned, prefix, status, detail):
        self._notify(
            {
                "type": "tx",
                "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                "client_ip": addr[0],
                "client_port": addr[1],
                "cleaned": cleaned[:2000],
                "prefix": prefix,
                "status": status,
                "detail": detail,
            }
        )

    def _post_with_retry(
        self, url: str, payload: Any, timeout: float, retries: int, backoff: float
    ) -> tuple[bool, str]:
        last_err = ""
        for attempt in range(max(1, retries)):
            try:
                r = requests.post(url, json=payload, timeout=timeout)
                r.raise_for_status()
                return True, r.text[:500]
            except requests.exceptions.RequestException as e:
                last_err = str(e)
                if attempt < retries - 1:
                    time.sleep(backoff * (attempt + 1))
        return False, last_err

    # ---- saturation monitor ----

    def _monitor_loop(self):
        while not self._stop.is_set():
            time.sleep(2)
            s = self._reload_settings()
            if s.get("auto_restart_enabled") != "1":
                continue
            qmax = int(s.get("queue_maxsize", 5000))
            pct = (self._q.qsize() / qmax * 100) if qmax else 0
            threshold = float(s.get("saturation_pct", 85))
            cooldown = float(s.get("auto_restart_cooldown_sec", 120))
            if pct >= threshold:
                self.stats.saturated = True
                now = time.time()
                if now - self._last_auto_restart >= cooldown:
                    self._last_auto_restart = now
                    # reinicio fuera del monitor thread lock-safe
                    threading.Thread(
                        target=self.restart,
                        kwargs={"reason": f"auto saturación {pct:.0f}%"},
                        daemon=True,
                    ).start()
            else:
                self.stats.saturated = False


# Singleton
engine = UdpEngine()
