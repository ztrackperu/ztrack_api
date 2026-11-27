"""Log propio del contenedor (SQLite en volumen) — procesos y rutas ejecutadas."""

from __future__ import annotations

import json
import os
import queue
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from decouple import config

_BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "data"))
DATA_DIR = config("SERIAL_DATA_DIR", default=_BASE if not os.path.exists("/.dockerenv") else "/data")
DB_PATH = os.path.join(DATA_DIR, "serial_log.db")

_lock = threading.RLock()
_listeners: list[Callable[[dict], None]] = []


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


@contextmanager
def _conn():
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    try:
        with _lock:
            yield conn
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_serial_db():
    with _conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS process_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                method TEXT,
                path TEXT,
                route_tag TEXT,
                status INTEGER,
                duration_ms REAL,
                client_ip TEXT,
                request_preview TEXT,
                response_preview TEXT,
                error TEXT,
                ok INTEGER DEFAULT 1
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_process_log_ts ON process_log(ts DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_process_log_path ON process_log(path)"
        )


def add_listener(cb: Callable[[dict], None]):
    _listeners.append(cb)


def remove_listener(cb: Callable[[dict], None]):
    if cb in _listeners:
        _listeners.remove(cb)


def _notify(event: dict):
    for cb in list(_listeners):
        try:
            cb(event)
        except Exception:
            pass


def insert_log(
    *,
    method: str,
    path: str,
    route_tag: str = "",
    status: int = 0,
    duration_ms: float = 0,
    client_ip: str = "",
    request_preview: str = "",
    response_preview: str = "",
    error: str = "",
    ok: bool = True,
) -> int:
    ts = _utc_now()
    with _conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO process_log(
                ts, method, path, route_tag, status, duration_ms,
                client_ip, request_preview, response_preview, error, ok
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ts,
                method,
                path,
                route_tag,
                status,
                duration_ms,
                client_ip,
                (request_preview or "")[:4000],
                (response_preview or "")[:4000],
                (error or "")[:2000],
                1 if ok else 0,
            ),
        )
        # conservar historial amplio pero acotado
        limit = int(config("SERIAL_LOG_MAX", default="50000"))
        conn.execute(
            """
            DELETE FROM process_log WHERE id NOT IN (
                SELECT id FROM process_log ORDER BY id DESC LIMIT ?
            )
            """,
            (limit,),
        )
        row_id = cur.lastrowid

    event = {
        "type": "log",
        "id": row_id,
        "ts": ts,
        "method": method,
        "path": path,
        "route_tag": route_tag,
        "status": status,
        "duration_ms": duration_ms,
        "client_ip": client_ip,
        "request_preview": (request_preview or "")[:500],
        "response_preview": (response_preview or "")[:500],
        "error": error,
        "ok": ok,
    }
    _notify(event)
    return row_id


def query_logs(
    *,
    limit: int = 100,
    offset: int = 0,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    path_contains: Optional[str] = None,
    only_errors: bool = False,
) -> list[dict]:
    sql = "SELECT * FROM process_log WHERE 1=1"
    params: list[Any] = []
    if date_from:
        sql += " AND ts >= ?"
        params.append(date_from)
    if date_to:
        sql += " AND ts <= ?"
        params.append(date_to)
    if path_contains:
        sql += " AND path LIKE ?"
        params.append(f"%{path_contains}%")
    if only_errors:
        sql += " AND (ok = 0 OR status >= 400)"
    sql += " ORDER BY id DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    with _conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def count_logs(
    *,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    path_contains: Optional[str] = None,
    only_errors: bool = False,
) -> int:
    sql = "SELECT COUNT(*) AS c FROM process_log WHERE 1=1"
    params: list[Any] = []
    if date_from:
        sql += " AND ts >= ?"
        params.append(date_from)
    if date_to:
        sql += " AND ts <= ?"
        params.append(date_to)
    if path_contains:
        sql += " AND path LIKE ?"
        params.append(f"%{path_contains}%")
    if only_errors:
        sql += " AND (ok = 0 OR status >= 400)"
    with _conn() as conn:
        return int(conn.execute(sql, params).fetchone()["c"])


def clear_logs():
    with _conn() as conn:
        conn.execute("DELETE FROM process_log")


def route_tag_from_path(path: str) -> str:
    p = path.strip("/")
    if not p:
        return "root"
    first = p.split("/")[0]
    mapping = {
        "maduradores": "maduradores",
        "tunel": "tunel",
        "starcool": "starcool",
        "starcoolapi": "starcoolapi",
        "simular": "simular",
        "nestle": "nestle",
        "industria": "industria",
        "serial": "serial",
        "health": "health",
    }
    return mapping.get(first, first)
