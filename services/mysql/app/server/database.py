"""Pool MySQL con recreación ante fallos (MySQL del host, no del contenedor)."""

from __future__ import annotations

import logging
import threading
from contextlib import contextmanager

import pymysql

# Compatibilidad con código que hace `import MySQLdb` / DictCursor
pymysql.install_as_MySQLdb()
import MySQLdb  # noqa: E402  — tras install_as_MySQLdb

from dbutils.pooled_db import PooledDB
from decouple import config

log = logging.getLogger("ztrack.db")

_pool = None
_pool_lock = threading.RLock()

_db_port = int(config("PORT_DB", default="3306"))


def _db_config() -> dict:
    return {
        "host": config("HOST"),
        "user": config("USER_DB"),
        "passwd": config("PASS_DB"),
        "db": config("DB"),
        "port": _db_port,
        "charset": "utf8mb4",
        "connect_timeout": int(config("DB_CONNECT_TIMEOUT", default="5")),
    }


def _create_pool() -> PooledDB:
    cfg = _db_config()
    log.info(
        "Creando pool MySQL host=%s port=%s db=%s",
        cfg["host"],
        cfg["port"],
        cfg["db"],
    )
    # blocking=False: si el pool está saturado falla rápido (no cuelga el worker).
    # connect_timeout en cfg evita hangs largos al abrir socket MySQL.
    return PooledDB(
        creator=MySQLdb,
        maxconnections=int(config("DB_MAX_CONNECTIONS", default="32")),
        mincached=0,
        maxcached=8,
        blocking=False,
        ping=1,
        **cfg,
    )


def init_pool(force: bool = False):
    """Inicializa o recrea el pool de conexiones."""
    global _pool
    with _pool_lock:
        if _pool is not None and not force:
            return _pool
        if _pool is not None:
            try:
                _pool.close()
            except Exception:
                pass
            _pool = None
        _pool = _create_pool()
        return _pool


def get_pool() -> PooledDB:
    with _pool_lock:
        if _pool is None:
            return init_pool()
        return _pool


def reset_pool():
    """Fuerza recrear el pool (tras caída de MySQL del sistema)."""
    return init_pool(force=True)


@contextmanager
def get_connection():
    """Entrega una conexión del pool; la devuelve al salir del bloque."""
    conn = None
    try:
        try:
            conn = get_pool().connection()
        except Exception:
            reset_pool()
            conn = get_pool().connection()
        yield conn
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def check_db() -> tuple[bool, str]:
    """Ping simple a MySQL del host. Retorna (ok, mensaje)."""
    try:
        with get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute("SELECT 1")
                cursor.fetchone()
            finally:
                cursor.close()
        return True, "ok"
    except Exception as e:
        return False, str(e)
