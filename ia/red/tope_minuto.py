# -*- coding: utf-8 -*-
"""Tope de mensajes por minuto de los chats públicos (vehículos y Cotimédica).

Los endpoints del chat son `csrf_exempt` y abiertos al cliente del cotizador: sin
esto, un script podía disparar turnos pagados en ráfaga hasta que saltara el tope
diario o mensual del entorno (que se mide en tokens y llega tarde). Portado de
backmanagercne (`rate_conexion_minuto`, 2e44c98), por conversación y por IP.

Valores editables sin deploy en Credenciales API (0 = sin tope):
  IA_TOPE_MINUTO_CONVERSACION  (default 8)
  IA_TOPE_MINUTO_IP            (default 30; varias conversaciones desde la misma IP)
"""
from django.http import JsonResponse

TOPE_CONVERSACION = '8'
TOPE_IP = '30'
MENSAJE = 'Estás enviando mensajes muy seguido. Espera un momento y vuelve a intentarlo.'


def _cache():
    from django.core.cache import caches
    try:
        return caches['general']
    except Exception:
        from django.core.cache import cache
        return cache


def _tope(clave, defecto):
    from ia.operacion.flags import valor_flag
    try:
        return max(0, int(valor_flag(clave, defecto)))
    except (TypeError, ValueError):
        return int(defecto)


def _ip(request):
    """IP que pone nginx (X-Real-IP = $remote_addr); el navegador no la elige."""
    return (request.META.get('HTTP_X_REAL_IP') or request.META.get('REMOTE_ADDR') or '').strip()


def _suma(clave):
    """Cuenta del minuto en curso (ventana fija de 60 s)."""
    cache = _cache()
    cache.add(clave, 0, 60)
    try:
        return cache.incr(clave)
    except ValueError:   # expiró entre add e incr
        cache.add(clave, 1, 60)
        return 1


def excede_tope(request, agente, conversacion_id):
    """JsonResponse 429 si este mensaje pasa el tope del minuto; None si puede seguir.
    Nunca lanza: si la caché falla, el chat sigue."""
    try:
        tope_conv = _tope('IA_TOPE_MINUTO_CONVERSACION', TOPE_CONVERSACION)
        tope_ip = _tope('IA_TOPE_MINUTO_IP', TOPE_IP)
        excedido = bool(tope_conv) and _suma('ia:tope_min:%s:c%s' % (agente, conversacion_id)) > tope_conv
        ip = _ip(request)
        if not excedido and tope_ip and ip:
            excedido = _suma('ia:tope_min:%s:ip:%s' % (agente, ip)) > tope_ip
    except Exception:
        return None
    if not excedido:
        return None
    return JsonResponse({'error': True, 'message': MENSAJE}, status=429)
