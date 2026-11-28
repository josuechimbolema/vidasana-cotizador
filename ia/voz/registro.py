# -*- coding: utf-8 -*-
"""Registro de cada turno hablado: transcripciones como mensajes de la
conversación del agente (quedan en el mismo chat) y consumo como
ConsumoIA, igual que el chat escrito.

Con Gemini Live la transcripción y el uso de tokens los manda el NAVEGADOR: la
respuesta queda con proveedor `PROVEEDOR_LIVE` para distinguirla de lo que
generó el servidor (nunca se aprende de ella) y los
tokens se recortan a topes razonables.
"""
from ia.voz.constantes import MAX_TOKENS_ENTRADA_TURNO_LIVE, MAX_TOKENS_SALIDA_TURNO_LIVE

PROVEEDOR_LIVE = 'gemini-live'


def _entero(valor, tope=None):
    """Entero ≥ 0 (negativos y basura → 0), recortado a `tope`."""
    try:
        numero = max(0, int(valor or 0))
    except (TypeError, ValueError, OverflowError):
        return 0
    return min(numero, tope) if tope else numero


def _registrar_turno_voz(perfil, conversacion, humano, ia, modelo, metricas, uso, credencial=None,
                        modo='voz_live', pantalla=None):
    """Guarda las transcripciones del turno y su consumo. `uso` es la suma de los
    `usageMetadata` del turno (una llamada por cada vuelta de herramienta)."""
    from ia.consumo.precios import ORIGEN_CHAT
    from ia.consumo.registro import registrar_consumo

    # El modelo que factura se obtiene de la credencial del servidor.
    modelo = credencial.modelo if credencial else ''
    humano = (humano or '').strip()
    ia = (ia or '').strip()
    Mensaje = perfil.modelo_mensaje()
    msg_ai = None
    if humano:
        Mensaje.objects.create(conversacion=conversacion, canal='voz', role='human', contenido=humano[:4000])
    if ia:
        msg_ai = Mensaje.objects.create(
            conversacion=conversacion, canal='voz', role='ai', contenido=ia[:4000],
            proveedor=PROVEEDOR_LIVE, modelo=(modelo or '')[:100])
    uso = uso or {}
    metricas = metricas or {}
    tokens_entrada = _entero(uso.get('entrada'), MAX_TOKENS_ENTRADA_TURNO_LIVE)
    tokens_salida = min(_entero(uso.get('salida')) + _entero(uso.get('pensamiento')),
                        MAX_TOKENS_SALIDA_TURNO_LIVE)
    declarados = _entero(uso.get('entrada')) + _entero(uso.get('salida')) + _entero(uso.get('pensamiento'))
    registrar_consumo(
        empresa=conversacion.empresa, conversacion=perfil.conversacion_del_consumo(conversacion), origen=ORIGEN_CHAT,
        tokens_entrada=tokens_entrada, tokens_salida=tokens_salida,
        modelo=modelo, proveedor='gemini', credencial=credencial, estricto=True,
        metadatos=dict(perfil.ids(conversacion), **{
            'mensaje_id': msg_ai.pk if msg_ai else None,
            'uso_fuente': 'declarado_por_navegador',
            'modo': modo, 'canal': 'voz', 'pantalla': pantalla or '',
            'pregunta': humano[:500], 'respuesta': ia[:1000],
            'latencia_ms': _entero(metricas.get('primer_audio_ms')) or None,
            'voz': {k: metricas.get(k) for k in (
                'primer_audio_ms', 'audio_s', 'herramientas', 'interrumpido', 'entrada')},
            'tokens_detalle': uso.get('detalle') or {},
            # Los tokens los declara el navegador: si pasaron el tope, se recortaron.
            'uso_recortado': declarados > tokens_entrada + tokens_salida,
            # Aun tarifando audio/texto por separado, el uso declarado por el
            # navegador requiere conciliación con la factura de Google.
            'costo_referencial': True,
        }))
    return msg_ai


def registrar_turno_voz(perfil, conversacion, humano, ia, modelo, metricas, uso, credencial=None,
                        modo='voz_live', pantalla=None, turno_id=None, guardar=None):
    """La identidad del turno hace idempotentes los reenvíos del navegador.
    `guardar` reemplaza a `_registrar_turno_voz` (el puente de un agente)."""
    import hashlib
    import json
    import uuid
    from django.db import transaction
    guardar = guardar or (lambda *a, **k: _registrar_turno_voz(perfil, *a, **k))
    ReporteLiveIA = perfil.modelo_reporte_live()
    Mensaje = perfil.modelo_mensaje()
    if ReporteLiveIA is None:
        return guardar(conversacion, humano, ia, modelo, metricas, uso, credencial, modo, pantalla)
    # Clientes anteriores siguen funcionando; no se confunde un saludo repetido
    # con un reintento si el navegador no mandó una identidad estable.
    identidad = str(turno_id or uuid.uuid4())[:80]
    huella = hashlib.sha256(json.dumps([humano, ia, uso, modelo], sort_keys=True).encode()).hexdigest()
    with transaction.atomic():
        reporte, nuevo = ReporteLiveIA.objects.get_or_create(
            conversacion=conversacion, turno_id=identidad, defaults={'huella': huella})
        if not nuevo:
            # No se permite que un reintento modifique el consumo ya registrado.
            return Mensaje.objects.filter(pk=reporte.mensaje_id).first()
        mensaje = guardar(conversacion, humano, ia, modelo, metricas, uso, credencial, modo, pantalla)
        ReporteLiveIA.objects.filter(pk=reporte.pk).update(mensaje_id=mensaje.pk if mensaje else None)
        return mensaje
