# -*- coding: utf-8 -*-
"""Costo de cada turno de una conversación de un agente (chat o voz), al centavo.

Un turno es la pregunta del cliente y la respuesta del asistente. Su gasto sale
de tres piezas, todas en el consumo de IA de la conversación:
- escucha: transcripción en el servidor (`voz_stt`: Gemini con IA o Whisper en
  servidor propio a $0). Si transcribió el navegador no hay fila: lo dice el
  reporte de voz del mensaje (`traza_voz.escucha`).
- cerebro: el modelo que respondió (y lo que use: herramientas, RAG, embeddings).
- voz: la lectura de la respuesta (`voz_tts`: Gemini TTS, Edge/Piper a $0).

La escucha y el cerebro ocurren ANTES de guardar la respuesta; la voz, DESPUÉS
(se lee frase por frase). Con eso se reparte cada fila en su turno.
"""
import datetime
from decimal import Decimal

ESCUCHAS = {
    'nativo': ('El navegador (Chrome, Edge o Safari)', False),
    'whisper_navegador': ('Whisper dentro del navegador', False),
    'whisper': ('Whisper en servidor propio', False),
    'whisper_servidor': ('Whisper en servidor propio', False),
    'gemini': ('Gemini en el servidor', True),
}


def _momento(m):
    if m.fecha_registro and m.hora_registro:
        return datetime.datetime.combine(m.fecha_registro, m.hora_registro)
    return None


def _modo(c):
    return (c.metadatos or {}).get('modo') or ''


def costos_por_turno(mensajes, consumos):
    """{id de la respuesta: {'escucha': {'metodo', 'con_ia', 'costo'} | None,
    'cerebro', 'voz', 'total'}} para las respuestas del asistente."""
    respuestas = [m for m in mensajes if m.role == 'ai' and _momento(m) is not None]
    res = {m.pk: {'escucha': None, 'cerebro': Decimal('0'), 'voz': Decimal('0'), 'total': Decimal('0')}
           for m in respuestas}
    if not respuestas:
        return res
    momentos = [_momento(m) for m in respuestas]
    # Lo que tiene vínculo explícito con su respuesta (ia/consumo/emparejar.py) va
    # a esa respuesta; la hora solo decide para los consumos viejos y la voz.
    from ia.consumo.emparejar import agrupar_por_mensaje
    grupos, _sueltos = agrupar_por_mensaje(consumos, [m.pk for m in respuestas])
    de_respuesta = {c.pk: mensaje_id for mensaje_id, grupo in grupos.items() for c in grupo}
    for c in consumos:
        if c.pk in de_respuesta:
            res[de_respuesta[c.pk]]['cerebro'] += c.costo_usd or Decimal('0')
            continue
        if c.fecha is None:
            continue
        cuando = c.fecha.replace(tzinfo=None, microsecond=0)
        costo = c.costo_usd or Decimal('0')
        if _modo(c) == 'voz_tts':
            # La voz lee la respuesta ya guardada: es de la última respuesta anterior.
            previas = [i for i, t in enumerate(momentos) if t <= cuando]
            i = previas[-1] if previas else 0
            res[respuestas[i].pk]['voz'] += costo
        else:
            # Escucha y cerebro van antes de guardar la respuesta: la primera posterior.
            siguientes = [i for i, t in enumerate(momentos) if t >= cuando]
            i = siguientes[0] if siguientes else len(respuestas) - 1
            fila = res[respuestas[i].pk]
            if _modo(c) == 'voz_stt':
                metodo = (c.metadatos or {}).get('escucha') or ('whisper' if c.proveedor == 'propio' else 'gemini')
                nombre, con_ia = ESCUCHAS.get(metodo, (metodo, costo > 0))
                anterior = fila['escucha'] or {'costo': Decimal('0'), 'frases': 0}
                fila['escucha'] = {'metodo': nombre, 'con_ia': con_ia, 'costo': anterior['costo'] + costo,
                                   'frases': anterior['frases'] + 1}
            else:
                fila['cerebro'] += costo
    for m in respuestas:
        fila = res[m.pk]
        if fila['escucha'] is None and getattr(m, 'canal', '') == 'voz':
            metodo = ((getattr(m, 'traza_voz', None) or {}).get('escucha') or '')
            if metodo:
                nombre, con_ia = ESCUCHAS.get(metodo, (metodo, False))
                fila['escucha'] = {'metodo': nombre, 'con_ia': con_ia, 'costo': Decimal('0'), 'frases': 0}
        fila['total'] = fila['cerebro'] + fila['voz'] + (fila['escucha'] or {}).get('costo', Decimal('0'))
    return res
