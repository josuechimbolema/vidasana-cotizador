# -*- coding: utf-8 -*-
"""Llamada al LLM del turno con resiliencia, compartida por vehículo y AM.

Portado de backmanageria (`motor_moodle/ritmo.py`) y backmanagercne
(`consumo/ritmo.py`, `motor/turno/llm.py`), 2026-09-24. Cubre tres fallas que
hoy llegaban al cliente como "fuera de servicio" o como respuesta cortada:

1. **429 de ritmo** (req/min): pasa en segundos. Se reintenta en el MISMO
   proveedor con esperas 1,5 / 3 / 5 s, y SOLO si todavía no se emitió ningún
   token (reintentar a mitad de stream duplicaría texto en pantalla). El cupo
   agotado (semana/mes) NO se reintenta aquí: va al failover de credencial.
2. **Respuesta vacía por razonamiento**: los modelos con "thinking" (DeepSeek
   reasoner, Gemini 2.5, Qwen) pueden gastar todo `max_tokens` pensando y
   devolver `finish_reason=length` SIN texto. Se repite UNA vez con el tope
   ×6 (máx. 8192) y se suma el uso de ambas llamadas — si no, el consumo del
   primer intento se perdía.
3. **Respuesta cortada** (`finish_reason=length` CON texto): antes el cliente
   veía la frase cortada sin explicación. Se añade un aviso por código.

Además, `finish_reason=content_filter` sin texto se convierte en un error con
esa marca, para que `funciones/errores.py` lo clasifique como CAUSA_CONTENIDO.

Interruptor: `IA_LLM_RESILIENCIA` (default '1'). Excepción consciente al
patrón "toda flag nace en 0": solo actúa cuando la alternativa era un error
visible para el cliente, y no cambia el camino feliz.
"""

import logging
import re
import time

logger = logging.getLogger(__name__)

ESPERAS_RITMO = (1.5, 3.0)
FACTOR_TOPE_RAZONAMIENTO = 6
TOPE_MAX_SALIDA = 8192
# Primer intento + reintentos de ritmo + uno por razonamiento + uno por bloqueo.
MAX_INTENTOS = 1 + len(ESPERAS_RITMO) + 1 + 1

# El filtro de contenido de Huawei MaaS no corta con finish_reason: responde un
# texto normal en inglés. Portado de backmanagercne (motor/turno/llm.py, 3600f9f):
# salió 56 veces con preguntas normales y la caché lo guardó como respuesta. El
# filtro no es determinista: se reintenta una vez y, si vuelve, se trata como
# content_filter (failover a otro proveedor y mensaje en español al cliente).
PREFIJO_BLOQUEO = 'the current content involves sensitive information'
_BLOQUEO_RE = re.compile(r'the current content involves sensitive information|please try a new topic',
                         re.IGNORECASE)


def es_aviso_de_bloqueo(texto):
    return bool(_BLOQUEO_RE.search(texto or ''))


def _podria_ser_bloqueo(texto):
    """True mientras lo recibido todavía puede ser el aviso: se retiene sin mostrarlo
    al cliente. Una respuesta normal se descarta al segundo o tercer carácter."""
    t = re.sub(r'^<p>\s*', '', (texto or '').lstrip().lower())
    return PREFIJO_BLOQUEO.startswith(t) or t.startswith(PREFIJO_BLOQUEO)

AVISO_RECORTE = ('\n\n_(Resumí la respuesta por extensión. Si necesitas el detalle '
                 'de algún punto, pregúntamelo directamente.)_')


def _activo():
    try:
        from ia.operacion.flags import flag_activo
        return flag_activo('IA_LLM_RESILIENCIA', '1')
    except Exception:
        return True


def _texto(contenido):
    from ia.motor.herramientas import texto_de_mensaje
    return texto_de_mensaje(contenido)


def finish_reason(ai_message):
    """Motivo de cierre normalizado: 'length' | 'content_filter' | 'stop' | ''.

    OpenAI y compatibles lo mandan en `response_metadata['finish_reason']`;
    Anthropic en `stop_reason` ('max_tokens'); Gemini nativo como 'MAX_TOKENS'
    / 'SAFETY'. Nunca lanza."""
    try:
        meta = getattr(ai_message, 'response_metadata', None) or {}
        crudo = (meta.get('finish_reason') or meta.get('stop_reason') or '')
        crudo = str(crudo).lower()
    except Exception:
        return ''
    if crudo in ('length', 'max_tokens'):
        return 'length'
    if crudo in ('content_filter', 'safety', 'prohibited_content', 'blocklist'):
        return 'content_filter'
    return crudo


def llamar_llm(provider, llm, mensajes, streaming, rehacer_llm=None, tope_base=None):
    """Generador: emite {'token': delta} (si streaming) y RETORNA
    (respuesta, ai_message, tokens_entrada, tokens_salida, info).

    Uso desde otro generador:  resultado = yield from llamar_llm(...)

    `rehacer_llm(tope)` devuelve un LLM igual con otro `max_output_tokens`;
    sin él no se reintenta la respuesta vacía por razonamiento. `tope_base` es
    el `max_output_tokens` con que se creó `llm` (default: se lee del LLM).
    `info` va a los metadatos del consumo: finish_reason, reintentos_ritmo,
    reintento_razonamiento, reintento_bloqueo, recortada.

    Si lanza, la excepción lleva el uso de los intentos ya cobrados
    (`ia.red.errores.uso_adjunto`)."""
    resiliente = _activo()
    info = {'finish_reason': '', 'reintentos_ritmo': 0,
            'reintento_razonamiento': False, 'recortada': False, 'reintento_bloqueo': False}
    previos = []  # ai_messages de intentos descartados: su uso también se cobra
    try:
        resultado = yield from _intentos(provider, llm, mensajes, streaming, rehacer_llm, tope_base,
                                         resiliente, info, previos)
        return resultado
    except Exception as e:
        # Lo que ya se pagó en intentos descartados viaja en la excepción: quien la
        # atrape lo registra en vez de perderlo.
        from ia.red.errores import adjuntar_uso
        entrada, salida = _sumar_uso(provider, previos)
        raise adjuntar_uso(e, entrada, salida)


def _sumar_uso(provider, mensajes_ai):
    entrada = salida = 0
    for msg in mensajes_ai:
        if msg is None:
            continue
        e_in, e_out = provider.extract_tokens(msg)
        entrada += e_in or 0
        salida += e_out or 0
    return entrada, salida


def _intentos(provider, llm, mensajes, streaming, rehacer_llm, tope_base, resiliente, info, previos):
    from ia.red.sdk_http import restante
    intentos = 0
    while True:
        restante()
        intentos += 1
        if intentos > MAX_INTENTOS:
            raise TimeoutError('Se agotaron los intentos del turno IA.')
        emitido = False
        try:
            if streaming:
                partes, agregado = [], None
                retenido = resiliente   # retener mientras pueda ser el aviso de bloqueo
                for chunk in provider.stream(llm, mensajes):
                    delta = _texto(getattr(chunk, 'content', ''))
                    if delta:
                        partes.append(delta)
                        if retenido and not _podria_ser_bloqueo(''.join(partes)):
                            retenido = False
                            delta = ''.join(partes)
                        if not retenido:
                            emitido = True
                            yield {'token': delta}
                    agregado = chunk if agregado is None else (agregado + chunk)
                ai_message = agregado
                respuesta = ''.join(partes).strip()
                if retenido and respuesta and not es_aviso_de_bloqueo(respuesta):
                    # Respuesta corta que coincidía con el inicio del aviso: se muestra.
                    emitido = True
                    yield {'token': ''.join(partes)}
            else:
                ai_message = llm.invoke(mensajes)
                respuesta = _texto(getattr(ai_message, 'content', '')).strip()
        except Exception as e:
            from ia.red.errores import es_limite_de_ritmo
            n = info['reintentos_ritmo']
            if resiliente and not emitido and n < len(ESPERAS_RITMO) and es_limite_de_ritmo(e):
                logger.info('LLM 429 de ritmo; reintento %s en %ss', n + 1, ESPERAS_RITMO[n])
                if restante() <= ESPERAS_RITMO[n]:
                    raise TimeoutError('Sin plazo para reintentar la llamada IA.')
                time.sleep(ESPERAS_RITMO[n])
                info['reintentos_ritmo'] = n + 1
                continue
            raise

        if resiliente and not emitido and es_aviso_de_bloqueo(respuesta):
            previos.append(ai_message)
            if not info['reintento_bloqueo']:
                logger.warning('El filtro de contenido del proveedor devolvió su aviso; se reintenta una vez')
                info['reintento_bloqueo'] = True
                continue
            raise ValueError('content_filter: el proveedor respondió con su aviso de bloqueo '
                             '(sensitive information)')

        fin = finish_reason(ai_message)
        info['finish_reason'] = fin

        if (resiliente and not respuesta and fin == 'length'
                and rehacer_llm is not None and not info['reintento_razonamiento']):
            tope_actual = tope_base or getattr(llm, 'max_tokens', None) or 800
            nuevo_tope = min(int(tope_actual) * FACTOR_TOPE_RAZONAMIENTO, TOPE_MAX_SALIDA)
            if nuevo_tope > int(tope_actual):
                logger.info('Respuesta vacía por razonamiento; reintento con tope %s', nuevo_tope)
                previos.append(ai_message)
                llm = rehacer_llm(nuevo_tope)
                info['reintento_razonamiento'] = True
                tope_base = nuevo_tope
                continue

        if not respuesta and fin == 'content_filter':
            previos.append(ai_message)
            raise ValueError('content_filter: el proveedor bloqueó la respuesta')

        if resiliente and respuesta and fin == 'length':
            info['recortada'] = True
            respuesta = respuesta + AVISO_RECORTE
            if streaming:
                yield {'token': AVISO_RECORTE}

        entrada = salida = 0
        info['tokens_cacheados'] = 0
        info['tokens_cache_escritura_5m'] = 0
        info['tokens_cache_escritura_1h'] = 0
        for msg in previos + [ai_message]:
            if msg is None:
                continue
            info['tokens_cacheados'] += provider.tokens_cacheados(msg)
            for clave, valor in provider.cache_escrito(msg).items():
                info[clave] += valor
            e_in, e_out = provider.extract_tokens(msg)
            entrada += e_in or 0
            salida += e_out or 0
        return respuesta, ai_message, entrada, salida, info
