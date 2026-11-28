# -*- coding: utf-8 -*-
"""URLs publicas del cotizador de asistencia medica."""
from django.urls import path

from .view_cotienviada import cotienviada_view
from .view_cotizar import cotizar_view
from .view_emitir_cliente import emitir_cliente_view
from .view_planes import planes_view
from .view_webhook_pago import webhook_pago_view
from .view_mis_cotizaciones import mis_cotizaciones_view
from .view_mis_cotizaciones import mis_cotizaciones_view
from .view_contrato import contrato_view

urlpatterns = [
    path('', cotizar_view, name='cotizador_am_paso1'),
    path('planes/', planes_view, name='cotizador_am_paso2'),
    # La pagina que le llega al cliente por correo: resuelve la cotizacion por el
    # token firmado que viaja en ?id=. Faltaba rutear, y por eso nadie noto que la
    # vista reventaba con un import roto.
    path('cotienviada/', cotienviada_view, name='cotizador_am_enviada'),
    # Emision en linea del cliente. La vista existia y nunca se ruteo: el boton
    # "Ir a emitir" de la cotizacion apunta aca, en el dominio del asesor.
    path('emitir/', emitir_cliente_view, name='cotizador_am_emitir'),
    # Aviso de la aseguradora cuando el cliente paga (webhook, sin sesion).
    path('webhook/pago/', webhook_pago_view, name='cotizador_am_webhook_pago'),
    path('mis-cotizaciones/', mis_cotizaciones_view, name='cotizador_am_mis_cotizaciones'),
    path('mis-cotizaciones/', mis_cotizaciones_view, name='cotizador_am_mis_cotizaciones'),
    path('contrato/', contrato_view, name='cotizador_am_contrato'),
]