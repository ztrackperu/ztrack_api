"""Env MySQL canónico = ztrack_mysql :9010 (HOST/USER_DB/PASS_DB/DB/PORT_DB)."""

from decouple import config


def _first(*vals: str) -> str:
    for v in vals:
        if v is not None and str(v).strip() != "":
            return str(v).strip()
    return ""


def mysql_connection_config():
    return {
        "host": _first(
            config("HOST", default=""),
            config("MYSQL_HOST", default=""),
            "host.docker.internal",
        ),
        "port": int(
            _first(
                config("PORT_DB", default=""),
                config("MYSQL_PORT", default=""),
                "3306",
            )
        ),
        "user": _first(
            config("USER_DB", default=""),
            config("MYSQL_USER", default=""),
            "ztrack2023",
        ),
        "passwd": _first(
            config("PASS_DB", default=""),
            config("MYSQL_PASSWORD", default=""),
            "lpmp2018",
        ),
        "database": _first(
            config("DB", default=""),
            config("MYSQL_DATABASE", default=""),
            "zgroupztrack",
        ),
    }
