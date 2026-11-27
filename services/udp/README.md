# UDP Gateway

Sistema que recibe telemetría por **UDP**, la encola (para no perder tramas si la red satura), la enruta a URLs configurables en **SQLite** y ofrece panel web en el **puerto 7111** (serial en vivo + configuración + reinicio).

El script legado `test1.py` se conserva como referencia; el servicio operativo es `run.py`.

## Arranque

```bash
cd udp
uv venv .venv
uv pip install -r requirements.txt --python .venv/bin/python
source .venv/bin/activate
python run.py
```

- Panel: `http://<host>:7111`
- Login: usuario `admin` / contraseña `Proyecto2026!`
- UDP por defecto: `0.0.0.0:5050` (editable en Configuración; aplicar con reinicio)

Variables opcionales: `UDP_WEB_HOST`, `UDP_WEB_PORT`, `UDP_SECRET_KEY`.

## Qué incluye

| Pieza | Descripción |
|-------|-------------|
| Recepción UDP | Hilo dedicado; no bloquea en HTTP |
| Cola + workers | Varios envíos en paralelo, reintentos y backoff |
| Rutas en BD | Prefijo → URL + perfil de payload; editables en UI |
| Serial | Vista tipo consola (SSE) de tramas RX/TX |
| Reinicio | Manual desde UI; automático si la cola supera el umbral |
| Auth | Login obligatorio para serial y configuración |

Datos: `data/gateway.db`.
