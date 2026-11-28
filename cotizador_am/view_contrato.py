# -*- coding: utf-8 -*-
"""PDF del contrato para el cliente: /cotizar/contrato/?id=<token>&cp=<pk>

Mismo enlace firmado que la emisión: sin login, acotado a la cotización del token y a la
empresa del dominio. Si la cotización ya se emitió, el contrato lleva el número de póliza.
"""
import logging

from django.http import HttpResponse, HttpResponseForbidden

from cotizador_am.funciones_cotizador_am import cotimedica_habilitado_required
from cotizador_am.view_emitir_cliente import _resolver_plan

logger = logging.getLogger(__name__)


@cotimedica_habilitado_required
def contrato_view(request):
    from cotizador_am.contrato import generar_contrato_pdf

    cp, err = _resolver_plan(request, request.GET.get('id'), request.GET.get('cp'))
    if err:
        return HttpResponseForbidden(err)
    emision = cp.cotizacion.emision_vigente()
    try:
        pdf, nombre = generar_contrato_pdf(request, cp, emision)
    except Exception:
        logger.exception('contrato_view: no se pudo generar el contrato cp=%s', cp.pk)
        return HttpResponse('No se pudo generar el contrato. Intente de nuevo.', status=500)
    respuesta = HttpResponse(pdf, content_type='application/pdf')
    respuesta['Content-Disposition'] = f'inline; filename="{nombre}"'
    return respuesta
