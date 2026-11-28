# -*- coding: utf-8 -*-
"""Revisión de lo que sale del modelo antes de guardarlo y mostrarlo, a 0 tokens.

Portado de backmanagercne (`motor/turno/saneo_salida.py`, `humanizacion.py`) y de
la verificación de backmanageria (`motor_moodle/verificacion.py`), 2026-10-07:

- **Eco interno**: un modelo puede devolver, en vez de una respuesta, sus propias
  reglas o los bloques del contexto. Se detecta por las marcas que SOLO existen en el
  prompt y por ventanas de 120 caracteres copiadas de las reglas; se reemplaza por un
  aviso honesto.
- **Montos sin respaldo**: cada `$` de la respuesta debe estar en el contexto que
  recibió el modelo (cotización, RAG). Un monto inventado es el peor error de un
  cotizador; no se puede borrar de un texto ya transmitido, así que se marca en el
  consumo, se registra en el log y la respuesta no entra a las cachés.
- **Ánimo**: frustración, enojo, urgencia o duda del cliente se traducen en una línea
  de estilo para el cierre del prompt (parte volátil: no rompe el prefijo cacheable).
- **Español neutro**: el prompt pide tuteo de Ecuador, pero un modelo se desvía a
  ratos al voseo; se corrige por código.
"""
import re

_VENTANA = 120

_RE_MARCAS_INTERNAS = re.compile(
    r'=== CONTEXTO ===|=== FIN DEL CONTEXTO ===|DATOS DE CONTACTO DEL ASESOR \(|PANTALLA ACTUAL:|'
    r'CANDADO DE ALCANCE|REGLAS OBLIGATORIAS|\[DATOS YA LE[IÍ]DOS\]|INSTRUCCIONES ADICIONALES DEL BROKER|'
    r'<<<CONVERSACION_CITADA|FIN_CONVERSACION_CITADA>>>|DOCUMENTOS DE REFERENCIA escritos por|'
    r'ENLACE PARA COTIZAR DE NUEVO \(|MODO VOZ \(tiene prioridad|function calling|tool_choice')

MENSAJE_ECO = ('Esta vez no pude armar bien la respuesta. 🙏 ¿Me repites tu pregunta con otras '
               'palabras? Si prefieres, tu asesor te ayuda de inmediato.')


def _norm(texto):
    return re.sub(r'\s+', ' ', texto or '').strip()


def _ventanas(texto, ancho=_VENTANA):
    n = len(texto)
    if n < ancho:
        return []
    return [texto[p:p + ancho] for p in (0, n // 3, (2 * n) // 3, n - ancho)]


def es_eco_interno(texto, reglas=''):
    """True si `texto` reproduce el prompt en vez de responder: una marca interna o una
    ventana de 120 caracteres copiada literal de las reglas."""
    t = _norm(texto)
    if not t:
        return False
    if _RE_MARCAS_INTERNAS.search(texto or ''):
        return True
    reglas = _norm(reglas)
    return bool(reglas) and any(v in reglas for v in _ventanas(t))


_RE_MONTO = re.compile(r'\$\s?(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)')


def _valor(texto):
    """'1.234,56' / '1,234.56' / '52,41' / '80' → Decimal normalizado (str), o None."""
    from decimal import Decimal, InvalidOperation
    t = texto.strip()
    if re.search(r'[.,]\d{1,2}$', t):
        entero, dec = t[:-len(re.search(r'[.,](\d{1,2})$', t).group(0))], re.search(r'[.,](\d{1,2})$', t).group(1)
    else:
        entero, dec = t, ''
    entero = re.sub(r'[.,]', '', entero)
    try:
        return '{:f}'.format(Decimal('%s.%s' % (entero or '0', dec or '0')).normalize())
    except InvalidOperation:
        return None


def montos(texto):
    """Conjunto de montos ($) normalizados de un texto."""
    return {v for v in (_valor(m) for m in _RE_MONTO.findall(texto or '')) if v is not None}


def _numeros(texto):
    """Todos los números del contexto, normalizados (con o sin $): un precio de la
    tabla viene sin símbolo ('prima_mensual: 52.41')."""
    salida = set()
    for m in re.findall(r'\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?', texto or ''):
        v = _valor(m)
        if v is not None:
            salida.add(v)
    return salida


def montos_sin_respaldo(respuesta, contexto):
    """Montos de la respuesta que no aparecen en ningún número del contexto. Un total
    que el modelo SUMÓ (prima × 12, dos miembros) también sale aquí: se marca para
    revisión, no se corrige."""
    dichos = montos(respuesta)
    if not dichos:
        return []
    return sorted(dichos - _numeros(contexto), key=lambda v: float(v))


_ANIMO_PATRONES = (
    ('frustracion', re.compile(
        r'\b(no\s+(funciona|sirve|anda|va)|est[aá]\s+mal|muy\s+mal|harto|harta|basta|'
        r'no\s+puede\s+ser|p[eé]simo|inserv[ií]ble|in[uú]til|odio|fatal|no\s+me\s+(ayuda|sirve))\b',
        re.IGNORECASE | re.UNICODE)),
    ('enojo', re.compile(
        r'\b(furios[oa]|enojad[oa]|molest[oa]|bronca|estafa|ladr[oó]n|mentira|denuncia|abuso)\b',
        re.IGNORECASE | re.UNICODE)),
    ('urgencia', re.compile(
        r'\b(urgente|urg[eé]|ya\s+mismo|lo\s+antes\s+posible|pero\s+ya|necesito\s+(ya|ahora)|'
        r'apurad[oa]|emergencia)\b', re.IGNORECASE | re.UNICODE)),
    ('duda', re.compile(
        r'\b(no\s+entiendo|no\s+entend[ií]|no\s+s[eé]\s+si|c[oó]mo\s+funciona|me\s+explicas|'
        r'm[aá]s\s+info|confundid[oa])\b', re.IGNORECASE | re.UNICODE)),
)
_GUIAS_ANIMO = {
    'frustracion': 'El cliente está frustrado: valida su molestia en una frase, luego resuelve, y si '
                   'no puedes resolverlo ofrécele el contacto de su asesor.',
    'enojo': 'El cliente está molesto: responde con calma, sin discutir ni justificarte, y ofrécele '
             'hablar con su asesor.',
    'urgencia': 'El cliente tiene prisa: responde corto y directo, con el siguiente paso concreto.',
    'duda': 'El cliente no termina de entender: explica paso a paso, con un ejemplo cotidiano, y '
            'ofrece decirlo de otra forma.',
}
_ORDEN_ANIMO = ('enojo', 'frustracion', 'urgencia', 'duda')


def detectar_animo(texto):
    """(etiqueta, guía) o ('neutral', ''). El tono negativo manda sobre los demás."""
    detectados = {nombre for nombre, rx in _ANIMO_PATRONES if rx.search(texto or '')}
    for etiqueta in _ORDEN_ANIMO:
        if etiqueta in detectados:
            return etiqueta, _GUIAS_ANIMO[etiqueta]
    return 'neutral', ''


_MAPA_VOSEO = {
    'podés': 'puedes', 'tenés': 'tienes', 'querés': 'quieres', 'necesitás': 'necesitas',
    'preferís': 'prefieres', 'decís': 'dices', 'sabés': 'sabes', 'hacés': 'haces', 'sos': 'eres',
    'mirá': 'mira', 'fijate': 'fíjate', 'decime': 'dime', 'contame': 'cuéntame', 'avisame': 'avísame',
    'dejame': 'déjame', 'probá': 'prueba', 'revisá': 'revisa', 'escribí': 'escribe', 'elegí': 'elige',
    'completá': 'completa', 'respondé': 'responde', 'explicá': 'explica', 'cerrá': 'cierra',
    'consultá': 'consulta', 'comparalos': 'compáralos', 'acá': 'aquí',
}
_RE_VOSEO = re.compile(r'\b(' + '|'.join(sorted(map(re.escape, _MAPA_VOSEO), key=len, reverse=True)) + r')\b',
                       re.IGNORECASE)


def _reemplazo(m):
    original = m.group(1)
    nuevo = _MAPA_VOSEO.get(original.lower(), original)
    return nuevo[:1].upper() + nuevo[1:] if original[:1].isupper() else nuevo


def neutralizar_voseo(texto):
    return _RE_VOSEO.sub(_reemplazo, texto or '')


def revisar(respuesta, reglas='', contexto=''):
    """(respuesta final, marcas para los metadatos). Nunca lanza."""
    marcas = {}
    try:
        if es_eco_interno(respuesta, reglas):
            marcas['eco_interno'] = True
            return MENSAJE_ECO, marcas
        sin_respaldo = montos_sin_respaldo(respuesta, contexto)
        if sin_respaldo:
            marcas['montos_sin_respaldo'] = sin_respaldo
        corregida = neutralizar_voseo(respuesta)
        if corregida != respuesta:
            marcas['voseo_corregido'] = True
        return corregida, marcas
    except Exception:
        return respuesta, marcas
