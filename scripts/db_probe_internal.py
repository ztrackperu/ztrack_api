#!/usr/bin/env python3
"""
Probe interno (desde DENTRO del contenedor): distingue
  - RED: TCP no llega al mongod/mysqld del host (Connection refused / timeout)
  - AUTH: TCP OK pero credenciales / privilegios fallan
  - DB: conecta pero la base/colección esperada no existe o está vacía de forma sospechosa

Uso en el servidor (sin salir a Internet):
  docker exec ztrack_api python /ztrack_api/scripts/db_probe_internal.py
  # o, si aún no está en la imagen:
  docker cp scripts/db_probe_internal.py ztrack_api:/tmp/db_probe_internal.py
  docker exec ztrack_api python /tmp/db_probe_internal.py

No imprime passwords. Clasifica el fallo.
"""
from __future__ import annotations

import os
import socket
import sys
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse


def _redact_mongo_uri(uri: str) -> str:
    if "@" not in uri:
        return uri
    try:
        scheme, rest = uri.split("://", 1)
        _, hostpart = rest.rsplit("@", 1)
        return f"{scheme}://***@{hostpart}"
    except Exception:
        return "***"


def _parse_mongo_host_port(uri: str) -> Tuple[str, int, bool]:
    """host, port, has_credentials"""
    has_cred = "@" in uri.split("://", 1)[-1]
    # pymongo URIs: mongodb://[user:pass@]host:port[/db]
    raw = uri
    if "://" in raw:
        raw = raw.split("://", 1)[1]
    if "@" in raw:
        raw = raw.split("@", 1)[1]
    raw = raw.split("/", 1)[0]
    # host puede ser IPv6 entre []
    if raw.startswith("["):
        host, _, port_s = raw[1:].partition("]")
        port_s = port_s.lstrip(":").split("?")[0] or "27017"
        return host, int(port_s or 27017), has_cred
    if ":" in raw:
        host, port_s = raw.rsplit(":", 1)
        return host, int(port_s.split("?")[0]), has_cred
    return raw, 27017, has_cred


def tcp_probe(host: str, port: int, timeout: float = 3.0) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "target": f"{host}:{port}",
        "tcp": "fail",
        "error": None,
        "resolved": [],
    }
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        out["resolved"] = sorted({f"{i[4][0]}" for i in infos})
    except Exception as e:
        out["error"] = f"DNS: {type(e).__name__}: {e}"
        return out

    last_err = None
    for fam, _, _, _, sockaddr in infos:
        s = socket.socket(fam, socket.SOCK_STREAM)
        s.settimeout(timeout)
        try:
            s.connect(sockaddr)
            out["tcp"] = "ok"
            out["connected_via"] = sockaddr[0]
            s.close()
            return out
        except Exception as e:
            last_err = f"{type(e).__name__}: {e}"
        finally:
            try:
                s.close()
            except Exception:
                pass
    out["error"] = last_err
    return out


def classify_mongo_exception(exc: BaseException) -> str:
    msg = str(exc).lower()
    name = type(exc).__name__
    if "auth" in msg or "authentication failed" in msg or "bad auth" in msg:
        return "AUTH"
    if "not authorized" in msg or "unauthorized" in msg:
        return "AUTH"
    if "connection refused" in msg or errno_111(msg):
        return "RED"
    if "timed out" in msg or "timeout" in msg or "serverselection" in name.lower():
        # ServerSelectionTimeout suele ser red/bind, no auth
        if "auth" in msg:
            return "AUTH"
        return "RED"
    if "nodename nor servname" in msg or "name or service not known" in msg:
        return "RED"
    return "OTRO"


def errno_111(msg: str) -> bool:
    return "errno 111" in msg or "[errno 111]" in msg


def classify_mysql_exception(exc: BaseException) -> str:
    msg = str(exc)
    # 2003 = can't connect; 1045 = access denied (login); 1044 = access denied to DB
    if "(2003," in msg or "Can't connect" in msg or "Connection refused" in msg:
        return "RED"
    if "(1045," in msg or "(1044," in msg or "Access denied" in msg:
        return "AUTH"
    if "timed out" in msg.lower() or "timeout" in msg.lower():
        return "RED"
    return "OTRO"


def probe_mongo(uri: str, db_name: str, extra_hosts: Optional[List[str]] = None) -> Dict[str, Any]:
    host, port, has_cred = _parse_mongo_host_port(uri)
    result: Dict[str, Any] = {
        "service": "mongo",
        "uri": _redact_mongo_uri(uri),
        "database": db_name,
        "has_credentials_in_uri": has_cred,
        "tcp_configured_host": tcp_probe(host, port),
        "tcp_candidates": [],
        "pymongo": None,
        "veredicto": None,
        "detalle": None,
    }

    candidates = []
    for h in [host, "host.docker.internal", "172.17.0.1", "192.168.1.30", "127.0.0.1"]:
        if h and h not in candidates:
            candidates.append(h)
    if extra_hosts:
        for h in extra_hosts:
            if h and h not in candidates:
                candidates.append(h)

    for h in candidates:
        result["tcp_candidates"].append(tcp_probe(h, port))

    try:
        from pymongo import MongoClient
    except ImportError:
        result["veredicto"] = "OTRO"
        result["detalle"] = "pymongo no instalado en esta imagen"
        return result

    try:
        client = MongoClient(uri, serverSelectionTimeoutMS=5000)
        try:
            client.admin.command("ping")
            cols = client[db_name].list_collection_names()
            result["pymongo"] = {
                "ping": "ok",
                "db_exists_or_created_on_write": True,
                "collections_count": len(cols),
                "sample_collections": cols[:8],
            }
            if len(cols) == 0 and db_name not in client.list_database_names():
                result["veredicto"] = "DB"
                result["detalle"] = (
                    f"TCP+auth OK pero la BD '{db_name}' no aparece / sin colecciones. "
                    "Revisa BD_DETAILS vs nombre real en el mongod del host."
                )
            else:
                result["veredicto"] = "OK"
                result["detalle"] = "Mongo alcanzable y usable con la URI actual"
        finally:
            client.close()
    except Exception as e:
        kind = classify_mongo_exception(e)
        result["pymongo"] = {"error": f"{type(e).__name__}: {e}"}
        result["veredicto"] = kind
        if kind == "RED":
            result["detalle"] = (
                "No hay camino TCP al mongod desde el contenedor (bindIp / host mal). "
                "En zgroupserver mongod suele escuchar solo 127.0.0.1 y 192.168.1.30 — "
                "host.docker.internal (gateway Docker) NO está en ese bind → Connection refused. "
                "Prueba MONGO_DETAILS=mongodb://192.168.1.30:27017"
            )
        elif kind == "AUTH":
            result["detalle"] = (
                "TCP llegó al mongod pero falló autenticación/autorización. "
                "Revisa user/pass en MONGO_DETAILS (o si el server exige auth y la URI va sin credenciales)."
            )
        else:
            result["detalle"] = str(e)
    return result


def probe_mysql() -> Dict[str, Any]:
    host = os.getenv("HOST") or os.getenv("MYSQL_HOST") or "host.docker.internal"
    port = int(os.getenv("PORT_DB") or os.getenv("MYSQL_PORT") or "3306")
    user = os.getenv("USER_DB") or os.getenv("MYSQL_USER") or ""
    password = os.getenv("PASS_DB") or os.getenv("MYSQL_PASSWORD") or ""
    database = os.getenv("DB") or os.getenv("MYSQL_DATABASE") or ""

    result: Dict[str, Any] = {
        "service": "mysql",
        "host": host,
        "port": port,
        "user_set": bool(user),
        "password_set": bool(password),
        "database": database,
        "tcp_configured_host": tcp_probe(host, port),
        "tcp_candidates": [],
        "mysql": None,
        "veredicto": None,
        "detalle": None,
    }
    for h in [host, "host.docker.internal", "172.17.0.1", "192.168.1.30", "127.0.0.1"]:
        result["tcp_candidates"].append(tcp_probe(h, port))

    try:
        import mysql.connector
    except ImportError:
        # pymysql fallback
        try:
            import pymysql as mysql_connector_mod  # type: ignore

            conn = mysql_connector_mod.connect(
                host=host,
                port=port,
                user=user,
                password=password,
                database=database or None,
                connect_timeout=5,
            )
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
                    cur.fetchone()
                result["mysql"] = {"ping": "ok"}
                result["veredicto"] = "OK"
                result["detalle"] = "MySQL alcanzable con USER_DB/PASS_DB/DB actuales"
            finally:
                conn.close()
            return result
        except Exception as e:
            kind = classify_mysql_exception(e)
            result["mysql"] = {"error": f"{type(e).__name__}: {e}"}
            result["veredicto"] = kind
            result["detalle"] = _mysql_detalle(kind, e)
            return result

    try:
        conn = mysql.connector.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            database=database or None,
            connection_timeout=5,
        )
        try:
            cur = conn.cursor()
            cur.execute("SELECT 1")
            cur.fetchone()
            cur.close()
            result["mysql"] = {"ping": "ok"}
            result["veredicto"] = "OK"
            result["detalle"] = "MySQL alcanzable con USER_DB/PASS_DB/DB actuales"
        finally:
            conn.close()
    except Exception as e:
        kind = classify_mysql_exception(e)
        result["mysql"] = {"error": f"{type(e).__name__}: {e}"}
        result["veredicto"] = kind
        result["detalle"] = _mysql_detalle(kind, e)
    return result


def _mysql_detalle(kind: str, e: BaseException) -> str:
    if kind == "RED":
        return (
            "No hay camino TCP a MySQL del host desde el contenedor "
            "(mysqld no escucha en la IP que ve Docker, o puerto cerrado)."
        )
    if kind == "AUTH":
        return (
            "TCP OK pero Access denied: usuario/clave incorrectos o sin GRANT "
            "sobre la BD (1045 login / 1044 database)."
        )
    return str(e)


def main() -> int:
    import json

    mongo_uri = os.getenv("MONGO_DETAILS", "mongodb://host.docker.internal:27017")
    db_name = os.getenv("BD_DETAILS") or os.getenv("BD_DETAILS_API") or "ZTRACK_API"

    report = {
        "container_hostname": socket.gethostname(),
        "mongo": probe_mongo(mongo_uri, db_name),
        "mysql": probe_mysql(),
    }

    # Resumen corto para logs
    print("=== ZTRACK DB PROBE (interno contenedor) ===")
    print(f"host={report['container_hostname']}")
    print(
        f"MONGO veredicto={report['mongo']['veredicto']} | {report['mongo']['detalle']}"
    )
    print(
        f"MYSQL veredicto={report['mysql']['veredicto']} | {report['mysql']['detalle']}"
    )
    print("--- JSON ---")
    print(json.dumps(report, indent=2, default=str))

    # exit 0 solo si mongo OK (crítico del stack api); mysql puede degradar
    return 0 if report["mongo"]["veredicto"] == "OK" else 1


if __name__ == "__main__":
    sys.exit(main())
