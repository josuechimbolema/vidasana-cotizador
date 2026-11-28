# -*- coding: utf-8 -*-
"""Parámetros del motor RAG común (búsqueda híbrida FAISS + BM25), iguales para
todos los agentes."""

# La búsqueda es híbrida: FAISS (semántica) + BM25 (palabras exactas). Antes se
# concatenaban; ahora se fusionan por Reciprocal Rank Fusion, que premia al
# fragmento que aparece bien rankeado en AMBAS listas.
RRF_K = 60                          # constante de amortiguación estándar de RRF

# Umbral de relevancia semántica (0..1) para descartar fragmentos flojos.
# 0 = desactivado (siempre entran los top-k, comportamiento anterior a jul/2026).
# 0.35 es conservador: saca la basura evidente sin vaciar el contexto.
# Si el filtro dejaría menos de RRF_MIN_TRAS_UMBRAL fragmentos, se ignora —
# vale más un contexto flojo que ningún contexto.
SCORE_MIN_SEMANTICO = 0.35
RRF_MIN_TRAS_UMBRAL = 2

# Un fragmento BM25 con puntaje menor a este % del mejor es ruido léxico.
BM25_RATIO_MIN = 0.25
