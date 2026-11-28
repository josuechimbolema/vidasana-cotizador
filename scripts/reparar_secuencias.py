# -*- coding: utf-8 -*-
"""Pone al dia las secuencias de PostgreSQL que quedaron atras del max(id).

Cuando una tabla se siembra con ids explicitos —un dump restaurado, un import de
catalogo— la secuencia no avanza con las filas. La siguiente alta pide el id 3, la
fila 3 ya existe y PostgreSQL corta con «duplicate key value violates unique
constraint». En la pantalla eso sale como «Intente nuevamente», y no hay forma de
crear un registro nuevo en esa tabla.

Recorre TODAS las tablas con secuencia y solo toca las que estan atrasadas.
Idempotente: la segunda corrida no encuentra nada.

Uso:
    python scripts/reparar_secuencias.py --dry-run
    python scripts/reparar_secuencias.py
"""
import argparse
import os
import sys
from pathlib import Path

import django

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')
django.setup()

from django.db import connection

CON_SECUENCIA = """
SELECT c.relname, a.attname,
       pg_get_serial_sequence(quote_ident(c.relname), a.attname)
FROM pg_class c
JOIN pg_attribute a ON a.attrelid = c.oid
WHERE c.relkind = 'r' AND a.attnum > 0 AND NOT a.attisdropped
  AND pg_get_serial_sequence(quote_ident(c.relname), a.attname) IS NOT NULL
  AND c.relnamespace = 'public'::regnamespace
ORDER BY c.relname;
"""

parser = argparse.ArgumentParser()
parser.add_argument('--dry-run', action='store_true', help='solo informa, no escribe')
args = parser.parse_args()

arregladas = 0
with connection.cursor() as cur:
    cur.execute(CON_SECUENCIA)
    for tabla, columna, secuencia in cur.fetchall():
        cur.execute('SELECT COALESCE(MAX({}), 0) FROM {}'.format(columna, tabla))
        maximo = cur.fetchone()[0]
        cur.execute('SELECT last_value, is_called FROM {}'.format(secuencia))
        ultimo, fue_usada = cur.fetchone()
        proximo = ultimo + 1 if fue_usada else ultimo
        if proximo > maximo:
            continue
        arregladas += 1
        print('  %-42s max(id)=%-7s proxima era %-7s -> %s' % (tabla, maximo, proximo, maximo + 1))
        if not args.dry_run:
            cur.execute("SELECT setval(%s, %s, true)", [secuencia, maximo])

print('%s: %d secuencia(s).' % ('Simulacion' if args.dry_run else 'Actualizadas', arregladas))
