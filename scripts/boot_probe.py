"""Ejecuta db_probe_internal al arranque y escribe en el logger del servicio."""
from __future__ import annotations

import logging
import os
import subprocess
import sys
from typing import Optional

_CANDIDATES = (
    "/probe/db_probe_internal.py",
    "/ztrack_api/scripts/db_probe_internal.py",
    "/tmp/db_probe_internal.py",
)


def run_boot_probe(logger: Optional[logging.Logger] = None) -> int:
    log = logger or logging.getLogger("ztrack.db_probe")
    if os.getenv("RUN_DB_PROBE_ON_START", "1").strip() in ("0", "false", "no"):
        log.info("DB probe al arranque desactivado (RUN_DB_PROBE_ON_START=0)")
        return 0

    script = next((p for p in _CANDIDATES if os.path.isfile(p)), None)
    if not script:
        log.warning("DB probe: script no encontrado en %s", _CANDIDATES)
        return 2

    log.info("=== DB PROBE al arranque (%s) ===", script)
    try:
        proc = subprocess.run(
            [sys.executable, script],
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
    except Exception as e:
        log.error("DB probe falló al ejecutarse: %s", e)
        return 3

    for line in (proc.stdout or "").splitlines():
        log.info("[db-probe] %s", line)
    for line in (proc.stderr or "").splitlines():
        log.warning("[db-probe] %s", line)
    log.info(
        "=== DB PROBE fin exit=%s (OK=0 | RED/AUTH/DB!=0) ===",
        proc.returncode,
    )
    return int(proc.returncode or 0)
