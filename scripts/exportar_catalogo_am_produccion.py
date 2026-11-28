# -*- coding: utf-8 -*-
"""Trae el catalogo de asistencia medica desde la base de PRODUCCION, en SOLO LECTURA.

Genera el JSON que despues consume `scripts/seed_catalogo_am.py`. La sesion se abre en
modo readonly: cualquier INSERT, UPDATE o DDL falla por diseno.

Exporta CON DATOS solo el catalogo (aseguradoras, planes, coberturas, tarifas, plan dental,
procedimientos y reglas). De cotizaciones y emisiones saca unicamente la estructura y el
conteo: de esas se porto el modelo, no los datos.

Las credenciales NUNCA van en este archivo: se pasan por variables de entorno.

Uso (PowerShell):
    $env:PGHOST='<IP-DEL-SERVIDOR>'; $env:PGDATABASE='broktech'
    $env:PGUSER='postgres'; $env:PGPASSWORD='...'
    python scripts/exportar_catalogo_am_produccion.py

Uso (bash):
    PGHOST=<IP-DEL-SERVIDOR> PGDATABASE=broktech PGUSER=postgres PGPASSWORD='...' \
        python scripts/exportar_catalogo_am_produccion.py

El destino por defecto es seed_data/catalogo_am_produccion.json (carpeta ignorada por git:
son datos de produccion, no codigo).
"""
import argparse
import datetime
import decimal
import json
import os
import sys
from pathlib import Path

import psycopg2

BASE_DIR = Path(__file__).resolve().parent.parent

CATALOGO = [
    'cotizador_am_aseguradoraam',
    'cotizador_am_planam',
    'cotizador_am_coberturaplanam',
    'cotizador_am_tarifaam',
    'cotizador_am_plandentalam',
    'cotizador_am_procedimientodentalam',
    'cotizador_am_reglarecomendacionam',
]

SOLO_ESTRUCTURA = [
    'cotizador_am_cotizacionam',
    'cotizador_am_aseguradocotizacionam',
    'cotizador_am_cotizacionplanam',
    'cotizador_am_emisionam',
    'cotizador_am_emisionapirequestam',
]

parser = argparse.ArgumentParser()
parser.add_argument('--destino', default=str(BASE_DIR / 'seed_data' / 'catalogo_am_produccion.json'))
args = parser.parse_args()

faltan = [v for v in ('PGHOST', 'PGDATABASE', 'PGUSER', 'PGPASSWORD') if not os.environ.get(v)]
if faltan:
    print('Faltan variables de entorno:', ', '.join(faltan))
    sys.exit(1)


def serializable(v):
    if isinstance(v, decimal.Decimal):
        return str(v)
    if isinstance(v, (datetime.datetime, datetime.date, datetime.time)):
        return v.isoformat()
    if isinstance(v, memoryview):
        return None
    return v


cn = psycopg2.connect(
    host=os.environ['PGHOST'], port=os.environ.get('PGPORT', '5432'),
    dbname=os.environ['PGDATABASE'], user=os.environ['PGUSER'],
    password=os.environ['PGPASSWORD'], sslmode='require', connect_timeout=20,
)
cn.set_session(readonly=True, autocommit=True)
c = cn.cursor()


def columnas(tabla):
    c.execute("""SELECT column_name, data_type, is_nullable, character_maximum_length,
                        numeric_precision, numeric_scale, column_default
                 FROM information_schema.columns
                 WHERE table_schema = 'public' AND table_name = %s
                 ORDER BY ordinal_position""", [tabla])
    return [dict(zip(['nombre', 'tipo', 'nulo', 'largo', 'precision', 'escala', 'default'], r))
            for r in c.fetchall()]


def claves_foraneas(tabla):
    c.execute("""SELECT kcu.column_name, ccu.table_name, ccu.column_name
                 FROM information_schema.table_constraints tc
                 JOIN information_schema.key_column_usage kcu
                   ON kcu.constraint_name = tc.constraint_name
                 JOIN information_schema.constraint_column_usage ccu
                   ON ccu.constraint_name = tc.constraint_name
                 WHERE tc.constraint_type = 'FOREIGN KEY'
                   AND tc.table_schema = 'public' AND tc.table_name = %s""", [tabla])
    return [{'columna': a, 'referencia': '%s.%s' % (b, d)} for a, b, d in c.fetchall()]


salida = {
    'generado': datetime.datetime.now().isoformat(timespec='seconds'),
    'origen': '%s / public' % os.environ['PGDATABASE'],
    'catalogo': {},
    'solo_estructura': {},
}

for tabla in CATALOGO:
    cols = columnas(tabla)
    c.execute('SELECT * FROM public."%s" ORDER BY id' % tabla)
    nombres = [d[0] for d in c.description]
    filas = [{n: serializable(v) for n, v in zip(nombres, fila)} for fila in c.fetchall()]
    salida['catalogo'][tabla] = {'columnas': cols, 'fks': claves_foraneas(tabla), 'filas': filas}
    print('  %-42s %4d filas, %2d columnas' % (tabla, len(filas), len(cols)))

for tabla in SOLO_ESTRUCTURA:
    c.execute('SELECT count(*) FROM public."%s"' % tabla)
    cuantas = c.fetchone()[0]
    salida['solo_estructura'][tabla] = {
        'columnas': columnas(tabla), 'fks': claves_foraneas(tabla),
        'filas_en_produccion': cuantas,
    }
    print('  %-42s solo estructura (%d filas en prod, no se traen)' % (tabla, cuantas))

destino = Path(args.destino)
destino.parent.mkdir(parents=True, exist_ok=True)
destino.write_text(json.dumps(salida, ensure_ascii=False, indent=1), encoding='utf-8')
print('OK ->', destino, '(%.1f KB)' % (destino.stat().st_size / 1024.0))
cn.close()
