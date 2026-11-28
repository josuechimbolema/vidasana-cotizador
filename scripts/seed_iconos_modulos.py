"""Pone el icono de los modulos del sidebar que no lo tienen.

Los que ya tienen uno cargado no se tocan: esto solo llena los vacios. Sin icono
propio el panel y el sidebar caen al ico del sitio, que se ve igual en todos.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')

import django
django.setup()

from seguridad.models import Modulo

ICONOS = {
    '/area-geografica/pais/':            'fas fa-earth-americas',
    '/area-geografica/provincia/':       'fas fa-map',
    '/area-geografica/ciudad/':          'fas fa-city',
    '/autenticacion/usuario/':           'fas fa-user-shield',
    '/autenticacion/personas/':          'fas fa-user-tie',
    '/seguridad/grupo/':                 'fas fa-user-lock',
    '/seguridad/modulogrupo/':           'fas fa-layer-group',
    '/seguridad/modulo/urls/':           'fas fa-link',
    '/seguridad/arbol-de-url/':          'fas fa-sitemap',
    '/seguridad/arbol-de-grupos-url/':   'fas fa-diagram-project',
    '/seguridad/auditoria/':             'fas fa-clipboard-list',
    '/seguridad/configuracion/':         'fas fa-gear',
    '/seguridad/terminosycondiciones/':  'fas fa-file-contract',
    '/seguridad/crons/':                 'fas fa-clock',
    '/seguridad/databasebackup/':        'fas fa-database',
    '/seguridad/webpush-broadcast/':     'fas fa-bell',
    '/seguridad/tenants/':              'fas fa-building',
    '/cotimedica/admin/catalogo/':       'fas fa-book-medical',
    '/cotimedica/admin/cotizaciones/':   'fas fa-file-invoice-dollar',
    '/cotimedica/admin/emisiones/':      'fas fa-file-signature',
    '/cotimedica/admin/trazabilidad/':   'fas fa-route',
}

if __name__ == '__main__':
    puestos, ya_tenian, sin_mapear = 0, 0, []
    for modulo in Modulo.objects.filter(status=True).order_by('url'):
        if (modulo.icono or '').strip():
            ya_tenian += 1
            continue
        icono = ICONOS.get(modulo.url)
        if not icono:
            sin_mapear.append(modulo.url)
            continue
        modulo.icono = icono
        modulo.save()
        puestos += 1
        print('  {:<44} {}'.format(modulo.url, icono))

    print('  puestos: {} | ya tenian: {}'.format(puestos, ya_tenian))
    if sin_mapear:
        print('  sin mapear (agregar al diccionario): {}'.format(', '.join(sin_mapear)))
