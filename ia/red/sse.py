# -*- coding: utf-8 -*-
"""Transporte SSE (Server-Sent Events) del chat — compartido por los ramos.

El motor devuelve un generador de eventos ({'etapa'}, {'token'}, {'fin'}); acá
solo se los serializa como `data: {...}\\n\\n`. Ningún ramo implementa su propio
transporte.

Nota de operación: cada respuesta en streaming ocupa un worker WSGI mientras
dura. Detrás de nginx hay que dejar `proxy_buffering off` para esta ruta, o el
cliente recibe todo junto al final y el streaming no se nota.
"""

import json

from django.http import StreamingHttpResponse


def _serializar(evento):
    """Un evento del motor → línea SSE."""
    if 'fin' in evento:
        resultado = evento['fin']
        carga = {
            'tipo': 'fin',
            'error': resultado.error,
            'respuesta': resultado.respuesta,
            'mensaje_id': resultado.mensaje_id,
        }
    elif 'token' in evento:
        carga = {'tipo': 'token', 'texto': evento['token']}
    else:
        carga = {'tipo': 'etapa', 'texto': evento.get('etapa') or ''}
        if evento.get('bloquear'):
            # Trabajo que no se debe cortar (cotizar con varias aseguradoras): la voz no
            # interrumpe el turno aunque el usuario hable.
            carga['bloquear'] = True
    return 'data: %s\n\n' % json.dumps(carga, ensure_ascii=False)


def respuesta_sse(generador, mensaje_error, clave_idempotencia=None):
    """Envuelve el generador del motor en una StreamingHttpResponse SSE.

    Si el generador revienta a mitad, igual se emite un evento de cierre: el
    widget nunca queda esperando para siempre. Si el cliente se desconecta, el
    servidor cierra este flujo y se cierra también el generador del motor (en el
    acto, no cuando lo recoja el GC): así guarda lo que alcanzó a responder."""
    def flujo():
        from ia.red.idempotencia import turno_iniciar, turno_guardar, turno_liberar
        cerrado = False
        if clave_idempotencia:
            estado, payload = turno_iniciar(clave_idempotencia)
            if estado != 'nuevo':
                generador.close()
                carga = dict(payload, tipo='fin') if estado == 'listo' else {
                    'tipo': 'fin', 'error': True, 'respuesta': 'Tu mensaje sigue en proceso. Espera un momento.',
                    'mensaje_id': None}
                yield 'data: %s\n\n' % json.dumps(carga, ensure_ascii=False)
                return
        try:
            for evento in generador:
                if 'fin' in evento:
                    cerrado = True
                    if clave_idempotencia:
                        r = evento['fin']
                        if r.error:
                            # Igual que el camino síncrono: un fallo no se guarda. El
                            # reintento del widget (POST con el mismo turno_id) recibía
                            # este error cacheado durante 300 s.
                            turno_liberar(clave_idempotencia)
                        else:
                            turno_guardar(clave_idempotencia, {'error': r.error, 'respuesta': r.respuesta,
                                                             'mensaje_id': r.mensaje_id})
                yield _serializar(evento)
        except GeneratorExit:
            generador.close()
            if clave_idempotencia and not cerrado:
                turno_guardar(clave_idempotencia, {'error': True,
                    'respuesta': 'La respuesta se interrumpió. Revisa el historial antes de volver a preguntar.',
                    'mensaje_id': None})
            raise
        except Exception:
            if clave_idempotencia:
                turno_liberar(clave_idempotencia)
        if not cerrado:
            if clave_idempotencia:
                turno_liberar(clave_idempotencia)
            yield 'data: %s\n\n' % json.dumps(
                {'tipo': 'fin', 'error': True, 'respuesta': mensaje_error, 'mensaje_id': None},
                ensure_ascii=False)

    respuesta = StreamingHttpResponse(flujo(), content_type='text/event-stream')
    respuesta['Cache-Control'] = 'no-cache'
    respuesta['X-Accel-Buffering'] = 'no'   # nginx: no acumular el cuerpo
    return respuesta
