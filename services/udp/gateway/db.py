import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone

from werkzeug.security import generate_password_hash

from . import config

_lock = threading.RLock()


def _utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


@contextmanager
def connect():
    os.makedirs(config.DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        with _lock:
            yield conn
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    with connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS users (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                username      TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at    TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS routes (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                name        TEXT NOT NULL,
                prefix      TEXT NOT NULL,
                match_extra TEXT DEFAULT '',
                url         TEXT NOT NULL,
                profile     TEXT NOT NULL DEFAULT 'raw_data',
                is_mirror   INTEGER NOT NULL DEFAULT 0,
                enabled     INTEGER NOT NULL DEFAULT 1,
                priority    INTEGER NOT NULL DEFAULT 100,
                timeout_sec REAL,
                notes       TEXT DEFAULT '',
                updated_at  TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS frame_log (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                ts          TEXT NOT NULL,
                client_ip   TEXT,
                client_port INTEGER,
                raw         TEXT,
                cleaned     TEXT,
                prefix      TEXT,
                status      TEXT,
                detail      TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_frame_log_id ON frame_log(id DESC);
            """
        )

        for key, value in config.DEFAULTS.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)",
                (key, value),
            )

        row = conn.execute(
            "SELECT id FROM users WHERE username = ?", (config.ADMIN_USER,)
        ).fetchone()
        if not row:
            conn.execute(
                "INSERT INTO users(username, password_hash, created_at) VALUES (?, ?, ?)",
                (
                    config.ADMIN_USER,
                    generate_password_hash(config.ADMIN_PASS),
                    _utc_now(),
                ),
            )

        count = conn.execute("SELECT COUNT(*) AS c FROM routes").fetchone()["c"]
        if count == 0:
            _seed_routes(conn)


def _seed_routes(conn):
    now = _utc_now()
    seeds = [
        # Mirrors globales (siempre, si enabled)
        (
            "ServerWindows local",
            "*",
            "",
            "http://192.168.1.30:9101/ServerWindows/",
            "mirror_procede",
            1,
            1,
            10,
            "Mirror local (legacy API_URL2)",
        ),
        (
            "ServerWindows remoto",
            "*",
            "",
            "http://161.132.53.51:9101/ServerWindows/",
            "mirror_procede",
            1,
            1,
            11,
            "Mirror remoto (legacy API_URL3)",
        ),
        # Específicos
        (
            "Vitícola ZGRU721*",
            "*",
            "ZGRU7213000,ZGRU7217000,ZGRU7216000,ZGRU7215000,ZGRU7214000",
            "http://161.132.206.104:9020/maduradores/viticola/",
            "viticola",
            0,
            1,
            20,
            "Match por ID de contenedor en campo [2]",
        ),
        (
            "Wonderful 1CR*",
            "1CR",
            "1CR,1CR1,1CR2,1CR3",
            "http://161.132.206.104:9020/maduradores/Wonderful/",
            "raw_data",
            0,
            1,
            30,
            "",
        ),
        (
            "Túnel Hortifruit",
            "TUNEL",
            "HORTIFRUIT:1A",
            "http://161.132.206.104:9020/tunel/Hortifruit",
            "raw_data",
            0,
            1,
            40,
            "Requiere evaluador[2]=HORTIFRUIT:1A",
        ),
        (
            "Túnel 1TC2",
            "1TC2",
            "",
            "http://161.132.206.104:9020/maduradores/Tunel/",
            "raw_data",
            0,
            1,
            50,
            "",
        ),
        (
            "Genset 1B50",
            "1B50",
            "",
            "http://161.132.206.104/ztotal/api/genset/genset1.php",
            "genset_1b50",
            0,
            1,
            60,
            "",
        ),
        (
            "Reefer 1B01",
            "1B01",
            "",
            "http://161.132.206.104/ztotal/api/reefer/",
            "reefer_1b01",
            0,
            1,
            70,
            "",
        ),
        (
            "Genset 1B19",
            "1B19",
            "",
            "http://161.132.206.104/ztotal/api/genset/genset1.php",
            "genset_1b19",
            0,
            1,
            80,
            "",
        ),
        (
            "Madurador 1B02",
            "1B02",
            "",
            "http://161.132.206.104/ztotal/api/madurador/",
            "madurador_1b02",
            0,
            1,
            90,
            "",
        ),
        (
            "Madurador 1B92",
            "1B92",
            "",
            "http://161.132.206.104/ztotal/api/madurador/",
            "madurador_1b92",
            0,
            1,
            100,
            "",
        ),
        (
            "Madurador 1BA2",
            "1BA2",
            "",
            "http://161.132.206.104/ztotal/api/madurador/",
            "madurador_1ba2",
            0,
            1,
            110,
            "",
        ),
        (
            "Madurador 1BZ2",
            "1BZ2",
            "",
            "http://161.132.206.104/ztotal/api/madurador/",
            "madurador_1ba2",
            0,
            1,
            111,
            "",
        ),
        (
            "Madurador 1BC2",
            "1BC2",
            "",
            "http://161.132.206.104/ztotal/api/madurador/",
            "madurador_1bc2",
            0,
            1,
            120,
            "",
        ),
        (
            "Prueba 1B30",
            "1B30",
            "",
            "http://localhost/ztrack1/api/prueba/",
            "prueba_1b30",
            0,
            0,
            130,
            "Deshabilitado por defecto (localhost)",
        ),
        (
            "Com Genset 2F",
            "2F",
            "",
            "http://localhost/ztrack3/api/c_genset/",
            "genset_parts",
            0,
            0,
            140,
            "Deshabilitado por defecto",
        ),
        (
            "Partes Genset 1B",
            "1B",
            "",
            "http://localhost/ztrack3/api/p_genset/",
            "genset_parts_1b",
            0,
            0,
            150,
            "Deshabilitado por defecto",
        ),
        (
            "ENEL 1C",
            "1C",
            "",
            "http://localhost/ztrack1/api/enel/index.php",
            "enel_1c",
            0,
            0,
            160,
            "Deshabilitado por defecto",
        ),
    ]
    for name, prefix, extra, url, profile, mirror, enabled, prio, notes in seeds:
        conn.execute(
            """
            INSERT INTO routes(name, prefix, match_extra, url, profile, is_mirror,
                               enabled, priority, notes, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (name, prefix, extra, url, profile, mirror, enabled, prio, notes, now),
        )


# ---------- settings ----------

def get_setting(key, default=None):
    with connect() as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        if row:
            return row["value"]
        return config.DEFAULTS.get(key, default)


def get_settings():
    with connect() as conn:
        rows = conn.execute("SELECT key, value FROM settings ORDER BY key").fetchall()
        data = dict(config.DEFAULTS)
        data.update({r["key"]: r["value"] for r in rows})
        return data


def set_setting(key, value):
    with connect() as conn:
        conn.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        )


def set_settings(mapping: dict):
    with connect() as conn:
        for key, value in mapping.items():
            conn.execute(
                "INSERT INTO settings(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value)),
            )


# ---------- users ----------

def get_user(username):
    with connect() as conn:
        return conn.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()


# ---------- routes ----------

def list_routes():
    with connect() as conn:
        return conn.execute(
            "SELECT * FROM routes ORDER BY priority ASC, id ASC"
        ).fetchall()


def get_route(route_id):
    with connect() as conn:
        return conn.execute(
            "SELECT * FROM routes WHERE id = ?", (route_id,)
        ).fetchone()


def create_route(data: dict):
    with connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO routes(name, prefix, match_extra, url, profile, is_mirror,
                               enabled, priority, timeout_sec, notes, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["name"],
                data["prefix"],
                data.get("match_extra", ""),
                data["url"],
                data.get("profile", "raw_data"),
                int(data.get("is_mirror", 0)),
                int(data.get("enabled", 1)),
                int(data.get("priority", 100)),
                data.get("timeout_sec"),
                data.get("notes", ""),
                _utc_now(),
            ),
        )
        return cur.lastrowid


def update_route(route_id, data: dict):
    with connect() as conn:
        conn.execute(
            """
            UPDATE routes SET
                name=?, prefix=?, match_extra=?, url=?, profile=?,
                is_mirror=?, enabled=?, priority=?, timeout_sec=?, notes=?,
                updated_at=?
            WHERE id=?
            """,
            (
                data["name"],
                data["prefix"],
                data.get("match_extra", ""),
                data["url"],
                data.get("profile", "raw_data"),
                int(data.get("is_mirror", 0)),
                int(data.get("enabled", 1)),
                int(data.get("priority", 100)),
                data.get("timeout_sec"),
                data.get("notes", ""),
                _utc_now(),
                route_id,
            ),
        )


def delete_route(route_id):
    with connect() as conn:
        conn.execute("DELETE FROM routes WHERE id = ?", (route_id,))


def enabled_routes():
    with connect() as conn:
        return conn.execute(
            "SELECT * FROM routes WHERE enabled = 1 ORDER BY priority ASC, id ASC"
        ).fetchall()


# ---------- frame log ----------

def insert_frame(client_ip, client_port, raw, cleaned, prefix, status, detail=""):
    limit = int(get_setting("frame_log_limit", "2000"))
    with connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO frame_log(ts, client_ip, client_port, raw, cleaned, prefix, status, detail)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                _utc_now(),
                client_ip,
                client_port,
                raw,
                cleaned,
                prefix,
                status,
                detail,
            ),
        )
        frame_id = cur.lastrowid
        # recorta historial
        conn.execute(
            """
            DELETE FROM frame_log WHERE id NOT IN (
                SELECT id FROM frame_log ORDER BY id DESC LIMIT ?
            )
            """,
            (limit,),
        )
        return frame_id


def recent_frames(since_id=0, limit=100):
    with connect() as conn:
        if since_id:
            rows = conn.execute(
                """
                SELECT * FROM frame_log WHERE id > ?
                ORDER BY id ASC LIMIT ?
                """,
                (since_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM frame_log ORDER BY id DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
            rows = list(reversed(rows))
        return rows


def clear_frames():
    with connect() as conn:
        conn.execute("DELETE FROM frame_log")
