# -*- coding: utf-8 -*-
"""Elimina de Postgres las tablas que quedaron sin modelo Django.

Son restos de las apps `agents_ai` (via LangChain) y `crm`/`facturacion`, borradas
al recortar backmanageria: la tabla siguio en la base con sus FKs, estorbando el
borrado de usuarios y ensuciando el inventario del esquema.

NO toca `seguridad_empresa` ni ninguna tabla con modelo: la lista es explicita y
antes de cada DROP se verifica que la tabla siga huerfana.

Respalda el contenido en backups/tablas_huerfanas_<ts>.sql antes de borrar.
Idempotente: las que ya no existen se saltan.
"""
import datetime
import os
import sys
from pathlib import Path

import django

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')
django.setup()

from django.apps import apps
from django.db import connection

TABLAS = [
    'message_store',
    'facturacion_compra',
    'facturacion_consumidor',
    'facturacion_empresa',
    'facturacion_movimiento',
    'facturacion_plan',
    'facturacion_wallet',
]

MODELADAS = {m._meta.db_table for m in apps.get_models()}


def existe(tabla):
    with connection.cursor() as c:
        c.execute("""SELECT 1 FROM information_schema.tables
                     WHERE table_schema = 'public' AND table_name = %s""", [tabla])
        return c.fetchone() is not None


def respaldar(tablas, ruta):
    with open(ruta, 'w', encoding='utf-8') as f:
        f.write('-- Respaldo de tablas huerfanas antes del DROP (%s)\n\n'
                % datetime.datetime.now().isoformat(timespec='seconds'))
        for t in tablas:
            with connection.cursor() as c:
                c.execute('SELECT * FROM "%s"' % t)
                cols = [d[0] for d in c.description]
                filas = c.fetchall()
            f.write('-- %s (%d filas)\n' % (t, len(filas)))
            for fila in filas:
                valores = ', '.join(
                    'NULL' if v is None else "'" + str(v).replace("'", "''") + "'"
                    for v in fila
                )
                f.write('INSERT INTO %s (%s) VALUES (%s);\n' % (t, ', '.join(cols), valores))
            f.write('\n')


presentes = []
for t in TABLAS:
    if t in MODELADAS:
        print('  SALTADA (tiene modelo Django):', t)
        continue
    if not existe(t):
        print('  SALTADA (ya no existe):', t)
        continue
    presentes.append(t)

if not presentes:
    print('Nada que hacer.')
    raise SystemExit(0)

ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
ruta = str(BASE_DIR / 'backups' / ('tablas_huerfanas_%s.sql' % ts))
respaldar(presentes, ruta)
print('Respaldo ->', ruta, '(%.1f KB)' % (os.path.getsize(ruta) / 1024.0))

with connection.cursor() as c:
    for t in presentes:
        c.execute('DROP TABLE IF EXISTS "%s" CASCADE' % t)
        print('  eliminada:', t)

print('OK - %d tablas huerfanas eliminadas' % len(presentes))
