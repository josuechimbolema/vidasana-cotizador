# -*- coding: utf-8 -*-
"""Bucle de tool-calling común a todos los agentes.

El modelo pide los datos que necesita llamando herramientas (LangChain tools)
en vez de recibir todo el contexto empujado al prompt. Cada agente arma su
prompt y sus herramientas; el bucle es uno solo:

- Temperatura baja por `bind()`: argumentos deterministas sin rehacer el LLM.
- Vuelta de cierre sin herramientas (`cerrar_tras_herramientas`): tras ejecutar
  herramientas, la redacción no reenvía los JSON Schema (1,6–2,3k tokens).
  Un agente que encadena herramientas en un turno (AI Advisor) lo apaga, pero
  marca las que sí terminan el turno (`cierra_turno`): tras ellas, cierre ligero.
- Circuit breaker de tokens: si el turno pasa `tope_tokens`, se corta y el
  motor del agente decide el fallback.
- Corte de herramienta repetida con error (portado de backmanageria): si el
  modelo insiste con la MISMA llamada que ya falló, la 2ª vez recibe un
  correctivo sin ejecutarla; si reincide, la vuelta siguiente va sin
  herramientas para forzar un cierre honesto.
- Lecturas en paralelo: si en una vuelta el modelo pide varias herramientas
  marcadas `solo_lectura` seguidas, corren a la par; las que escriben van solas y
  en orden. Los ToolMessage vuelven en el orden en que el modelo los pidió.
"""
import hashlib
import json
import logging
import time

logger = logging.getLogger(__name__)

# Interruptor del camino agéntico, uno solo para todos los agentes. Apagado por
# defecto; en el servidor se enciende sin tocar código con COTIZACION_IA_TOOLS=1.
TOOLS_HABILITADO = False
# Proveedores con function-calling probado por el endpoint OpenAI-compatible.
# Claude/Ollama/Huawei quedan fuera: usan siempre el single-shot.
PROVEEDORES_CON_TOOLS = {'gemini', 'openai', 'deepseek'}


def tools_habilitado():
    import os
    valor = os.environ.get('COTIZACION_IA_TOOLS')
    if valor is not None:
        return valor.strip().lower() in ('1', 'true', 'yes', 'on', 'si', 'sí')
    return TOOLS_HABILITADO


def provider_soporta_tools(provider):
    return getattr(provider, 'name', '') in PROVEEDORES_CON_TOOLS


MAX_VUELTAS = 3
MAX_CHARS_SALIDA = 3500     # recorte de lo que devuelve cada herramienta


def recortar_salida(texto):
    texto = texto or ''
    if len(texto) > MAX_CHARS_SALIDA:
        return texto[:MAX_CHARS_SALIDA] + '\n[… recortado …]'
    return texto
TOPE_TOKENS_TURNO = 30000
TEMPERATURA = 0.1
CORRECTIVO_REPETIDA = ('Esa misma llamada ya falló. NO la repitas con los mismos argumentos: '
                       'cambia los argumentos o responde al cliente con lo que ya tienes.')
MAX_HILOS = 4               # lecturas a la par en una misma vuelta


def texto_de_mensaje(contenido):
    """Texto plano de un mensaje o chunk del LLM. La mayoría de proveedores
    mandan `content` como str; Anthropic y Gemini, una lista de bloques
    ({'type': 'text', 'text': ...})."""
    if isinstance(contenido, list):
        partes = []
        for bloque in contenido:
            if isinstance(bloque, dict):
                partes.append(bloque.get('text') or '')
            elif isinstance(bloque, str):
                partes.append(bloque)
        return ''.join(partes)
    return contenido or ''


def _huella(nombre, args):
    try:
        return hashlib.sha1(('%s|%s' % (
            nombre, json.dumps(args, sort_keys=True, ensure_ascii=False))).encode('utf-8')).hexdigest()
    except (TypeError, ValueError):
        return None


def solo_lectura(tool):
    """La herramienta se marcó al crearla con `metadata={'solo_lectura': True}`: no
    cotiza, no envía ni cambia nada fuera de la conversación, así que puede correr a la
    par de otras lecturas."""
    return bool((getattr(tool, 'metadata', None) or {}).get('solo_lectura'))


def cierra_turno(tool):
    """La herramienta se marcó con `metadata={'cierra_turno': True}`: después de ella el
    agente SIEMPRE espera al usuario (p. ej. "preparar" algo que el asesor debe
    confirmar). La vuelta siguiente redacta sin reenviar los JSON Schema de las
    herramientas ni el historial de llamadas (cierre ligero), aunque el agente
    encadene herramientas (`cerrar_tras_herramientas=False`)."""
    return bool((getattr(tool, 'metadata', None) or {}).get('cierra_turno'))


def _tramos(llamadas, tool_map):
    """Las llamadas de una vuelta en orden, agrupando las de solo lectura seguidas;
    cada una que escribe va sola, después de lo anterior y antes de lo siguiente."""
    tramos = []
    for call in llamadas:
        lectura = solo_lectura(tool_map.get(call.get('name')))
        if lectura and tramos and tramos[-1][0]:
            tramos[-1][1].append(call)
        else:
            tramos.append((lectura, [call]))
    return [t for _, t in tramos]


def _ejecutar(fn, nombre, args, etiqueta):
    """(salida, fallo, ms) de una herramienta; nunca lanza."""
    inicio = time.time()
    fallo = False
    try:
        salida = fn.invoke(args) if fn is not None else 'Herramienta desconocida.'
        fallo = fn is None
    except Exception as ex:
        logger.warning('Tool %s%s falló: %s', (etiqueta + ' ') if etiqueta else '', nombre, ex)
        salida = 'No se pudo ejecutar la herramienta (%s).' % nombre
        fallo = True
    return salida, fallo, int((time.time() - inicio) * 1000)


def _en_hilo(fn):
    """`fn` para un hilo del pool con el request de get_current_request (de ahí sale
    la empresa). Cierra la conexión del hilo al terminar."""
    from django.db import connection
    from core.custom_middleware import _local
    request = getattr(_local, 'request', None)

    def correr(*args):
        _local.request = request
        try:
            return fn(*args)
        finally:
            _local.request = None
            connection.close()
    return correr


def _ejecutar_tramo(llamadas, tool_map, etiqueta):
    """Resultados de `_ejecutar` en el orden de `llamadas`. Varias lecturas juntas van en
    paralelo (cada una espera red o base, no CPU). Dentro de un `atomic` abierto van en
    serie: la conexión de otro hilo no ve lo que aún no se confirmó y se quedaría
    esperando las filas que el request tiene tomadas."""
    from django.db import connection
    trabajos = [(tool_map.get(c.get('name')), c.get('name'), c.get('args') or {}, etiqueta) for c in llamadas]
    if len(trabajos) < 2 or connection.in_atomic_block:
        return [_ejecutar(*t) for t in trabajos]
    from concurrent.futures import ThreadPoolExecutor
    correr = _en_hilo(_ejecutar)
    with ThreadPoolExecutor(max_workers=min(MAX_HILOS, len(trabajos))) as pool:
        return list(pool.map(lambda t: correr(*t), trabajos))


def _mensajes_de_cierre(mensajes, leidos):
    """El cierre sin historial de llamadas: con tool_calls en el historial, Gemini pide
    otra herramienta aunque no se le pasen tools (ni con tool_choice='none') y el turno
    terminaba sin texto. Lo leído viaja en el sistema, como el pre-fetch."""
    from ia.motor.herramientas_cotizacion import TEXTO_PREFETCH
    sistema = mensajes[0]
    texto = sistema[1] if isinstance(sistema, tuple) else texto_de_mensaje(getattr(sistema, 'content', ''))
    bloques = [TEXTO_PREFETCH % (nombre, recortar_salida(salida)) for nombre, salida in leidos]
    return [('system', '\n\n'.join([texto] + bloques))] + list(mensajes[1:])


def bucle_herramientas(provider, llm, mensajes, tools, max_vueltas=MAX_VUELTAS, tope_tokens=TOPE_TOKENS_TURNO,
                       temperatura=TEMPERATURA, cerrar_tras_herramientas=True, etiqueta='',
                       al_ejecutar=None, llm_cierre=None):
    """Ejecuta un turno con herramientas sobre `mensajes` (system, historial y
    pregunta; la lista se va extendiendo). Devuelve
    (respuesta, ai_message, tokens_entrada, tokens_salida).

    `respuesta` viene vacía si el modelo no cerró en `max_vueltas` o si se pasó
    del tope de tokens (`ai_message` None en ese caso). Si una vuelta lanza, la
    excepción lleva el uso de las vueltas ya cobradas (`ia.red.errores.uso_adjunto`).
    `al_ejecutar(nombre, args, salida, ok, ms)` se llama por cada herramienta
    ejecutada (traza de acciones del agente). `llm_cierre`: el que redacta con lo
    leído (sin razonamiento: en Gemini se comía el tope y la respuesta salía cortada)."""
    from langchain_core.messages import ToolMessage

    tool_map = {t.name: t for t in tools}
    try:
        llm_con_tools = llm.bind_tools(tools).bind(temperature=temperatura)
    except Exception:
        llm_con_tools = llm.bind_tools(tools)
    inicio_turno = len(mensajes)
    leidos = []   # (herramienta, salida) para la llamada de cierre

    tokens_in = tokens_out = 0
    ai = None
    uso_tools = False
    fallidas = set()
    reincidencias = 0
    forzar_cierre = False
    cierre_pedido = False   # se ejecutó bien una herramienta que cierra el turno
    uso = [0, 0]   # lo cobrado hasta aquí; si una vuelta falla viaja en la excepción
    try:
        for vuelta in range(max_vueltas):
            es_cierre = ((uso_tools and (cerrar_tras_herramientas or cierre_pedido)) or forzar_cierre
                         or vuelta == max_vueltas - 1)
            ai = ((llm_cierre or llm).invoke(_mensajes_de_cierre(mensajes[:inicio_turno], leidos)) if es_cierre and leidos
                  else (llm if es_cierre else llm_con_tools).invoke(mensajes))
            ei, eo = provider.extract_tokens(ai)
            tokens_in += ei or 0
            tokens_out += eo or 0
            uso[:] = [tokens_in, tokens_out]
            llamadas = getattr(ai, 'tool_calls', None) or []
            if not llamadas:
                break
            if es_cierre:
                # Insiste en otra herramienta en el cierre: no se ejecuta; sin texto, el
                # motor cae al single-shot.
                logger.warning('Tool-calling %spidió herramientas en el cierre; se corta el loop',
                               (etiqueta + ' ') if etiqueta else '')
                break
            if tokens_in + tokens_out > tope_tokens:
                logger.warning('Tool-calling %ssuperó el tope de %s tokens; se corta el loop',
                               (etiqueta + ' ') if etiqueta else '', tope_tokens)
                ai = None
                break
            mensajes.append(ai)
            for tramo in _tramos(llamadas, tool_map):
                # Las repetidas que ya fallaron no se ejecutan; el resto del tramo, de una vez.
                repetidas = set()
                for i, call in enumerate(tramo):
                    huella = _huella(call.get('name'), call.get('args') or {})
                    if huella is not None and huella in fallidas:
                        reincidencias += 1
                        if reincidencias >= 2:
                            forzar_cierre = True
                        repetidas.add(i)
                a_correr = [i for i in range(len(tramo)) if i not in repetidas]
                resultados = dict(zip(a_correr, _ejecutar_tramo([tramo[i] for i in a_correr], tool_map, etiqueta)))
                for i, call in enumerate(tramo):
                    nombre = call.get('name')
                    args = call.get('args') or {}
                    id_llamada = call.get('id') or (nombre or 'tool')
                    if i in repetidas:
                        mensajes.append(ToolMessage(content=CORRECTIVO_REPETIDA, tool_call_id=id_llamada))
                        continue
                    salida, fallo, ms = resultados[i]
                    huella = _huella(nombre, args)
                    if fallo and huella is not None:
                        fallidas.add(huella)
                    if al_ejecutar is not None:
                        try:
                            al_ejecutar(nombre, args, salida, not fallo, ms)
                        except Exception:
                            logger.exception('al_ejecutar falló')
                    mensajes.append(ToolMessage(content=str(salida), tool_call_id=id_llamada))
                    leidos.append((nombre, str(salida)))
                    if not fallo and cierra_turno(tool_map.get(nombre)):
                        cierre_pedido = True
            uso_tools = True
    except Exception as e:
        from ia.red.errores import adjuntar_uso
        raise adjuntar_uso(e, uso[0], uso[1])

    respuesta = texto_de_mensaje(getattr(ai, 'content', '')).strip() if ai is not None else ''
    return respuesta, ai, tokens_in, tokens_out
