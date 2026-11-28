import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')

import django
django.setup()

from django.contrib.auth import get_user_model
from django.db import connection

TABLA_PERMISOS_USUARIO = get_user_model()._meta.get_field('user_permissions').remote_field.through._meta.db_table

TABLAS = (
    'cotizacion_am_ia_mensajeiaam',
    'cotizacion_am_ia_conversacioniaam',
    'cotizacion_am_ia_documentoragaseguradoraam',
    'cotizacion_am_ia_ragaseguradoraam',
)

with connection.cursor() as cur:
    existentes = set(connection.introspection.table_names())
    for tabla in TABLAS:
        if tabla not in existentes:
            print('  ya no estaba: {}'.format(tabla))
            continue
        cur.execute('SELECT count(*) FROM "{}"'.format(tabla))
        filas = cur.fetchone()[0]
        if filas:
            print('  OJO: {} tiene {} fila(s), no se borra'.format(tabla, filas))
            continue
        cur.execute('DROP TABLE "{}" CASCADE'.format(tabla))
        print('  borrada: {}'.format(tabla))

    cur.execute("DELETE FROM django_migrations WHERE app = 'cotizacion_am_ia'")
    print('  migraciones desregistradas: {}'.format(cur.rowcount))

    cur.execute("""
        SELECT id FROM auth_permission WHERE content_type_id IN (
            SELECT id FROM django_content_type WHERE app_label = 'cotizacion_am_ia')
    """)
    permisos = [r[0] for r in cur.fetchall()]
    if permisos:
        marcas = ','.join(['%s'] * len(permisos))
        cur.execute('DELETE FROM auth_group_permissions WHERE permission_id IN ({})'.format(marcas), permisos)
        print('  quitados de grupos: {}'.format(cur.rowcount))
        cur.execute('DELETE FROM "{}" WHERE permission_id IN ({})'.format(
            TABLA_PERMISOS_USUARIO, marcas), permisos)
        print('  quitados de usuarios: {}'.format(cur.rowcount))
        cur.execute('DELETE FROM auth_permission WHERE id IN ({})'.format(marcas), permisos)
        print('  permisos borrados: {}'.format(cur.rowcount))

    cur.execute("DELETE FROM django_content_type WHERE app_label = 'cotizacion_am_ia'")
    print('  content types borrados: {}'.format(cur.rowcount))

restantes = [t for t in connection.introspection.table_names() if 'cotizacion_am_ia' in t]
print('  tablas restantes de la app:', restantes or 'ninguna')
