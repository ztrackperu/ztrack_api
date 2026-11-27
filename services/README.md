# Servicios asimilados en `ztrack_api`

Este directorio contiene el código operativo de los proyectos que antes vivían como carpetas hermanas. **`ztrack_api` es el proyecto definitivo**: un solo `docker compose` levanta todo.

| Carpeta | Puerto(s) | Origen histórico | Rol |
|---------|-----------|------------------|-----|
| `mysql/` | **9010** | `../ztrack_mysql` | Usuarios + contenedores live (MySQL host) |
| `mongodb/` | **9020** | `../ztrack_mongodb` | Homologación maduradores/StarCool (Mongo+MySQL host) |
| `industria/` | **9040** | `../ztrack_industria` | Sensores de suelo (Mongo host) |
| `udp/` | **7111** + **5050/udp** | `../udp` | Gateway UDP → HTTP hacia `:9020` |
| `../app/` | **9112** | (núcleo api) | Comandos, Maersk, recetas, control |

## Cómo levantar

```bash
cd ztrack_api
cp -n .env.example .env   # ajustar HOST / MONGO_DETAILS / PASS_DB
docker compose up -d --build
```

## Nota sobre carpetas hermanas

Las carpetas `linux/ztrack_mysql`, `linux/ztrack_mongodb`, `linux/ztrack_industria`, `linux/udp` pueden quedar como **copia histórica / backup**. El build y la operación deben hacerse **solo** desde `ztrack_api/services/*` y `ztrack_api/app`.
