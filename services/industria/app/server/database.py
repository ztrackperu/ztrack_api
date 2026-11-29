"""MongoDB del HOST del sistema (no un Mongo dentro del contenedor)."""

from __future__ import annotations

import logging

import motor.motor_asyncio
from decouple import config
from pymongo import MongoClient

log = logging.getLogger("ztrack.industria.db")

MONGO_DETAILS = config(
    "MONGO_DETAILS", default="mongodb://host.docker.internal:27017"
)
# Producción: la BD ya existe como ZTRACK_INDUSTRIA (Mongo es case-sensitive en el nombre).
BD_DETAILS = config("BD_DETAILS", default="ZTRACK_INDUSTRIA")

client = motor.motor_asyncio.AsyncIOMotorClient(
    MONGO_DETAILS,
    serverSelectionTimeoutMS=int(config("MONGO_TIMEOUT_MS", default="5000")),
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
    """Ping síncrono a Mongo del host (para healthcheck / watchdog)."""
    try:
        sync = MongoClient(
            MONGO_DETAILS,
            serverSelectionTimeoutMS=int(config("MONGO_TIMEOUT_MS", default="5000")),
        )
        try:
            sync.admin.command("ping")
            # comprueba que la BD es alcanzable
            sync[BD_DETAILS].list_collection_names()
        finally:
            sync.close()
        return True, "ok"
    except Exception as e:
        return False, str(e)
