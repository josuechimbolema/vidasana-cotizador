#!/bin/sh
# Arranque del contenedor web: espera a PostgreSQL, migra, prepara estáticos y lanza Gunicorn.
set -e

if [ ! -f /app/credenciales.json ]; then
    echo "ERROR: falta /app/credenciales.json. Genere credenciales.docker.json con crear_entorno_docker.ps1"
    exit 1
fi

echo "Esperando a PostgreSQL..."
python - <<'PY'
import json, time
import psycopg2
c = json.load(open('/app/credenciales.json', encoding='utf-8'))
for intento in range(60):
    try:
        psycopg2.connect(dbname=c['POSTGRES_DBNAME'], user=c.get('POSTGRES_USER', 'postgres'),
                         password=c['POSTGRES_PASSWORD'], host=c['POSTGRES_HOST'],
                         port=c['POSTGRES_PORT']).close()
        print('PostgreSQL listo.')
        break
    except Exception as e:
        time.sleep(2)
else:
    raise SystemExit('PostgreSQL no respondió en 2 minutos.')
PY

if [ "${DJANGO_PREPARAR:-1}" = "1" ]; then
    python manage.py migrate --noinput
    python manage.py createcachetable
    python manage.py collectstatic --noinput
fi

exec "$@"
