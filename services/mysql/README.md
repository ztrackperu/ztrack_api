# ztrack_mysql — API FastAPI + MySQL (host)

Integración ZTRACK: usuarios y contenedores/telemetría sobre **MySQL del sistema**.  
Puerto: **9010**.

## Docker (recomendado)

MySQL **no** va dentro de Docker. Ver guía completa en [`DOCKER.md`](DOCKER.md).

```bash
cp .env.example .env   # configurar USER_DB, PASS_DB, DB
docker compose up -d --build
```

- API: http://localhost:9010  
- Serial: http://localhost:9010/serial  
- Health: http://localhost:9010/health  
- Reinicio manual: `POST /admin/restart` con header `X-Restart-Token`

## Local (sin Docker)

```bash
python3 -m venv myTest && source myTest/bin/activate
pip install -r requirements.txt
cp .env.example .env   # HOST=127.0.0.1
python app/main.py
```

Variables: `HOST`, `USER_DB`, `PASS_DB`, `DB` (python-decouple).

## Reinicio ante fallos

- Automático: watchdog de MySQL + contador de errores 5xx → `os._exit` → Docker relanza el contenedor.
- Voluntad del usuario: `POST /admin/restart` o `docker compose restart`.
