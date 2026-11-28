"""URLs administrativas del cotizador AM (back-office).

Estructura:
  cotizador_am_urls = (..)  ← tuple para el menú (igual patrón que seguridad_urls)
  urlpatterns        ← URLs del módulo

Bajo `/cotimedica/admin/`:
  catalogo/?recurso=aseguradoras|planes|planes_dentales|coberturas|tarifas|procedimientos
  cotizaciones/    ← lista unificada: cada fila es un grupo (titular + acompañantes).

La emision NO se hace desde aca: el boton "Ir a emitir" de cada cotizacion lleva al
cliente al dominio de su asesor (/cotizar/emitir/), que es donde vive el cotizador.
"""
from django.urls import re_path

from cotizador_am.admin_views import (
    catalogo_view,
    cotizaciones_admin_view,
    clientes_admin_view,
    cotizaciones_listas_view,
    cotizaciones_pendientes_view,
    cotizaciones_archivadas_view,
    emisiones_admin_view,
)
from cotizador_am.view_trazabilidad_am import trazabilidad_am_view

# Tuple para el menú (igual que seguridad_urls / chubb / etc.)
cotizador_am_urls = (
    {
        'nombre': 'Catálogo',
        'url': 'catalogo/',
        'vista': catalogo_view,
    },
    {
        'nombre': 'Cotizaciones',
        'url': 'cotizaciones/',
        'vista': cotizaciones_admin_view,
    },
    {
        # Los dos momentos del trabajo del asesor, cada uno con su URL y su entrada
        # de menu: lo que ya se puede emitir y lo que hay que seguir.
        'nombre': 'Cotizaciones Listas',
        'url': 'cotizaciones-listas/',
        'vista': cotizaciones_listas_view,
    },
    {
        'nombre': 'Cotizaciones Pendientes',
        'url': 'cotizaciones-pendientes/',
        'vista': cotizaciones_pendientes_view,
    },
    {
        'nombre': 'Cotizaciones Archivadas',
        'url': 'cotizaciones-archivadas/',
        'vista': cotizaciones_archivadas_view,
    },
    {
        'nombre': 'Emisiones',
        'url': 'emisiones/',
        'vista': emisiones_admin_view,
    },
    {
        # Las personas que cotizan y emiten. No son usuarios del sistema: viven en
        # `cotizador_am.Cliente` y se acotan por `tenant_origen`.
        'nombre': 'Clientes',
        'url': 'clientes/',
        'vista': clientes_admin_view,
    },
    {
        'nombre': 'Trazabilidad',
        'url': 'trazabilidad/',
        'vista': trazabilidad_am_view,
    },
)

urlpatterns = []
for u in cotizador_am_urls:
    urlpatterns.append(re_path(r'^{}$'.format(u['url']), u['vista']))
