"""Conexión MySQL del SISTEMA (host).

Env canónico = mismo que ztrack_mysql :9010:
  HOST, PORT_DB, USER_DB, PASS_DB, DB

Se aceptan aliases MYSQL_* solo como fallback de transición.
"""

from __future__ import annotations

import mysql.connector
from decouple import config


def _first(*vals: str) -> str:
    for v in vals:
        if v is not None and str(v).strip() != "":
            return str(v).strip()
    return ""


def mysql_kwargs() -> dict:
    host = _first(
        config("HOST", default=""),
        config("MYSQL_HOST", default=""),
        "host.docker.internal",
    )
    user = _first(
        config("USER_DB", default=""),
        config("MYSQL_USER", default=""),
        "ztrack2023",
    )
    passwd = _first(
        config("PASS_DB", default=""),
        config("MYSQL_PASSWORD", default=""),
        "lpmp2018",
    )
    database = _first(
        config("DB", default=""),
        config("MYSQL_DATABASE", default=""),
        "zgroupztrack",
    )
    port = int(
        _first(
            config("PORT_DB", default=""),
            config("MYSQL_PORT", default=""),
            "3306",
        )
    )
    return {
        "host": host,
        "user": user,
        "passwd": passwd,
        "database": database,
        "port": port,
        "connection_timeout": int(config("DB_CONNECT_TIMEOUT", default=config("MYSQL_CONNECT_TIMEOUT", default="8"))),
    }


def build_db_url() -> str:
    """SQLAlchemy URL alineada al env canónico."""
    explicit = config("DB_URL", default="")
    if explicit:
        return explicit
    kw = mysql_kwargs()
    return (
        f"mysql+mysqlconnector://{kw['user']}:{kw['passwd']}"
        f"@{kw['host']}:{kw['port']}/{kw['database']}"
    )


def connect_mysql(**overrides):
    kw = mysql_kwargs()
    kw.update(overrides)
    return mysql.connector.connect(**kw)


def check_mysql() -> tuple[bool, str]:
    try:
        conn = connect_mysql()
        try:
            cur = conn.cursor()
            cur.execute("SELECT 1")
            cur.fetchone()
            cur.close()
        finally:
            conn.close()
        return True, "ok"
    except Exception as e:
        return False, str(e)
