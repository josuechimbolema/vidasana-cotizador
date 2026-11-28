# -*- coding: utf-8 -*-
"""Trae de PRODUCCION las credenciales de la API de Vida Buena, en SOLO LECTURA.

La sesion se abre readonly: cualquier INSERT, UPDATE o DDL falla por diseno.

Busca las claves VIDA_BUENA_AM.* en la tabla de credenciales de broktech y las deja
en la ConfiguracionCredenciales de este proyecto, como filas GLOBALES (empresa NULL).
Las credenciales nunca van en este archivo: se pasan por variables de entorno.

Uso (bash):
    PGHOST=<IP-DEL-SERVIDOR> PGDATABASE=broktech PGUSER=postgres PGPASSWORD='...' \
        python scripts/traer_credenciales_vida_buena.py

    --aplicar   escribe en la base local (sin el flag solo muestra lo que encontro)
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')

import django
django.setup()

import psycopg2

PATRONES = ('VIDA_BUENA', 'VIDABUENA', 'VIDA BUENA')


def _tablas_candidatas(cur):
    cur.execute("""
        SELECT table_name FROM information_schema.tables
        WHERE table_schema = 'public'
          AND (table_name ILIKE '%credencial%' OR table_name ILIKE '%configuracion%')
        ORDER BY table_name
    """)
    return [r[0] for r in cur.fetchall()]


def _columnas(cur, tabla):
    cur.execute("""
        SELECT column_name, data_type FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = %s
        ORDER BY ordinal_position
    """, [tabla])
    return cur.fetchall()


def buscar(cur):
    hallazgos = []
    for tabla in _tablas_candidatas(cur):
        cols = _columnas(cur, tabla)
        textuales = [c for c, t in cols if t in ('character varying', 'text')]
        if not textuales:
            continue
        condiciones = ' OR '.join(
            '"{}"::text ILIKE %s'.format(c) for c in textuales for _ in [0])
        valores = []
        for c in textuales:
            valores.append('%VIDA%BUENA%')
        try:
            cur.execute('SELECT * FROM "{}" WHERE {} LIMIT 40'.format(tabla, condiciones), valores)
        except Exception as ex:
            print('  {:<42} no consultable ({})'.format(tabla, str(ex)[:40]))
            continue
        filas = cur.fetchall()
        if not filas:
            continue
        nombres = [d[0] for d in cur.description]
        print('\n  == {} : {} fila(s) ==".'.replace('".', '').format(tabla, len(filas)))
        for fila in filas:
            registro = dict(zip(nombres, fila))
            hallazgos.append((tabla, registro))
            resumen = {k: v for k, v in registro.items()
                       if v not in (None, '') and not isinstance(v, (bytes, memoryview))}
            print('     {}'.format({k: (str(v)[:70]) for k, v in list(resumen.items())[:8]}))
    return hallazgos


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--aplicar', action='store_true')
    args = ap.parse_args()

    faltan = [v for v in ('PGHOST', 'PGDATABASE', 'PGUSER', 'PGPASSWORD') if not os.environ.get(v)]
    if faltan:
        raise SystemExit('faltan variables de entorno: {}'.format(', '.join(faltan)))

    cn = psycopg2.connect(
        host=os.environ['PGHOST'], dbname=os.environ['PGDATABASE'],
        user=os.environ['PGUSER'], password=os.environ['PGPASSWORD'],
        port=os.environ.get('PGPORT', '5432'), connect_timeout=15)
    cn.set_session(readonly=True)
    print('  conectado a {} ({}) en SOLO LECTURA'.format(
        os.environ['PGDATABASE'], os.environ['PGHOST']))

    with cn.cursor() as cur:
        hallazgos = buscar(cur)
    cn.close()

    if not hallazgos:
        print('\n  no se encontro ninguna credencial de Vida Buena en produccion')
        return

    if not args.aplicar:
        print('\n  (solo lectura: use --aplicar para escribirlas en la base local)')
        return

    from seguridad.models import ConfiguracionCredenciales
    escritas = 0
    for _tabla, registro in hallazgos:
        clave = registro.get('clave')
        valor = registro.get('valor')
        if not clave or valor in (None, ''):
            continue
        _fila, creada = ConfiguracionCredenciales.todos.update_or_create(
            clave=clave, empresa=None,
            defaults={
                'aseguradora': registro.get('aseguradora') or 'VIDA_BUENA_AM',
                'valor': valor,
                'es_secreto': 'token' in clave.lower() or 'key' in clave.lower(),
                'descripcion': registro.get('descripcion') or '',
                'status': True,
            })
        escritas += 1
        print('  {} {} ({} caracteres)'.format(
            'creada     ' if creada else 'actualizada', clave, len(valor)))
    print('\n  {} credencial(es) global(es) en la base local'.format(escritas))


if __name__ == '__main__':
    main()
