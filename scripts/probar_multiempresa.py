import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')

import django
django.setup()

import logging
from django.db import transaction
from django.test import Client

logging.disable(logging.CRITICAL)

from autenticacion.models import Usuario
from cotizador_am.models import AseguradoraAM, CotizacionAM
from seguridad.models import Empresa


def linea(texto, ok=None):
    marca = '' if ok is None else ('  OK ' if ok else '  FALLA ')
    print('  {}{}'.format(texto, marca))


with transaction.atomic():
    principal = Empresa.objects.filter(es_principal=True).first()

    otra = Empresa.objects.create(
        nombre='Broker Prueba', subdominio='prueba', documento='1790099999001',
        modo_resolucion='subdominio', activa=True)
    propia = Empresa.objects.create(
        nombre='Broker Dominio', documento='1790088888001',
        modo_resolucion='dominio', dominio_propio='broker.ejemplo.com', activa=True)

    print('\n== 1. Resolucion por host ==')
    c = Client()
    casos = [
        ('localhost', principal.nombre),
        ('prueba.localhost', otra.nombre),
        ('broker.ejemplo.com', propia.nombre),
        ('desconocido.com', principal.nombre),
    ]
    for host, esperado in casos:
        r = c.get('/', HTTP_HOST=host)
        resuelta = getattr(r.wsgi_request, 'empresa', None)
        nombre = resuelta.nombre if getattr(resuelta, 'pk', None) else '(ninguna)'
        linea('{:<22} -> {:<20} (esperado {})'.format(host, nombre, esperado),
              nombre == esperado)

    print('\n== 2. Alcance por empresa ==')
    if True:
        for emp in (principal, otra):
            CotizacionAM.todos.create(empresa=emp)
        total = CotizacionAM.todos.count()
        linea('cotizaciones creadas (2, una por empresa): total en base = {}'.format(total))

        from core.custom_middleware import EmpresaMiddleware
        for host, emp in (('localhost', principal), ('prueba.localhost', otra)):
            peticion = c.get('/', HTTP_HOST=host).wsgi_request
            from core.custom_middleware import _local
            _local.request = peticion
            visibles = CotizacionAM.objects.count()
            propias = CotizacionAM.todos.filter(empresa=emp).count()
            _local.request = None
            linea('{:<22} ve {} cotizacion(es), tiene {}'.format(host, visibles, propias),
                  visibles == propias)

    print('\n== 3. Dueno del portal ==')
    admin = Usuario.objects.filter(is_superuser=True).first()
    duenio = (Usuario.objects.filter(is_active=True, empresa_propia__isnull=True)
              .exclude(pk=admin.pk).first()) or admin
    otra.usuario = duenio
    otra.save()
    otra.refresh_from_db()
    linea('{} queda a nombre de {}'.format(otra.nombre, duenio),
          otra.usuario_id == duenio.pk)

    print('\n== 4. Pantallas con la empresa resuelta ==')
    c2 = Client()
    c2.force_login(admin)
    for ruta in ('/panel/', '/seguridad/tenants/', '/cotizar/'):
        r = c2.get(ruta, HTTP_HOST='prueba.localhost', follow=True)
        linea('{:<22} -> {}'.format(ruta, r.status_code), r.status_code == 200)

    transaction.set_rollback(True)
    print('\n  (todo revertido: la base queda como estaba)')
