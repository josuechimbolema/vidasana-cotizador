# -*- coding: utf-8 -*-
"""Trae de PRODUCCION las credenciales de APIs registradas en broktech, en SOLO LECTURA.

Es el hermano general de `traer_credenciales_vida_buena.py`: aquel busca a tientas las
filas de Vida Buena; este lee la tabla `seguridad_configuracioncredenciales` completa y
deja aca las MISMAS claves que el broker tenia registradas en mgaseguros.

La sesion contra produccion se abre readonly: cualquier INSERT, UPDATE o DDL falla por
diseno. Las credenciales de la base de produccion nunca van en este archivo: se pasan
por variables de entorno.

Diferencias de modelo entre los dos proyectos, que este script traduce:

    mgaseguros                          backcotizador
    ---------------------------------   ---------------------------------
    columna `tenant_id` (tenant.Schema) columna `empresa_id` (seguridad.Empresa)
    aseguradora: ZURICH, AIG, CHUBB...  aseguradora: VIDA_BUENA | GENERAL

El destino por defecto es GLOBAL (empresa NULL), que es como se resuelven las claves
cuando el broker no tiene fila propia. Con --empresa la fila se guarda para ese broker.

Uso (PowerShell):
    $env:PGHOST='<IP-DEL-SERVIDOR>'; $env:PGDATABASE='broktech'
    $env:PGUSER='postgres'; $env:PGPASSWORD='...'
    .venv/Scripts/python.exe scripts/traer_credenciales_produccion.py

Uso (bash):
    PGHOST=<IP-DEL-SERVIDOR> PGDATABASE=broktech PGUSER=postgres PGPASSWORD='...' \
        python scripts/traer_credenciales_produccion.py --aplicar

Flags:
    --aplicar            escribe en la base local (sin el flag solo muestra lo que hay)
    --todas              trae TODAS las claves, no solo las que este proyecto consume
    --empresa <valor>    guarda las filas para ese broker (id, subdominio o nombre)
    --claves a,b,c       trae solo esas claves
    --pisar              sobreescribe filas locales que ya tienen valor

Idempotente: se puede correr las veces que haga falta.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')

import django
django.setup()

import psycopg2

TABLA = 'seguridad_configuracioncredenciales'

# Claves que ESTE proyecto lee (grep de get_credencial). Lo demas es herencia de
# mgaseguros: aca no hay Zurich, AIG, Generali, Chubb, Sur ni Atlantida.
CLAVES_QUE_USA_ESTE_PROYECTO = (
    'VIDA_BUENA_AM.Host',
    'VIDA_BUENA_AM.Token',
    'CONSULTA_CEDULA.URL',
    'CONSULTA_CEDULA.USUARIO',
    'CONSULTA_CEDULA.PASSWORD',
    'URL_CONSULTA.URL',
    'URL_CONSULTA.HEADERS',
)


def mask(valor):
    v = str(valor or '')
    if not v:
        return '(vacio)'
    if len(v) <= 8:
        return '******'
    return v[:4] + '******' + v[-4:]


def normalizar_aseguradora(valor):
    """El catalogo de aca tiene dos opciones (core.constantes): VIDA_BUENA y GENERAL."""
    v = (valor or '').upper()
    return 'VIDA_BUENA' if 'VIDA' in v else 'GENERAL'


def _esquemas_con_la_tabla(cur):
    cur.execute("""
        SELECT table_schema FROM information_schema.tables
        WHERE table_name = %s AND table_schema NOT LIKE 'pg\\_%%'
          AND table_schema <> 'information_schema'
        ORDER BY (table_schema <> 'public'), table_schema
    """, [TABLA])
    filas = cur.fetchall()
    if not filas:
        raise SystemExit('  la base no tiene la tabla {}: revise PGDATABASE'.format(TABLA))
    return [r[0] for r in filas]


def _columnas(cur, esquema):
    cur.execute("""
        SELECT column_name FROM information_schema.columns
        WHERE table_schema = %s AND table_name = %s
    """, [esquema, TABLA])
    return set(r[0] for r in cur.fetchall())


def leer_produccion(cur, claves):
    """Filas activas con valor, de todos los esquemas donde exista la tabla."""
    encontradas = []
    for esquema in _esquemas_con_la_tabla(cur):
        cols = _columnas(cur, esquema)
        tiene_tenant = 'tenant_id' in cols
        select = 'aseguradora, clave, valor, descripcion, es_secreto{}'.format(
            ', tenant_id' if tiene_tenant else '')
        sql = "SELECT {} FROM \"{}\".\"{}\" WHERE status = true AND valor <> ''".format(
            select, esquema, TABLA)
        params = []
        if claves:
            sql += ' AND clave = ANY(%s)'
            params.append(list(claves))
        sql += ' ORDER BY clave'
        cur.execute(sql, params)
        for fila in cur.fetchall():
            registro = {
                'esquema': esquema,
                'aseguradora': fila[0],
                'clave': (fila[1] or '').strip(),
                'valor': (fila[2] or '').strip(),
                'descripcion': fila[3] or '',
                'es_secreto': bool(fila[4]),
                'tenant_id': fila[5] if tiene_tenant else None,
            }
            if registro['clave'] and registro['valor']:
                encontradas.append(registro)
    return encontradas


def resolver_empresa(valor):
    from seguridad.models import Empresa
    if not valor:
        return None
    qs = Empresa.todos.all() if hasattr(Empresa, 'todos') else Empresa.objects.all()
    obj = qs.filter(subdominio=valor).first()
    if obj is None and str(valor).isdigit():
        obj = qs.filter(pk=int(valor)).first()
    if obj is None:
        obj = qs.filter(nombre__iexact=valor).first()
    if obj is None:
        raise SystemExit('  no existe una empresa "{}" (por id, subdominio o nombre)'.format(valor))
    return obj


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--aplicar', action='store_true')
    ap.add_argument('--todas', action='store_true')
    ap.add_argument('--pisar', action='store_true')
    ap.add_argument('--empresa', default='')
    ap.add_argument('--claves', default='')
    args = ap.parse_args()

    faltan = [v for v in ('PGHOST', 'PGDATABASE', 'PGUSER', 'PGPASSWORD') if not os.environ.get(v)]
    if faltan:
        raise SystemExit('faltan variables de entorno: {}'.format(', '.join(faltan)))

    if args.claves.strip():
        claves = tuple(c.strip() for c in args.claves.split(',') if c.strip())
    elif args.todas:
        claves = ()
    else:
        claves = CLAVES_QUE_USA_ESTE_PROYECTO

    cn = psycopg2.connect(
        host=os.environ['PGHOST'], dbname=os.environ['PGDATABASE'],
        user=os.environ['PGUSER'], password=os.environ['PGPASSWORD'],
        port=os.environ.get('PGPORT', '5432'), connect_timeout=15)
    cn.set_session(readonly=True)
    print('  conectado a {} ({}) en SOLO LECTURA'.format(
        os.environ['PGDATABASE'], os.environ['PGHOST']))
    with cn.cursor() as cur:
        filas = leer_produccion(cur, claves)
    cn.close()

    if not filas:
        print('\n  produccion no tiene ninguna credencial activa con valor{}'.format(
            '' if args.todas else ' entre las claves que usa este proyecto'))
        return

    empresa = resolver_empresa(args.empresa.strip())
    destino = ('empresa {} ({})'.format(empresa.pk, empresa.nombre) if empresa
               else 'GLOBAL (todas las empresas)')
    print('\n  {} credencial(es) en produccion, destino: {}\n'.format(len(filas), destino))
    for r in filas:
        print('  [{:<11}] {:<28} = {:<22} (tenant_id={}, esquema={})'.format(
            normalizar_aseguradora(r['aseguradora']), r['clave'],
            mask(r['valor']) if r['es_secreto'] else r['valor'][:22],
            r['tenant_id'], r['esquema']))

    if not args.aplicar:
        print('\n  (solo lectura: use --aplicar para escribirlas en la base local)')
        return

    from seguridad.models import ConfiguracionCredenciales
    creadas, actualizadas, saltadas = 0, 0, 0
    for r in filas:
        fila = ConfiguracionCredenciales.todos.filter(clave=r['clave'], empresa=empresa).first()
        if fila is not None and (fila.valor or '').strip() and not args.pisar:
            saltadas += 1
            print('  saltada     {} (ya tiene valor local; use --pisar)'.format(r['clave']))
            continue
        if fila is None:
            fila = ConfiguracionCredenciales(clave=r['clave'], empresa=empresa)
            creadas += 1
        else:
            actualizadas += 1
        fila.aseguradora = normalizar_aseguradora(r['aseguradora'])
        fila.valor = r['valor']
        fila.descripcion = fila.descripcion or r['descripcion']
        fila.es_secreto = r['es_secreto']
        fila.status = True
        fila.save()
        print('  guardada    {} ({} caracteres)'.format(r['clave'], len(r['valor'])))

    from seguridad.funciones_credenciales_api import invalidar_cache_credencial
    for r in filas:
        invalidar_cache_credencial(r['clave'], empresa)

    print('\n  {} creada(s), {} actualizada(s), {} saltada(s)'.format(
        creadas, actualizadas, saltadas))
    print('  revisar en /seguridad/credenciales/')


if __name__ == '__main__':
    main()
