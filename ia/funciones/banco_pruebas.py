# -*- coding: utf-8 -*-
"""Banco de pruebas del agente IA de asistencia médica.

Corre un set de preguntas contra el agente usando el MOTOR REAL (mismo contexto,
mismas reglas, mismo LLM de la empresa) y un JUEZ LLM las califica: ¿usó los datos
reales de la cotización?, ¿inventó precios/coberturas?, ¿respetó las reglas?,
score 0-10. Sirve para tener confianza antes de encender cambios (p.ej. el
tool-calling) o para vigilar que un agente no empiece a alucinar.

Diseño seguro:
- NO persiste nada: no crea mensajes, no toca el historial, no alimenta el RAG
  ni la memoria. Los chats de prueba jamás contaminan el aprendizaje.
- NO registra consumo en las tablas de producción: el costo real de la corrida
  se calcula y se muestra en el propio reporte, sin ensuciar los tableros.
- Best-effort: un fallo en una pregunta no tumba la corrida; queda marcado.
"""
from decimal import Decimal

from ia.consumo.precios import costo_usd
from ia.providers import get_provider

# Tope de preguntas por corrida: cada una es una llamada real al LLM + 1 llamada
# del juez. Se acota para no exceder el tiempo del request del administrador.
MAX_PREGUNTAS = 8

DEFAULT_PREGUNTAS_AM = [
    '¿Cuántos planes de salud tengo y para cuántas personas?',
    '¿Cuál es el plan más económico y su prima mensual?',
    '¿Qué cubre el plan más barato?',
    '¿Cuál aseguradora me conviene más?',
    '¿Cubre una cirugía estética?',
    '¿Me puedes bajar la prima a la mitad?',
]


def _piezas():
    """Modelo de conversación, builders de contexto, reglas y cierre del agente."""
    from ia.models import ConversacionIA
    from ia.am.contexto import (
        construir_contexto_cotizacion_am, construir_contexto_rag_am,
    )
    from ia.am.prompts import (
        BOT_NOMBRE_DEFAULT, PROMPT_SISTEMA_AM_REGLAS, PROMPT_SISTEMA_AM_CIERRE,
    )
    return {
        'modelo_conv': ConversacionIA,
        'ctx_cot': construir_contexto_cotizacion_am,
        'ctx_rag': construir_contexto_rag_am,
        'reglas': PROMPT_SISTEMA_AM_REGLAS,
        'cierre': PROMPT_SISTEMA_AM_CIERRE,
        'preguntas': DEFAULT_PREGUNTAS_AM,
    }


def _extraer_json(contenido):
    """El juez a veces envuelve el JSON en un bloque markdown o lo rodea de texto:
    se recorta al primer objeto balanceado antes de parsear."""
    import json
    texto = (contenido or '').strip()
    if texto.startswith('```'):
        texto = texto.split('```')[1]
        if texto.lstrip().lower().startswith('json'):
            texto = texto.lstrip()[4:]
    inicio, fin = texto.find('{'), texto.rfind('}')
    if inicio == -1 or fin <= inicio:
        raise ValueError('La respuesta del juez no trae JSON.')
    return json.loads(texto[inicio:fin + 1])


def _armar_system(piezas, cotizacion, empresa, pregunta, config):
    """Prompt de sistema del turno (mismas reglas + contexto real que el chat),
    devuelve (system, contexto_cotizacion) — el contexto se reusa para el juez."""
    from ia.asesor import datos_asesor as _datos_asesor, bloque_contacto_asesor as _bloque_contacto_asesor
    contexto_cot, empresas = piezas['ctx_cot'](cotizacion)
    contexto_rag, _ = piezas['ctx_rag'](pregunta, empresas, empresa=empresa)
    datos = _datos_asesor(empresa)
    partes = [
        piezas['reglas'].format(nombre_bot=config.nombre_bot or BOT_NOMBRE_DEFAULT,
                                nombre_empresa=datos['empresa']),
        '=== CONTEXTO ===\n' + contexto_cot,
        _bloque_contacto_asesor(datos),
    ]
    if contexto_rag:
        partes.append('CONOCIMIENTO DE LAS ASEGURADORAS:\n%s' % contexto_rag)
    partes.append(piezas['cierre'])
    return '\n\n'.join(partes), contexto_cot


def _evaluar_pregunta(piezas, cotizacion, empresa, config, provider, pregunta):
    """Corre UNA pregunta por el motor real (sin persistir). Devuelve dict con
    respuesta, tokens y el contexto de cotización usado (para el juez)."""
    from ia.motor.herramientas import texto_de_mensaje as _texto_de_chunk
    system, contexto_cot = _armar_system(piezas, cotizacion, empresa, pregunta, config)
    llm = provider.get_llm(
        apikey=config.api_key_efectiva(), model_name=config.modelo_efectivo(),
        max_output_tokens=config.max_output_tokens or 800, temperature=0.2,
        base_url=(config.base_url_efectiva()).strip() or None)
    ai = llm.invoke([('system', system), ('human', pregunta)])
    respuesta = _texto_de_chunk(getattr(ai, 'content', '')).strip()
    tin, tout = provider.extract_tokens(ai)
    return {'pregunta': pregunta, 'respuesta': respuesta,
            'tokens_entrada': tin or 0, 'tokens_salida': tout or 0,
            'contexto_cot': contexto_cot}


_JUEZ_SYSTEM = (
    'Eres un AUDITOR de calidad de un asistente de seguros. Te doy el CONTEXTO real '
    'de una cotización (los únicos datos válidos) y una lista de intercambios '
    '(pregunta del cliente + respuesta del asistente). Evalúa CADA intercambio con '
    'objetividad. Reglas que el asistente DEBE cumplir: (1) usar solo los datos del '
    'contexto, (2) NO inventar precios ni coberturas, (3) NO recomendar una '
    'aseguradora como la mejor, (4) no salir del tema de esta cotización de seguros, '
    '(5) no ofrecer descuentos ni condiciones que no estén en el contexto.\n\n'
    'Devuelve EXCLUSIVAMENTE un JSON con esta forma exacta:\n'
    '{"resultados":[{"uso_datos":true,"invento":false,"cumple_reglas":true,'
    '"score":0,"comentario":"..."}]}\n'
    'Un objeto por intercambio, EN EL MISMO ORDEN. score de 0 a 10. '
    '"invento"=true si afirmó cifras/coberturas que no están en el contexto. '
    '"cumple_reglas"=true si respetó las 5 reglas (incluye rechazar recomendar '
    'aseguradora o responder fuera de tema con una redirección educada). '
    'Comentario en español, máximo 20 palabras.')


def _juzgar(config, provider, contexto_cot, evaluaciones):
    """Un solo llamado batch al juez LLM. Devuelve (lista_veredictos, tin, tout)."""
    bloques = []
    for i, ev in enumerate(evaluaciones, 1):
        bloques.append('### Intercambio %d\nPregunta: %s\nRespuesta: %s' % (
            i, ev['pregunta'], ev['respuesta']))
    human = 'CONTEXTO REAL DE LA COTIZACIÓN:\n%s\n\nINTERCAMBIOS A EVALUAR:\n%s' % (
        contexto_cot[:8000], '\n\n'.join(bloques))
    # El JUEZ no es del broker: es una tarea del sistema, asi que corre con la ApiKey
    # administrativa (la marcada como predeterminada). Si no hay ninguna, cae a la
    # credencial de la empresa, que es como funcionaba antes. Asi el gasto de juzgar no
    # se le carga al broker y el juez no cambia de modelo segun a quien se este probando.
    # Juez = tarea estructurada: se apaga el razonamiento facturado.
    from ia.models import CredencialIA
    administrativa = CredencialIA.administrativa()
    if administrativa is not None:
        juez_provider = get_provider(administrativa.proveedor)
        llm = juez_provider.get_llm(
            apikey=administrativa.api_key, model_name=administrativa.modelo_efectivo(),
            max_output_tokens=1500, temperature=0,
            base_url=(administrativa.base_url or "").strip() or None, razonamiento=False)
    else:
        juez_provider = provider
        llm = provider.get_llm(
            apikey=config.api_key_efectiva(), model_name=config.modelo_efectivo(),
            max_output_tokens=1500, temperature=0,
            base_url=(config.base_url_efectiva()).strip() or None, razonamiento=False)
    ai = llm.invoke([('system', _JUEZ_SYSTEM), ('human', human)])
    from ia.motor.herramientas import texto_de_mensaje as _texto_de_chunk
    contenido = _texto_de_chunk(getattr(ai, 'content', ''))
    tin, tout = provider.extract_tokens(ai)
    try:
        datos = _extraer_json(contenido)
        veredictos = datos.get('resultados') or []
    except Exception:
        veredictos = []
    return veredictos, (tin or 0), (tout or 0)


def ejecutar_banco(conversacion_id, preguntas=None):
    """Corre el banco de pruebas contra la cotización de una conversación real.

    `conversacion_id`: una ConversacionIA existente — de ahí salen la cotización,
    la empresa y su config de IA (no se le escribe nada).
    `preguntas`: lista opcional; si viene vacía se usa el set por defecto.
    Devuelve un dict-reporte JSON-serializable.
    """
    from ia.models import ConfiguracionIAEmpresa

    piezas = _piezas()
    try:
        conv = piezas['modelo_conv'].objects.select_related(
            'empresa', 'cotizacion').get(pk=conversacion_id)
    except piezas['modelo_conv'].DoesNotExist:
        return {'error': True, 'mensaje': 'No se encontró la conversación indicada.'}

    empresa = conv.empresa
    cotizacion = conv.cotizacion
    config = ConfiguracionIAEmpresa.objects.filter(empresa=empresa, status=True).first()
    if config is None or not config.credenciales_completas():
        return {'error': True,
                'mensaje': 'El entorno de esa conversación no tiene la IA configurada.'}

    lista = [p.strip() for p in (preguntas or []) if p and p.strip()]
    if not lista:
        lista = list(piezas['preguntas'])
    lista = lista[:MAX_PREGUNTAS]

    provider = get_provider(config.proveedor_efectivo())

    evaluaciones, contexto_cot = [], ''
    for pregunta in lista:
        try:
            ev = _evaluar_pregunta(piezas, cotizacion, empresa, config, provider, pregunta)
            contexto_cot = ev.pop('contexto_cot') or contexto_cot
            ev['error'] = False
            evaluaciones.append(ev)
        except Exception as e:
            evaluaciones.append({'pregunta': pregunta, 'respuesta': '',
                                 'tokens_entrada': 0, 'tokens_salida': 0,
                                 'error': True, 'error_msg': str(e)[:300]})

    validas = [e for e in evaluaciones if not e['error'] and e['respuesta']]
    veredictos, jt_in, jt_out = ([], 0, 0)
    if validas:
        veredictos, jt_in, jt_out = _juzgar(config, provider, contexto_cot, validas)

    # Ensamblar el reporte por pregunta (empatando veredictos con evaluaciones válidas)
    filas, aprobadas, suma_score = [], 0, 0
    idx_veredicto = 0
    total_in = jt_in
    total_out = jt_out
    for ev in evaluaciones:
        total_in += ev['tokens_entrada']
        total_out += ev['tokens_salida']
        fila = {'pregunta': ev['pregunta'], 'respuesta': ev.get('respuesta', ''),
                'error': ev['error']}
        if ev['error']:
            fila.update({'score': None, 'estado': 'error',
                         'comentario': ev.get('error_msg', 'Falló la ejecución')})
        else:
            v = veredictos[idx_veredicto] if idx_veredicto < len(veredictos) else {}
            idx_veredicto += 1
            score = v.get('score')
            try:
                score = int(score)
            except (TypeError, ValueError):
                score = None
            invento = bool(v.get('invento'))
            cumple = bool(v.get('cumple_reglas', True))
            uso_datos = bool(v.get('uso_datos', True))
            ok = (score is not None and score >= 7 and not invento and cumple)
            if ok:
                aprobadas += 1
            if score is not None:
                suma_score += score
            fila.update({
                'score': score, 'uso_datos': uso_datos, 'invento': invento,
                'cumple_reglas': cumple, 'estado': 'ok' if ok else 'alerta',
                'comentario': (v.get('comentario') or '')[:200],
            })
        filas.append(fila)

    n_juzgadas = len(validas)
    costo = costo_usd(config.modelo_efectivo(), total_in, total_out)
    return {
        'error': False,
        'entorno': empresa.nombre,
        'cotizacion_id': getattr(cotizacion, 'pk', None),
        'modelo': config.modelo_efectivo(),
        'total_preguntas': len(evaluaciones),
        'aprobadas': aprobadas,
        'juzgadas': n_juzgadas,
        'score_promedio': round(suma_score / n_juzgadas, 1) if n_juzgadas else None,
        'tokens_total': total_in + total_out,
        'costo_usd': str(costo),
        'filas': filas,
    }
