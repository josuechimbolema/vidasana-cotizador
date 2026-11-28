# -*- coding: utf-8 -*-
"""Interruptores del motor IA editables desde BD, sin deploy.

Patrón portado de backmanageria ("cada flag nace apagado y se enciende
midiendo"): la clave vive en /seguridad/configuracion/ (tab Credenciales API,
`get_credencial`) y se lee con cache de 60 s para no golpear la BD en cada
fragmento. Ante cualquier fallo (tabla ausente, migración pendiente) se
devuelve el default — un flag jamás tumba un turno.

Flags en uso:
  IA_RAG_ABSTENCION  ('0'): si nada supera el umbral semántico, contexto VACÍO
                     en vez de inyectar fragmentos irrelevantes (CRAG).
  IA_RAG_COMPRESION  ('0'): compresión extractiva de los fragmentos del RAG
                     (oraciones relevantes a la pregunta + vecinas).
  IA_IDEMPOTENCIA_TTL ('90'): TTL del lock de turno (ver funciones/idempotencia).
  IA_LLM_RESILIENCIA ('1'): reintento 429 de ritmo, respuesta vacía por
                     razonamiento y aviso de recorte (ver funciones/llamada).
  IA_CACHE_SEMANTICO ('0'): caché de respuestas de conocimiento general por
                     similitud entre cotizaciones (ver funciones/cache_semantico).
  (El corte por títulos de funciones/chunk_semantico NO tiene flag: siempre
  activo al indexar texto pegado y PDF/TXT; el catálogo no pasa por ahí.)
"""
import time

_cache = {}
_TTL = 60


def valor_flag(clave, default=''):
    """Valor crudo de la credencial/flag, cacheado 60 s. Nunca lanza."""
    ahora = time.time()
    hit = _cache.get(clave)
    if hit is not None and hit[0] > ahora:
        return hit[1]
    valor = default
    try:
        from seguridad.funciones_credenciales_api import get_credencial
        crudo = get_credencial(clave)
        if crudo is not None and str(crudo).strip() != '':
            valor = str(crudo).strip()
    except Exception:
        pass
    _cache[clave] = (ahora + _TTL, valor)
    return valor


def flag_activo(clave, default='0'):
    return valor_flag(clave, default).lower() in ('1', 'true', 'si', 'sí', 'on')
