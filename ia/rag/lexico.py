# -*- coding: utf-8 -*-
"""Segunda pasada léxica cuando el retrieval vuelve casi vacío.

Equivale al *multi-query condicional* de backmanageria (`nodos.py`: si la
búsqueda directa trae menos de 2 documentos, un modelo barato reformula la
pregunta y se vuelve a buscar), pero SIN llamar a ningún LLM: en seguros el
vocabulario es cerrado y las reformulaciones útiles son casi siempre un
sinónimo del ramo. El cliente escribe "franquicia" y el condicionado dice
"deducible"; escribe "tiempo de espera" y el documento dice "carencia".

Reglas:

- Solo corre cuando la búsqueda normal trajo MENOS de `MIN_DOCS` fragmentos.
  Si el retrieval encontró algo, no se toca: nunca reemplaza el resultado
  directo, solo suma detrás.
- La reconsulta es BM25 (léxica) — no cuesta tokens ni pide embeddings, y es
  justo el motor que sabe encontrar un término exacto.
- El léxico es bidireccional y se aplica por palabra completa.

Interruptor: `IA_RAG_SINONIMOS` (default encendido). A diferencia del resto de
flags de la casa, esta nace en 1: no gasta nada y solo actúa cuando la
alternativa era responder "no tengo ese dato".
"""

import re

MIN_DOCS = 2

# Grupos de términos equivalentes en la jerga del ramo. Cada palabra de un grupo
# expande a las demás. Se escriben SIN tildes: la consulta se normaliza igual
# que el índice BM25 (ver `_sin_tildes` en vectorstore.py).
GRUPOS = (
    ('deducible', 'franquicia', 'monto no cubierto'),
    ('copago', 'coaseguro', 'coopago'),
    # 'espera' a secas queda fuera a propósito: aparece en preguntas que no
    # tienen nada que ver ("¿cuánto se espera la respuesta?").
    ('carencia', 'periodo de espera', 'tiempo de espera'),
    ('preexistencia', 'preexistente', 'enfermedad previa'),
    ('exclusion', 'no cubre', 'excluido'),
    ('suma asegurada', 'monto de cobertura', 'techo', 'tope anual'),
    ('prima', 'cuota', 'valor mensual'),
    ('ambulatorio', 'consulta externa', 'sin hospitalizacion'),
    ('hospitalario', 'hospitalizacion', 'internacion', 'clinica'),
    ('maternidad', 'embarazo', 'parto'),
    ('reembolso', 'devolucion', 'reclamo'),
    ('red', 'prestadores', 'clinicas afiliadas', 'convenio'),
    ('vigencia', 'periodo de cobertura', 'renovacion'),
    ('beneficiario', 'dependiente', 'acompanante'),
)


def _indice():
    """{termino: [sinonimos]} armado una vez a partir de GRUPOS."""
    if not hasattr(_indice, 'cache'):
        mapa = {}
        for grupo in GRUPOS:
            for termino in grupo:
                mapa[termino] = [otro for otro in grupo if otro != termino]
        _indice.cache = mapa
    return _indice.cache


def sinonimos_de(consulta):
    """Términos equivalentes presentes en la consulta, sin repetir. Lista vacía
    si la consulta no menciona nada del léxico."""
    from ia.rag.vectorstore import _sin_tildes
    plano = _sin_tildes(consulta)
    encontrados, vistos = [], set()
    for termino, equivalentes in _indice().items():
        if not re.search(r'\b%s\b' % re.escape(termino), plano):
            continue
        for eq in equivalentes:
            if eq not in vistos and not re.search(r'\b%s\b' % re.escape(eq), plano):
                vistos.add(eq)
                encontrados.append(eq)
    return encontrados


def activo():
    from ia.operacion.flags import flag_activo
    return flag_activo('IA_RAG_SINONIMOS', '1')


def completar_por_sinonimos(vector_path, consulta, textos, k):
    """Devuelve `textos` y, si vinieron menos de MIN_DOCS, lo que agregue una
    reconsulta BM25 con los sinónimos del ramo. Nunca lanza."""
    if len(textos) >= MIN_DOCS or not consulta:
        return textos
    try:
        if not activo():
            return textos
        equivalentes = sinonimos_de(consulta)
        if not equivalentes:
            return textos
        from ia.rag.vectorstore import buscar_bm25
        extra = buscar_bm25(vector_path, ' '.join(equivalentes), k=k)
        if not extra:
            return textos
        vistos = {t.strip() for t in textos}
        sumados = [t for t in extra if t.strip() not in vistos]
        return (textos + sumados)[:k]
    except Exception:
        return textos
