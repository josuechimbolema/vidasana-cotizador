# -*- coding: utf-8 -*-
"""Contexto de traza explícito para peticiones, SDKs y trabajos persistentes."""
import uuid
from contextvars import ContextVar
from contextlib import contextmanager

_contexto = ContextVar('ia_traza', default=None)


def datos_traza_actual():
    contexto = _contexto.get()
    if contexto is not None:
        return contexto
    from core.custom_middleware import get_current_request
    request = get_current_request()
    if request is None:
        return {'traza_id': str(uuid.uuid4())}
    if not getattr(request, '_ia_traza_id', None):
        request._ia_traza_id = str(uuid.uuid4())
    return {'traza_id': request._ia_traza_id,
            'empresa_id': getattr(getattr(request, 'empresa', None), 'pk', None)}


def id_traza_actual():
    return datos_traza_actual()['traza_id']


@contextmanager
def contexto_traza(traza_id=None, **datos):
    actual = dict(datos_traza_actual())
    actual.update(datos)
    if traza_id:
        actual['traza_id'] = traza_id
    token = _contexto.set(actual)
    try:
        yield actual
    finally:
        _contexto.reset(token)
