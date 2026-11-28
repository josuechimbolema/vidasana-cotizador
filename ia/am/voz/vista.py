# -*- coding: utf-8 -*-
"""Voz dentro del chat público de ALMA (el cotizador de asistencia médica).

El chat (`view_chat_am.chat_am_view`) despacha aquí las acciones de voz. Las
acciones, sus protecciones y los dos motores (chatbot y Gemini Live) son del
motor de voz común (`ia/voz/vista.py`); aquí solo se dice cómo es este agente:
su perfil, cómo se encuentra su conversación, su pantalla y su chat en modo voz.
"""
from django.http import JsonResponse

from ia.am.pantallas import pantalla_de
from ia.disponibilidad import servicio_bloqueado
from ia.am.voz.perfil import PERFIL_AM
from ia.models import ConfiguracionIAEmpresa
from ia.voz.vista import VistaVoz


def _resolver_conversacion(request):
    from ia.view_chat_am import _resolver_conversacion as resolver
    return resolver(request)


def _config_tenant(request):
    return ConfiguracionIAEmpresa.objects.filter(empresa=request.empresa, status=True).first()


def _rol(request, conversacion):
    from ia.am.pantallas import rol_de
    return rol_de(request, conversacion.cotizacion)


def _preguntar_por_voz(request, conversacion, pregunta):
    """Lo que el cliente dijo, contestado por el MISMO motor del chat en modo voz
    (respuesta corta y hablable). SSE: el navegador empieza a hablar con la
    primera frase. Los dos mensajes quedan con canal 'voz'."""
    from ia.am.versionado import parametro, texto
    from ia.am.chat import responder_pregunta_am_stream
    from ia.view_chat_am import _ids_planes_seleccionados
    from ia.red.sse import respuesta_sse
    from ia.red.tope_minuto import excede_tope
    tope = excede_tope(request, 'am', conversacion.pk)
    if tope is not None:
        return tope
    if len(pregunta) > parametro('max_chars_pregunta', int):
        return JsonResponse({'error': True, 'message': 'Tu pregunta es demasiado larga.'}, status=400)
    if conversacion.mensajes.count() >= parametro('max_mensajes_conversacion', int):
        return JsonResponse({'error': True, 'message': texto('mensaje_max_mensajes')}, status=429)
    return respuesta_sse(
        responder_pregunta_am_stream(conversacion, pregunta, request=request,
                                     plan_ids=_ids_planes_seleccionados(conversacion.cotizacion) or None,
                                     modo_voz=True),
        texto('mensaje_fuera_de_servicio'))


def _mensaje_inactivo():
    from ia.am.versionado import texto
    return texto('mensaje_servicio_inactivo')


VISTA_VOZ_AM = VistaVoz(
    PERFIL_AM, resolver_conversacion=_resolver_conversacion, config_tenant=_config_tenant,
    servicio_bloqueado=servicio_bloqueado, preguntar=_preguntar_por_voz,
    mensaje_inactivo=_mensaje_inactivo, prefijo='cotam', origen_log='voz_am',
    pantalla=pantalla_de, rol=_rol)


def info_voz(request):
    """Lo que el widget necesita saber de la voz al abrir el chat."""
    from ia.am.versionado import textos_voz
    return VISTA_VOZ_AM.info(request, textos_voz())


def accion_voz(request, action):
    return VISTA_VOZ_AM.accion(request, action)
