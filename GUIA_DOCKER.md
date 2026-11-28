# VidaSana con Docker — guía rápida

## Qué levanta
| Servicio | Qué es | Dirección |
|---|---|---|
| `db` | PostgreSQL 17 | puerto 5433 (HeidiSQL) |
| `web` | Django + Gunicorn | interno |
| `nginx` | Servidor web | http://localhost:8080 |
| `mock` | Aseguradora simulada | http://localhost:8001 |

## Primera vez
```powershell
.\crear_entorno_docker.ps1            # crea credenciales.docker.json y .env
.\respaldar_bd.ps1                    # respalda su base local en backups\vidasana.dump
docker compose up -d db               # solo la base
docker compose exec db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --no-privileges /backups/vidasana.dump'
docker compose up -d --build          # todo lo demás (la primera vez tarda)
docker compose exec -e VIDA_BUENA_HOST=http://mock:8001 web python scripts/activar_emision_demo.py
docker compose restart web
```
Abrir: **http://localhost:8080/cotizar/**

## Uso diario
```powershell
docker compose up -d        # encender
docker compose ps           # ver estado
docker compose logs -f web  # ver errores de Django
docker compose down         # apagar (los datos se conservan)
```

## Después de cambiar código
```powershell
docker compose up -d --build web
```
Si cambió archivos de la carpeta `static/`, borre el volumen de estáticos para que se recargue:
```powershell
docker compose down
docker volume rm backcotizador-master_static
docker compose up -d
```

## Cuidado
- `docker compose down -v` **borra la base de datos** del contenedor.
- `credenciales.docker.json`, `.env` y `backups/` no se suben a GitHub.
