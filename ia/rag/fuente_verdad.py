# -*- coding: utf-8 -*-
"""Fuente de verdad: pares pregunta→respuesta con aprobación editorial explícita,
servidos SIN LLM cuando la pregunta nueva es (casi) la misma.

Reemplaza el match por Jaccard de tokens (que solo veía palabras iguales:
"¿qué es el deducible?" y "¿me explicas el deducible?" no se encontraban) por
búsqueda SEMÁNTICA con umbral alto sobre los chunks aprobados (`editorial` de
Operación IA y los `qa_feedback` heredados) del RAG general, con caída a Jaccard
cuando no hay embeddings. Portado de backmanageria (`motor_moodle/fuente_verdad.py`).

Guarda de seguridad que se conserva: nunca se reutiliza una respuesta con
montos ($) — los precios son de cada cotización.
"""

import logging
import re

logger = logging.getLogger(__name__)

_PRECIO_RE = re.compile(r'\$\s?\d|\d+[.,]\d{2}\s*(usd|d[oó]lares)', re.IGNORECASE)
UMBRAL_SEMANTICO = 0.86     # relevancia mínima (0..1) para servir sin LLM
UMBRAL_JACCARD = 0.72       # fallback léxico (igual que antes)
_MARCA_RESPUESTA = 'Respuesta validada:'
_MARCA_PREGUNTA = 'Pregunta frecuente de clientes:'
# Contenido aprobado en Operación IA (ia/rag/editorial.py). Es lo único que se
# aprueba hoy: los `qa_feedback` del 👍 ya no se indexan, y antes este módulo solo
# reconocía esos, así que el atajo 'aprendida' nunca encontraba nada. Se exige la
# línea "Fuente:" para no servir una respuesta que el troceado dejó a medias.
_EDITORIAL_RE = re.compile(r'PREGUNTA:\s*(?P<q>.+?)\s*\nRESPUESTA:\s*(?P<r>.+?)\s*\nFuente:', re.DOTALL)
TIPOS_VALIDADOS = ('qa_feedback', 'editorial')


def _es_validada(metadata):
    metadata = metadata or {}
    return metadata.get('tipo') in TIPOS_VALIDADOS and metadata.get('aprobado_editorial') is True


def _partir_qa(texto):
    texto = texto or ''
    editorial = _EDITORIAL_RE.search(texto)
    if editorial:
        return editorial.group('q').strip(), editorial.group('r').strip()
    if _MARCA_RESPUESTA not in texto:
        return None, None
    q, r = texto.split(_MARCA_RESPUESTA, 1)
    return q.replace(_MARCA_PREGUNTA, '').strip(), r.strip()


def _semantica(rag, pregunta):
    """Mejor respuesta validada por similitud de embeddings, o None."""
    from ia.rag.vectorstore import VectorStoreManagerCotizacion, embedding_query_cacheado
    proveedor, key, url = rag.credenciales_embeddings_completas()
    if not key:
        return None
    manager = VectorStoreManagerCotizacion(proveedor, key, base_url=url)
    vs = manager.cargar(rag.vectorstore_path)
    if vs is None:
        return None
    vector = embedding_query_cacheado(manager.embeddings, pregunta)
    from ia.rag.vectorstore import _es_unitario, _relevancia_por_coseno
    if not _es_unitario(vector):
        # Embedder que no normaliza (Ollama…): la relevancia por defecto no sirve.
        pares = [(d, rel) for d, rel in _relevancia_por_coseno(vs, vector, 24) if _es_validada(d.metadata)][:6]
        fn = lambda rel: rel   # noqa: E731 — ya viene en la escala de relevancia
    else:
        fn = vs._select_relevance_score_fn()
        try:
            pares = vs.similarity_search_with_score_by_vector(
                vector, k=6, filter={'aprobado_editorial': True})
        except TypeError:
            pares = [(d, s) for d, s in vs.similarity_search_with_score_by_vector(vector, k=24)
                     if _es_validada(d.metadata)][:6]
    mejor, mejor_score = None, 0.0
    for doc, score in pares:
        if not _es_validada(doc.metadata):
            continue
        rel = fn(score)
        if rel is None or rel < UMBRAL_SEMANTICO or rel <= mejor_score:
            continue
        _q, r = _partir_qa(doc.page_content)
        if r:
            mejor, mejor_score = r, rel
    return mejor


def _lexica(rag, pregunta):
    """Fallback Jaccard sobre el índice de texto (sin embeddings)."""
    from ia.rag.vectorstore import cargar_chunks, candidatos_por_tokens, _tokenizar
    toks_pregunta = set(_tokenizar(pregunta))
    if len(toks_pregunta) < 3:
        return None
    chunks = cargar_chunks(rag.vectorstore_path)
    mejor, mejor_score = None, 0.0
    for idx in candidatos_por_tokens(rag.vectorstore_path, pregunta):
        if idx >= len(chunks):
            continue
        ch = chunks[idx]
        if not _es_validada(ch.get('m')):
            continue
        q, r = _partir_qa(ch.get('c') or '')
        if not q:
            continue
        toks_q = set(_tokenizar(q))
        union = toks_pregunta | toks_q
        score = len(toks_pregunta & toks_q) / float(len(union)) if union else 0.0
        if score > mejor_score:
            mejor_score, mejor = score, r
    return mejor if mejor_score >= UMBRAL_JACCARD else None


def _hay_validadas(rag):
    """¿El índice tiene al menos un par aprobado? Lee los chunks (en caché por mtime):
    sin esto cada turno pagaba un embedding y cargaba el FAISS para no encontrar nada."""
    from ia.rag.vectorstore import cargar_chunks
    return any(_es_validada(ch.get('m')) for ch in cargar_chunks(rag.vectorstore_path))


def respuesta_validada(rag, pregunta):
    """Respuesta validada reutilizable para `pregunta`, o None. `rag` es el
    registro del RAG general del ramo (RagAseguradora / RagAseguradora).
    Nunca lanza."""
    if rag is None or not getattr(rag, 'vectorstore_path', '') or not (pregunta or '').strip():
        return None
    try:
        if not _hay_validadas(rag):
            return None
        respuesta = None
        try:
            respuesta = _semantica(rag, pregunta)
        except Exception as e:
            logger.debug('Fuente de verdad semántica no disponible: %s', e)
        if respuesta is None:
            respuesta = _lexica(rag, pregunta)
        if respuesta and not _PRECIO_RE.search(respuesta):
            return respuesta
    except Exception as e:
        logger.warning('Fuente de verdad falló: %s', e)
    return None
