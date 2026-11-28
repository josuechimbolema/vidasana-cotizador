"""Paquete admin_views.

Cada submódulo expone su(s) view(s); este __init__ las re-exporta para que
`from cotizador_am.admin_views import xxx_view` siga funcionando como antes.
"""
from cotizador_am.admin_views.catalogo import catalogo_view
from cotizador_am.admin_views.clientes import clientes_admin_view
from cotizador_am.admin_views.cotizaciones import (cotizaciones_admin_view,
                                                   cotizaciones_listas_view,
                                                   cotizaciones_pendientes_view,
                                                   cotizaciones_archivadas_view)
from cotizador_am.admin_views.emisiones import emisiones_admin_view

__all__ = [
    'catalogo_view',
    'clientes_admin_view',
    'cotizaciones_admin_view',
    'cotizaciones_listas_view',
    'cotizaciones_pendientes_view',
    'cotizaciones_archivadas_view',
    'emisiones_admin_view',
]
