"""Mongo + MySQL del HOST. MySQL env canónico = :9010 (HOST/USER_DB/PASS_DB/DB/PORT_DB)."""

from __future__ import annotations

import logging

import motor.motor_asyncio
from decouple import config
from pymongo import MongoClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.ext.declarative import declarative_base

from server.generico.mysql_env import build_db_url, check_mysql, mysql_kwargs

log = logging.getLogger("ztrack.mongo.db")

DB_URL = build_db_url()
engine = create_engine(DB_URL, echo=config("SQL_ECHO", default="0") == "1", pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

MONGO_DETAILS = config("MONGO_DETAILS", default="mongodb://host.docker.internal:27017")
MONGO_TIMEOUT_MS = int(config("MONGO_TIMEOUT_MS", default="5000"))

client = motor.motor_asyncio.AsyncIOMotorClient(
    MONGO_DETAILS,
    serverSelectionTimeoutMS=MONGO_TIMEOUT_MS,
)


def check_mongo() -> tuple[bool, str]:
    try:
        sync = MongoClient(MONGO_DETAILS, serverSelectionTimeoutMS=MONGO_TIMEOUT_MS)
        try:
            sync.admin.command("ping")
        finally:
            sync.close()
        return True, "ok"
    except Exception as e:
        return False, str(e)


def mysql_host_label() -> str:
    return mysql_kwargs().get("host", "")
