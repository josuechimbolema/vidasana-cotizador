# -*- coding: utf-8 -*-
"""Traza de la voz de cada respuesta hablada.

El servidor sabe qué frases leyó su API de voz (Edge, Piper, Gemini TTS o la
caché: filas `voz_tts` de consumo) y cuáles fallaron (logs de voz con la
frase). Lo que solo sabe el navegador —si cada frase sonó, si falló, si tuvo que
decirla con su propia voz de respaldo, cuánto tardó el primer audio— lo reporta
al terminar la respuesta (acción `voz_reporte`) y queda en
`traza_voz` del mensaje. El resumen de Conversaciones junta las dos partes.
"""
from ia.voz.texto import normalizar_para_comparar

MAX_FRASES_REPORTE = 200
MAX_ERRORES_REPORTE = 5
MAX_MS_REPORTE = 120000
TIPOS_VOZ = ('navegador', 'edge', 'piper', 'gemini')
# Cómo se escuchó la pregunta (lo reporta el navegador): ver ia/voz/costos.py.
TIPOS_ESCUCHA = ('nativo', 'whisper_navegador', 'whisper_servidor', 'gemini')


def _entero(valor, maximo):
    try:
        return max(0, min(maximo, int(valor)))
    except (TypeError, ValueError):
        return 0


def reporte_limpio(post):
    """Lo que manda el navegador, acotado: es informativo y no mueve costos."""
    import json
    try:
        errores = json.loads(post.get('errores') or '[]')
    except ValueError:
        errores = []
    tipo = post.get('voz') or ''
    return {
        'voz': tipo if tipo in TIPOS_VOZ else 'desconocida',
        'frases': _entero(post.get('frases'), MAX_FRASES_REPORTE),
        'sonaron': _entero(post.get('sonaron'), MAX_FRASES_REPORTE),
        'fallaron': _entero(post.get('fallaron'), MAX_FRASES_REPORTE),
        'respaldo': _entero(post.get('respaldo'), MAX_FRASES_REPORTE),
        'primer_audio_ms': _entero(post.get('primer_audio_ms'), MAX_MS_REPORTE) or None,
        'interrumpido': post.get('interrumpido') == 'true',
        'escucha': post.get('escucha') if post.get('escucha') in TIPOS_ESCUCHA else '',
        'errores': [str(e)[:150] for e in errores[:MAX_ERRORES_REPORTE]] if isinstance(errores, list) else [],
    }


def guardar_reporte_voz(perfil, conversacion, post):
    """Guarda el reporte en su mensaje. El navegador manda el id que recibió; si
    no lo tiene (respuesta cortada antes de terminar), se busca la respuesta que
    empieza con el texto que alcanzó a decir. Devuelve el mensaje o None."""
    respuestas = perfil.modelo_mensaje().objects.filter(conversacion=conversacion, role='ai', status=True)
    mensaje = None
    if (post.get('mensaje_id') or '').isdigit():
        mensaje = respuestas.filter(pk=int(post['mensaje_id'])).first()
    inicio = normalizar_para_comparar(post.get('texto') or '')[:60]
    if mensaje is None and inicio:
        for candidato in respuestas.order_by('-pk')[:6]:
            if normalizar_para_comparar(candidato.contenido).startswith(inicio):
                mensaje = candidato
                break
    if mensaje is None:
        return None
    mensaje.traza_voz = reporte_limpio(post)
    mensaje.save(update_fields=['traza_voz'])
    return mensaje


NOMBRES_API = {'edge': 'Edge', 'piper': 'Piper', 'gemini': 'Gemini TTS', 'cache': 'caché de Gemini TTS',
               'navegador': 'voz del navegador'}


def voz_de_mensaje(mensaje, filas_voz, fallas):
    """Resumen de cómo sonó una respuesta: API que la leyó, frases que respondió,
    las que fallaron y el reporte del navegador. `filas_voz` y `fallas` son las de
    la conversación; se toman (y quitan) las que pertenecen a este mensaje."""
    respuesta = ' %s ' % normalizar_para_comparar(mensaje.contenido)
    propias = [c for c in filas_voz
               if (c.metadatos or {}).get('frase')
               and ' %s ' % normalizar_para_comparar(c.metadatos['frase']) in respuesta]
    for c in propias:
        filas_voz.remove(c)
    caidas = [f for f in fallas
              if (f.metadatos or {}).get('frase')
              and ' %s ' % normalizar_para_comparar(f.metadatos['frase']) in respuesta]
    for f in caidas:
        fallas.remove(f)
    reporte = mensaje.traza_voz or {}
    tiempos = [c.metadatos.get('ms') for c in propias if c.metadatos.get('ms') is not None]
    apis = sorted({NOMBRES_API.get(c.proveedor, c.proveedor) for c in propias})
    if not apis and reporte.get('voz'):
        apis = [NOMBRES_API.get(reporte['voz'], reporte['voz'])]
    if not propias and not caidas and not reporte:
        estado = 'sin_datos'
    elif caidas or reporte.get('fallaron'):
        estado = 'fallo'
    elif reporte.get('respaldo'):
        estado = 'respaldo'
    else:
        estado = 'ok'
    return {
        'estado': estado,
        'apis': apis,
        'frases_api': len(propias),
        'ms_promedio': int(sum(tiempos) / len(tiempos)) if tiempos else None,
        'costo': sum((c.costo_usd or 0) for c in propias),
        'fallas': [f.mensaje for f in caidas],
        'reporte': reporte,
    }
