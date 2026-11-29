"""MongoDB + MySQL del HOST. MySQL env canónico = :9010 (HOST/USER_DB/PASS_DB/DB/PORT_DB)."""

from __future__ import annotations

import logging

import motor.motor_asyncio
import mysql.connector
from decouple import config
from pymongo import MongoClient

from server.mysql_config import mysql_connection_config

log = logging.getLogger("ztrack.api.db")

MONGO_DETAILS = config(
    "MONGO_DETAILS", default="mongodb://host.docker.internal:27017"
)
# Producción StarCool/flota: datos en ZTRACK_API (mismo nombre hardcodeado en :9020).
BD_DETAILS = config("BD_DETAILS", default="ZTRACK_API")
MONGO_TIMEOUT_MS = int(config("MONGO_TIMEOUT_MS", default="5000"))

_mysql = mysql_connection_config()
HOST = _mysql["host"]
PORT_DB = _mysql["port"]
USER_DB = _mysql["user"]
PASS_DB = _mysql["passwd"]
DB = _mysql["database"]
# aliases usados por admin/status
MYSQL_HOST = HOST
MYSQL_PORT = PORT_DB
MYSQL_USER = USER_DB
MYSQL_PASSWORD = PASS_DB
MYSQL_DATABASE = DB

client = motor.motor_asyncio.AsyncIOMotorClient(
    MONGO_DETAILS,
    serverSelectionTimeoutMS=MONGO_TIMEOUT_MS,
)
database = client[BD_DETAILS]


def collection(data):
    return database.get_collection(data)


def conexion_externa(data):
    database1 = client["ztrack_ja"]
    return database1.get_collection(data)


def collectionTotal():
    return database.collection_names()


def check_mongo() -> tuple[bool, str]:
    try:
        sync = MongoClient(
            MONGO_DETAILS,
            serverSelectionTimeoutMS=MONGO_TIMEOUT_MS,
        )
        try:
            sync.admin.command("ping")
            sync[BD_DETAILS].list_collection_names()
        finally:
            sync.close()
        return True, "ok"
    except Exception as e:
        return False, str(e)


def check_mysql() -> tuple[bool, str]:
    try:
        conn = mysql.connector.connect(
            **mysql_connection_config(),
            connection_timeout=5,
        )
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


def check_dbs() -> tuple[bool, str]:
    ok_m, msg_m = check_mongo()
    ok_s, msg_s = check_mysql()
    if ok_m and ok_s:
        return True, "mongo+mysql ok"
    parts = []
    if not ok_m:
        parts.append(f"mongo: {msg_m}")
    if not ok_s:
        parts.append(f"mysql: {msg_s}")
    return False, "; ".join(parts)
