# -*- coding: utf-8 -*-
"""Idempotencia compartida por chat síncrono y streaming.

La clave incluye conversación, pregunta, foco e identificador del envío. El
widget conserva ese identificador al recurrir de SSE al POST clásico. El caché
compartido distingue nuevo/en_curso/listo. TTL predeterminado: 300 segundos,
configurable con IA_IDEMPOTENCIA_TTL (0 desactiva la protección).
Los clientes antiguos sin turno_id conservan deduplicación temporal por texto.
"""
import hashlib
import json
import logging

logger = logging.getLogger(__name__)

_TTL_DEFAULT = 300
_EN_CURSO = '__en_curso__'


def _cache():
    from django.core.cache import caches
    return caches['general']


def _ttl():
    """TTL en segundos desde Credenciales API; 0 apaga la idempotencia."""
    try:
        from seguridad.funciones_credenciales_api import get_credencial
        crudo = (get_credencial('IA_IDEMPOTENCIA_TTL') or '').strip()
        if crudo:
            return max(0, int(crudo))
    except Exception:
        pass
    return _TTL_DEFAULT


def clave_turno(prefijo, conversacion_id, pregunta, turno_id='', foco=None):
    """Clave estable del turno: misma conversación + mismo texto = mismo turno."""
    crudo = json.dumps([prefijo, conversacion_id, (pregunta or '').strip(),
                        str(turno_id or '')[:80], foco or []], sort_keys=True)
    return 'ia_turno:%s' % hashlib.sha1(crudo.encode('utf-8')).hexdigest()


def turno_iniciar(clave):
    """('nuevo'|'listo'|'en_curso', payload). Nunca lanza: ante cualquier fallo
    del cache se responde 'nuevo' — mejor procesar dos veces que no responder."""
    ttl = _ttl()
    if not ttl:
        return 'nuevo', None
    try:
        cache = _cache()
        if cache.add(clave, _EN_CURSO, ttl):
            return 'nuevo', None
        actual = cache.get(clave)
        if actual == _EN_CURSO or actual is None:
            return 'en_curso', None
        return 'listo', json.loads(actual)
    except Exception:
        logger.warning('Idempotencia de turno no disponible; se procesa normal',
                       exc_info=True)
        return 'nuevo', None


def turno_guardar(clave, payload):
    """Guarda la respuesta terminada para que el retry reciba la MISMA. Best-effort."""
    if not _ttl():
        return
    try:
        _cache().set(clave, json.dumps(payload), _ttl())
    except Exception:
        logger.warning('No se pudo guardar el payload idempotente', exc_info=True)


def turno_liberar(clave):
    """Libera el lock cuando el turno FALLÓ: un error no debe bloquear el retry
    legítimo del cliente durante todo el TTL."""
    try:
        _cache().delete(clave)
    except Exception:
        pass
