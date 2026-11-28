# -*- coding: utf-8 -*-
"""Sugerencias del saludo: lo que el cliente PUEDE preguntar según lo que de
verdad está cargado (documentos del RAG de sus aseguradoras + coberturas de
sus planes). Así el asistente nunca ofrece un tema del que no sabe nada.
"""
import re

from django.db.models.functions import Substr

from ia.am.herramientas import _nombre_plan, _planes
from ia.am.voz.herramientas import _num

CHARS_TEXTO_DOCUMENTO = 2000
_TEMAS_CONOCIMIENTO = (
    (r'red|hospital|cl[ií]nic|prestador', '¿Qué hospitales o clínicas tengo?'),
    (r'farmac', '¿Qué farmacias puedo usar?'),
    (r'matern|embaraz|parto', '¿Qué cubre la maternidad?'),
    (r'domicilio', '¿Tengo médico a domicilio?'),
    (r'terapia', '¿Me cubre terapia física?'),
    (r'dental|odont', '¿Qué incluye el plan dental?'),
)


def temas_sugeridos(cotizacion, maximo=6, pantalla=None):
    """Preguntas que la voz sugiere, según el objetivo de la pantalla: cotizar,
    ajustar la cotización, comparar planes, conocer el plan elegido o emitir."""
    from ia.am.pantallas import COTIZAR, ENVIADA, PANTALLAS
    from ia.models import DocumentoRagAseguradora
    from cotizador_am.models import CoberturaPlanAM
    fijos = PANTALLAS.get(pantalla, {}).get('temas')
    if fijos:
        return fijos[:maximo]
    if cotizacion is None:
        return PANTALLAS[COTIZAR]['temas'][:maximo]
    planes = _planes(cotizacion)
    if not planes:
        return []
    if pantalla == ENVIADA:
        elegidos = [cp for cp in planes if cp.seleccionado] or planes
        if len({cp.plan_id for cp in elegidos}) == 1:
            temas = ['¿Qué cubre mi plan?', '¿Mi plan tiene deducible?']
        else:
            temas = ['¿Qué cubre cada plan de mi cotización?', '¿Cuál de mis planes tiene deducible?']
        temas.append('¿Cuánto debo esperar para usarlo?')
        if any(cp.aseguradora and cp.aseguradora.modo_cotizacion == 'API' for cp in elegidos):
            temas.append('¿Cómo lo emito en línea?')
        planes = elegidos
    else:
        temas = ['¿Cuánto cuesta cada plan?', '¿En qué se diferencian los planes?']
        mas_caro = max(planes, key=lambda cp: _num(cp.prima_mensual))
        temas.append('¿El %s tiene deducible?' % _nombre_plan(mas_caro))
        temas.append('¿Qué pasa con mis preexistencias?')
    aseguradoras = {cp.aseguradora_id for cp in planes if cp.aseguradora_id}
    textos = []
    # Solo la descripción y el inicio del texto, recortado en la base: los
    # documentos del RAG pueden ser condiciones generales enteras.
    for descripcion, inicio in (DocumentoRagAseguradora.objects
                                .filter(status=True, rag__status=True, rag__aseguradora_id__in=aseguradoras)
                                .annotate(inicio=Substr('texto', 1, CHARS_TEXTO_DOCUMENTO))
                                .values_list('descripcion', 'inicio')):
        textos.append(descripcion or '')
        textos.append(inicio or '')
    for cob in CoberturaPlanAM.objects.filter(
            status=True, plan_id__in={cp.plan_id for cp in planes}).only('categoria', 'nombre'):
        textos.append('%s %s' % (cob.categoria, cob.nombre))
    bolsa = ' '.join(textos)
    for patron, pregunta in _TEMAS_CONOCIMIENTO:
        if re.search(patron, bolsa, re.I):
            temas.append(pregunta)
    return temas[:maximo]


def disparador_saludo(temas, continuar=False):
    """Texto que dispara el saludo. Si el cliente ya conversó (por chat o en
    otra llamada) no se presenta de nuevo: retoma lo que venían hablando."""
    from ia.am.voz.prompts import DISPARADOR_CONTINUAR_VOZ, DISPARADOR_SALUDO_VOZ
    lista = '; '.join(t.strip('¿?') for t in temas) or 'precios, deducibles y coberturas'
    plantilla = DISPARADOR_CONTINUAR_VOZ if continuar else DISPARADOR_SALUDO_VOZ
    return plantilla.format(temas=lista)
