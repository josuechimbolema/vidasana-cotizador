# -*- coding: utf-8 -*-
"""Decisiones baratas (sin LLM) sobre QUÉ contexto merece cada pregunta.

Portado del motor de backmanageria/agents_ai (2026-08-24), donde se midió que
buena parte de los tokens de entrada eran contexto que la pregunta nunca usó.

Tres piezas, todas deterministas y compartidas por el asistente vehicular y
el de asistencia médica:

1. `es_pregunta_directa(pregunta)` — la pregunta se contesta con los datos
   inline de la cotización (precio, cuota, cuál es más barato, cómo pago,
   contacto). Para esas NO hace falta ni el RAG (un embedding + hasta 4.000
   chars) ni los PDFs de los planes (hasta 14.000 chars). Los patrones son
   estrechos a propósito: ante la duda se manda todo, igual que antes.

2. `expandir_query(pregunta, historial)` — enriquece el texto que se manda al
   RETRIEVAL (no al prompt) cuando la pregunta es un seguimiento corto
   ("¿y el deducible?", "¿eso incluye grúa?") que por sí sola no tiene
   semántica suficiente para encontrar el fragmento correcto. Capas, de la más
   a la menos confiable: pregunta actual → última pregunta del cliente → extracto
   de la última respuesta del asistente. Una pregunta corta CON tema propio
   ("¿qué farmacias puedo usar?") no se expande: mezclarle el tema anterior la
   desviaba (tras hablar de maternidad buscaba maternidad y perdía las farmacias).

3. Cache de embedding de la consulta por turno — vive en `vectorstore.py`
   (`embedding_query_cacheado`). El contexto multi-RAG (tenant + N aseguradoras
   + general) embebía la MISMA pregunta N veces por turno: N-1 llamadas de red
   y N-1 filas de consumo de más.
"""

import re

# Seguimiento corto: por debajo de esto la pregunta sola no le dice nada al RAG.
MAX_CHARS_SEGUIMIENTO = 40
# Cuánto de la última respuesta del asistente se pega como ancla del retrieval.
MAX_CHARS_ANCLA_IA = 220
MAX_CHARS_ANCLA_HUMANO = 160

# Pregunta que se resuelve con lo que ya está en el bloque inline de la
# cotización: precios, cuotas, forma de pago, contacto, cuál es más barato/caro.
_DIRECTA_RE = re.compile(
    r'('
    r'(cu[aá]nto|qu[eé]\s+valor|qu[eé]\s+precio|a\s+cu[aá]nto)\b.{0,50}'
    r'(cuesta|vale|sale|pago|pagar|es\s+la\s+(prima|cuota)|mensual|anual|al\s+mes|al\s+a[nñ]o)|'
    r'(precio|valor|costo|prima|cuota)\s+(del?|de\s+la)?\s*(plan|mensual|anual|total)|'
    r'cu[aá]l\s+(es\s+)?(el\s+)?m[aá]s\s+(barat[oa]|econ[oó]mic[oa]|car[oa])|'
    r'(c[oó]mo|d[oó]nde|cu[aá]ndo)\s+(se\s+)?(pago|pagar|puedo\s+pagar|contrat|compr)|'
    r'(formas?|m[eé]todos?|medios?)\s+de\s+pago|'
    r'(tel[eé]fono|whatsapp|correo|contacto|n[uú]mero)\s+(del?|de\s+la)?\s*(asesor|agente|broker|br[oó]ker|empresa)|'
    r'(hablar|comunicar|contactar)(me)?\s+con\s+(un|el|alguien|asesor)'
    r')', re.IGNORECASE | re.UNICODE)

# Si además pregunta por coberturas/condiciones/comparaciones, YA no es directa:
# ahí el RAG y los PDFs sí aportan.
_NO_DIRECTA_RE = re.compile(
    r'(cobertur|cubre|cubren|incluy|ampar|deducible|exclu|asistencia|gr[uú]a|'
    r'reposici|robo|choque|siniestro|hospital|cl[ií]nica|carencia|preexist|'
    r'diferenci|comparar?|conviene|recomiend|por\s+qu[eé]|condici|requisit|'
    r'documento|vigencia|renov|cancel)', re.IGNORECASE | re.UNICODE)

MAX_CHARS_PREGUNTA_DIRECTA = 140

# Señales de que la pregunta se apoya en lo anterior ("¿y el deducible?",
# "¿eso incluye…?", "¿también cubre…?").
_SEGUIMIENTO_RE = re.compile(
    r'^\W*(y|e|o)\b|\b(eso|esa|ese|esto|esta|este|ello|aquel|aquella|lo\s+mismo|el\s+mismo|la\s+misma|'
    r'tambi[eé]n|ah[ií]|dicho|dicha)\b', re.IGNORECASE | re.UNICODE)
# Palabras que no dan tema (interrogativos, verbos y conectores frecuentes).
_SIN_TEMA = frozenset((
    'que', 'qué', 'cual', 'cuál', 'cuales', 'cuáles', 'como', 'cómo', 'cuanto', 'cuánto', 'cuanta', 'cuánta',
    'donde', 'dónde', 'cuando', 'cuándo', 'quien', 'quién', 'por', 'para', 'con', 'sin', 'del', 'los', 'las',
    'una', 'uno', 'unos', 'unas', 'hay', 'tiene', 'tienen', 'tengo', 'puedo', 'puede', 'pueden', 'usar',
    'es', 'son', 'mas', 'más', 'muy', 'mi', 'mis', 'me', 'te', 'le', 'se', 'si', 'sí', 'no', 'el', 'la',
    'lo', 'un', 'al', 'de', 'en', 'a', 'y', 'o', 'dime', 'saber', 'quiero', 'hola', 'plan', 'planes'))


def es_seguimiento(pregunta):
    """True si la pregunta depende de lo anterior para tener sentido: empieza
    con "y…", usa "eso/ese/también…" o no trae ninguna palabra con tema propio."""
    texto = (pregunta or '').strip()
    if _SEGUIMIENTO_RE.search(texto):
        return True
    palabras = re.findall(r'[a-záéíóúñü]+', texto.lower())
    return not any(len(p) > 3 and p not in _SIN_TEMA for p in palabras)


def es_pregunta_directa(pregunta):
    """True si la pregunta se contesta con el bloque inline de la cotización y
    NO necesita RAG ni PDFs. Conservador: cualquier señal de cobertura/
    condición devuelve False."""
    texto = (pregunta or '').strip()
    if not texto or len(texto) > MAX_CHARS_PREGUNTA_DIRECTA:
        return False
    if _NO_DIRECTA_RE.search(texto):
        return False
    return bool(_DIRECTA_RE.search(texto))


def _limpiar_extracto(texto, tope):
    """Primer tramo de un mensaje sin formato markdown del asistente."""
    texto = re.sub(r'[*_#`>\-]+', ' ', texto or '')
    texto = re.sub(r'\s+', ' ', texto).strip()
    return texto[:tope]


def expandir_query(pregunta, historial):
    """Texto para el RETRIEVAL. `historial` = lista de (role, contenido) en
    orden cronológico (la misma que va al prompt).

    Si la pregunta es larga se usa tal cual: ya trae su semántica. Si es un
    seguimiento corto, se le suman la última pregunta del cliente y un extracto
    de la última respuesta, que es donde está el tema del que habla el "eso".
    Nunca lanza; ante cualquier rareza devuelve la pregunta original."""
    pregunta = (pregunta or '').strip()
    if not historial or len(pregunta) > MAX_CHARS_SEGUIMIENTO or not es_seguimiento(pregunta):
        return pregunta
    try:
        ultimo_humano = ''
        ultima_ia = ''
        for role, contenido in reversed(historial):
            if role == 'human' and not ultimo_humano:
                ultimo_humano = _limpiar_extracto(contenido, MAX_CHARS_ANCLA_HUMANO)
            elif role == 'ai' and not ultima_ia:
                ultima_ia = _limpiar_extracto(contenido, MAX_CHARS_ANCLA_IA)
            if ultimo_humano and ultima_ia:
                break
        partes = [pregunta]
        if ultimo_humano and ultimo_humano.lower() != pregunta.lower():
            partes.append(ultimo_humano)
        if ultima_ia:
            partes.append(ultima_ia)
        return ' '.join(p for p in partes if p)
    except Exception:
        return pregunta
