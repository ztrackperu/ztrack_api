import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Preferir volumen Docker /data (UDP_DATA_DIR); fallback local ./data
DATA_DIR = os.environ.get("UDP_DATA_DIR") or os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "gateway.db")

# Web panel
WEB_HOST = os.environ.get("UDP_WEB_HOST", "0.0.0.0")
WEB_PORT = int(os.environ.get("UDP_WEB_PORT", "7111"))
SECRET_KEY = os.environ.get("UDP_SECRET_KEY", "udp-gateway-proyecto-2026-change-me")

# Defaults (sobrescribibles en BD)
DEFAULTS = {
    "udp_bind_ip": "0.0.0.0",
    "udp_port": "5050",
    "udp_buffer": "4096",
    "queue_maxsize": "5000",
    "worker_count": "4",
    "http_timeout": "3",
    "http_retries": "3",
    "retry_backoff_sec": "1.5",
    "frame_log_limit": "2000",
    "saturation_pct": "85",
    "auto_restart_enabled": "0",
    "auto_restart_cooldown_sec": "120",
    "udp_reply_enabled": "1",
    "reply_default": "ok",
    "udp_reply_mode": "immediate",  # immediate | after_http
}

ADMIN_USER = "admin"
ADMIN_PASS = "Proyecto2026!"
