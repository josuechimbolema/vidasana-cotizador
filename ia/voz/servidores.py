# -*- coding: utf-8 -*-
"""Servidores PROPIOS de texto a voz (Edge y Piper) que leen las respuestas del
chatbot. Sus URLs viven en IA del sistema (`voz_edge_url`, `voz_piper_url`),
nunca en el código.

Los dos exponen el mismo contrato:
- GET  /voices → Edge: {"default", "voces": {id: descripción}};
                 Piper: {"default", "voces": [id, ...]}
- POST /tts {"text", "voice"} → audio (Edge: audio/mpeg; Piper: audio/wav)

El navegador no los llama directo: la página es https y ellos http (el
navegador bloquearía el contenido mixto), así que el audio pasa por aquí.
No cobran por uso: la voz cuesta $0 por frase (solo el servidor propio).
"""
import base64
import hashlib


from ia.red.http import solicitar_http

TIMEOUT_VOCES = 6
TIMEOUT_AUDIO = 20
MAX_CHARS_FRASE = 600
CACHE_AUDIO_SEG = 60 * 60 * 24
CACHE_VOCES_SEG = 60 * 10

NOMBRES = {'edge': 'Edge', 'piper': 'Piper'}


def url_servidor(modo):
    """URL del servidor del modo ('edge' | 'piper') desde IA del sistema, o ''."""
    from ia.red.urls import get_voz_edge_url, get_voz_piper_url
    lector = {'edge': get_voz_edge_url, 'piper': get_voz_piper_url}.get(modo)
    return lector() if lector else ''


def _cache():
    from django.core.cache import caches
    return caches['catalogos']


def voces_de_servidor(modo):
    """(lista [(id, etiqueta)], voz_por_defecto) del servidor. Lanza ValueError
    con un mensaje claro si no hay URL o el servidor no responde."""
    url = url_servidor(modo)
    if not url:
        raise ValueError('Falta la URL del servidor de voz %s en IA del sistema.' % NOMBRES.get(modo, modo))
    clave = 'voz_srv_voces_%s' % hashlib.md5(url.encode('utf-8')).hexdigest()
    guardado = _cache().get(clave)
    if guardado:
        return guardado
    try:
        r = solicitar_http('GET', url + '/voices', timeout=TIMEOUT_VOCES)
        r.raise_for_status()
        datos = r.json()
    except Exception as e:
        raise ValueError('El servidor de voz %s no respondió (%s).' % (NOMBRES.get(modo, modo), e))
    voces = datos.get('voces') or []
    if isinstance(voces, dict):
        lista = [(k, '%s · %s' % (k, v)) for k, v in voces.items()]
    else:
        lista = [(v, v) for v in voces]
    resultado = (lista, datos.get('default') or (lista[0][0] if lista else ''))
    _cache().set(clave, resultado, CACHE_VOCES_SEG)
    return resultado


def decir_con_servidor(modo, voz, texto):
    """{'mime', 'audio' (base64)} de una frase. Cacheado un día por frase y voz."""
    url = url_servidor(modo)
    if not url:
        raise ValueError('Falta la URL del servidor de voz %s en IA del sistema.' % NOMBRES.get(modo, modo))
    texto = (texto or '').strip()[:MAX_CHARS_FRASE]
    clave = 'voz_srv_%s' % hashlib.md5(('%s|%s|%s' % (url, voz, texto)).encode('utf-8')).hexdigest()
    guardado = _cache().get(clave)
    if guardado:
        return guardado
    cuerpo = {'text': texto}
    if voz:
        cuerpo['voice'] = voz
    r = solicitar_http('POST', url + '/tts', json=cuerpo, timeout=TIMEOUT_AUDIO)
    if r.status_code != 200 or not r.content:
        raise ValueError('El servidor de voz %s no respondió (%s).' % (NOMBRES.get(modo, modo), r.status_code))
    resultado = {'mime': (r.headers.get('content-type') or 'audio/mpeg').split(';')[0],
                 'audio': base64.b64encode(r.content).decode('ascii')}
    _cache().set(clave, resultado, CACHE_AUDIO_SEG)
    return resultado
