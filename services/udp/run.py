#!/usr/bin/env python3
"""Arranque del UDP Gateway + panel web :7111."""

from __future__ import annotations

import logging
import sys

from gateway import config, db
from gateway.udp_engine import engine
from gateway.webapp import create_app

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("udp")


def main():
    db.init_db()
    app = create_app()

    try:
        engine.start()
    except OSError as e:
        log.error("No se pudo iniciar UDP (el panel web igual arranca): %s", e)

    log.info(
        "Panel web en http://%s:%s  (user=%s)",
        config.WEB_HOST,
        config.WEB_PORT,
        config.ADMIN_USER,
    )
    # threaded=True: SSE + API + UDP threads conviven
    app.run(
        host=config.WEB_HOST,
        port=config.WEB_PORT,
        debug=False,
        threaded=True,
        use_reloader=False,
    )
    engine.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
