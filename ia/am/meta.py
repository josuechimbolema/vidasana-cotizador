# -*- coding: utf-8 -*-
"""Respuestas deterministas a las preguntas "meta" más repetidas del chat.

Son preguntas cuya respuesta ya está en la base de datos y NO necesita que un
LLM la redacte: cuántos planes hay, cuál es el más barato, qué aseguradoras
participan, cuánto sale al mes. Antes cada una de estas armaba el contexto
completo (planes + PDFs + RAG ≈ 27.000 caracteres) y pagaba un turno entero de
LLM para leer un número que ya teníamos.

Reglas de diseño:
- Los patrones son ESTRECHOS a propósito. Ante la mínima duda se devuelve None y
  responde el LLM: una respuesta robótica fuera de lugar cuesta más que los
  tokens que ahorra.
- Se respeta el foco por plan (`plan_ids`), igual que el contexto normal.
- El formato de salida imita el del asistente (viñetas "- ", **negritas**) para
  que el cliente no note el cambio de motor.
"""

import re

# "¿cuántos planes/opciones tengo?"
_CUANTOS_RE = re.compile(
    r'^\W*(cu[aá]nt[oa]s)\s+(planes?|opciones?|alternativas?|cotizaciones?|'
    r'aseguradoras?|compa[nñ][ií]as?)\b', re.IGNORECASE | re.UNICODE)

# "¿cuál es el más barato / económico?" (y su opuesto)
_BARATO_RE = re.compile(
    r'(m[aá]s\s+(barat[oa]|econ[oó]mic[oa]|accesible|conveniente\s+en\s+precio)|'
    r'menor\s+(precio|valor|costo)|el\s+m[aá]s\s+bajo)', re.IGNORECASE | re.UNICODE)
_CARO_RE = re.compile(
    r'(m[aá]s\s+car[oa]|mayor\s+(precio|valor|costo)|el\s+m[aá]s\s+alto)',
    re.IGNORECASE | re.UNICODE)

# "¿qué aseguradoras me cotizaron?"
_ASEGURADORAS_RE = re.compile(
    r'^\W*(qu[eé]|cu[aá]les)\s+(aseguradoras?|compa[nñ][ií]as?|empresas?)\b',
    re.IGNORECASE | re.UNICODE)

# Si la pregunta trae además otra intención (por qué, cuál me conviene,
# diferencias, coberturas…), NO es una pregunta meta: que la responda el LLM.
_DESCARTE_RE = re.compile(
    r'(por\s+qu[eé]|cu[aá]l\s+me\s+conviene|recomiend|diferenci|comparar?|'
    r'cobertur|cubre|cubren|incluye|incluyen|ampar|protege|deducible|excluye|'
    r'explic|qu[eé]\s+significa|sirve|conviene|mejor)', re.IGNORECASE | re.UNICODE)

MAX_CHARS_PREGUNTA_META = 90   # las preguntas meta son cortas por naturaleza


def _precio(detalle):
    """Precio ANUAL comparable del plan (0 si no hay dato)."""
    try:
        return float(detalle.prima_anual or (detalle.prima_mensual or 0) * 12)
    except (TypeError, ValueError):
        return 0.0


def _nombre_plan(detalle):
    try:
        return (detalle.plan.nombre if detalle.plan else "") or "Plan"
    except Exception:
        return "Plan"


def _nombre_aseguradora(detalle):
    try:
        return (detalle.aseguradora.nombre if detalle.aseguradora else "").strip()
    except Exception:
        return ""


def _monto(valor):
    """«$1.234,56», como lo ve el cliente en la tarjeta del plan."""
    from cotizador_am.funciones_presentacion import dinero
    return dinero(valor or 0)


def _linea_plan(detalle):
    mensual = getattr(detalle, "prima_mensual", 0) or 0
    dental = getattr(detalle, "plan_dental", None)
    linea = '- **%s — %s**%s: %s al mes' % (
        _nombre_aseguradora(detalle) or 'Aseguradora', _nombre_plan(detalle),
        (' (Dental: %s)' % dental.nombre) if dental is not None else '', _monto(mensual))
    if mensual:
        linea += ' (%s al año)' % _monto(_precio(detalle))
    return linea


def _detalles_en_foco(cotizacion, plan_ids=None):
    """Los planes cotizados en foco. Vacío si todavía no hay cotización (paso 1).

    Esto miraba `cotizacion.cotizaciondetalle_set`, que es de mgaseguros y no existe en
    `CotizacionAM`: la excepción se la comía el `except` de arriba y el atajo sin LLM
    NUNCA respondía — «¿cuántos planes?» y «¿cuál es el más barato?» pagaban una llamada
    al modelo pudiendo salir de la base.
    """
    if cotizacion is None:
        return []
    from types import SimpleNamespace
    from cotizador_am.funciones_presentacion import opciones_por_producto

    opciones = [o for o in opciones_por_producto(cotizacion) if o['completa']]
    detalles = [SimpleNamespace(
        pk=o['plan_cotizado'].pk, aseguradora=o['aseguradora'], plan=o['plan'],
        plan_dental=o['plan_dental'], prima_mensual=o['total_mensual'],
        prima_anual=o['total_anual'], cps={p['plan_cotizado'].pk for p in o['personas']},
    ) for o in opciones]
    detalles.sort(key=lambda d: d.prima_mensual)
    if plan_ids:
        pedidos = {int(x) for x in plan_ids if str(x).isdigit()}
        filtrados = [d for d in detalles if d.cps & pedidos]
        if filtrados:
            return filtrados
    return detalles

def respuesta_meta(cotizacion, pregunta, plan_ids=None):
    """Respuesta determinista, o None si la pregunta no es claramente meta."""
    texto = (pregunta or '').strip()
    if not texto or len(texto) > MAX_CHARS_PREGUNTA_META:
        return None
    if _DESCARTE_RE.search(texto):
        return None

    quiere_cuantos = bool(_CUANTOS_RE.search(texto))
    quiere_barato = bool(_BARATO_RE.search(texto))
    quiere_caro = bool(_CARO_RE.search(texto))
    quiere_aseguradoras = bool(_ASEGURADORAS_RE.search(texto))
    if not (quiere_cuantos or quiere_barato or quiere_caro or quiere_aseguradoras):
        return None
    # Dos intenciones a la vez ya no es una pregunta simple.
    if sum([quiere_cuantos, quiere_barato, quiere_caro, quiere_aseguradoras]) > 1:
        return None

    try:
        detalles = _detalles_en_foco(cotizacion, plan_ids)
    except Exception:
        return None
    if not detalles:
        return None

    con_precio = [d for d in detalles if _precio(d) > 0]

    if quiere_aseguradoras:
        nombres = []
        for d in detalles:
            nombre = _nombre_aseguradora(d)
            if nombre and nombre not in nombres:
                nombres.append(nombre)
        if not nombres:
            return None
        if len(nombres) == 1:
            return 'Su cotización es con **%s**. ¿Quiere que le explique su plan?' % nombres[0]
        return ('En su cotización participan **%s** aseguradoras:\n%s\n\n'
                '¿Le explico los planes de alguna en particular?' % (
                    len(nombres), '\n'.join('- **%s**' % n for n in nombres)))

    if quiere_cuantos:
        if len(detalles) == 1:
            return ('Tiene **1 opción** en esta cotización:\n%s\n\n'
                    '¿Quiere que le explique qué cubre?' % _linea_plan(detalles[0]))
        return ('Tiene **%s opciones** para elegir:\n%s\n\n'
                '¿Sobre cuál quiere saber más?' % (
                    len(detalles), '\n'.join(_linea_plan(d) for d in detalles)))

    if not con_precio:
        return None

    if quiere_barato:
        elegido = min(con_precio, key=_precio)
        etiqueta, cierre = 'más económico', ('Ojo: el precio no lo es todo — si quiere, '
                                             'le comparo qué cubre cada uno.')
    else:
        elegido = max(con_precio, key=_precio)
        etiqueta, cierre = 'de mayor valor', ('Suele costar más porque cubre más; '
                                              'si quiere le detallo qué incluye.')

    if len(con_precio) == 1:
        return 'Solo tiene un plan cotizado:\n%s' % _linea_plan(elegido)

    return 'El plan %s es:\n%s\n\nLos demás:\n%s\n\n%s' % (
        etiqueta, _linea_plan(elegido),
        '\n'.join(_linea_plan(d) for d in con_precio if d.pk != elegido.pk),
        cierre)
