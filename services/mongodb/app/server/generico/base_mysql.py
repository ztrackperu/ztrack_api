"""Conexión MySQL lazy del host (sin conectar al importar el módulo)."""

from server.generico.mysql_env import connect_mysql

_db_connection_mysql = None


def get_db_connection_mysql():
    """Obtiene/renueva conexión bajo demanda."""
    global _db_connection_mysql
    try:
        if _db_connection_mysql is None or not _db_connection_mysql.is_connected():
            _db_connection_mysql = connect_mysql()
    except Exception:
        _db_connection_mysql = connect_mysql()
    return _db_connection_mysql


# Alias legacy: no conectar al import; solo proxy callable vía get_
db_connection_mysql = None
