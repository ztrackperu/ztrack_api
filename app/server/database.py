"""MongoDB + MySQL del HOST del sistema (no servicios dentro del contenedor)."""

from __future__ import annotations

import logging

import motor.motor_asyncio
import mysql.connector
from decouple import config
from pymongo import MongoClient

log = logging.getLogger("ztrack.api.db")

MONGO_DETAILS = config(
    "MONGO_DETAILS", default="mongodb://host.docker.internal:27017"
)
BD_DETAILS = config("BD_DETAILS", default="integrado")
MONGO_TIMEOUT_MS = int(config("MONGO_TIMEOUT_MS", default="5000"))

MYSQL_HOST = config("MYSQL_HOST", default="host.docker.internal")
MYSQL_PORT = int(config("MYSQL_PORT", default="3306"))
MYSQL_USER = config("MYSQL_USER", default="ztrack2023")
MYSQL_PASSWORD = config("MYSQL_PASSWORD", default="lpmp2018")
MYSQL_DATABASE = config("MYSQL_DATABASE", default="zgroupztrack")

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
    """Ping síncrono a Mongo del host."""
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
    """Ping síncrono a MySQL del host."""
    try:
        conn = mysql.connector.connect(
            host=MYSQL_HOST,
            port=MYSQL_PORT,
            user=MYSQL_USER,
            passwd=MYSQL_PASSWORD,
            database=MYSQL_DATABASE,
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
    """Ambas DBs del host deben responder."""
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
