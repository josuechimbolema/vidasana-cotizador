"""Helpers compartidos por las vistas admin del cotizador AM."""
import logging
import sys
import traceback
from functools import wraps

from django.http import JsonResponse


logger = logging.getLogger('django.request')


def ok(mensaje='', **extra):
    return JsonResponse({'result': True, 'mensaje': mensaje, **extra})


def err(mensaje, linea=None, status=200, **extra):
    """Siempre 200 para que el cliente reciba el JSON; el flag `result=False` indica fallo."""
    payload = {'result': False, 'mensaje': mensaje, **extra}
    if linea is not None:
        payload['linea'] = linea
    return JsonResponse(payload, status=status)


def safe_post(handler):
    """Envuelve un handler POST. Si falla, devuelve JsonResponse con error+línea+traceback corto."""
    @wraps(handler)
    def _wrapped(*args, **kwargs):
        try:
            return handler(*args, **kwargs)
        except Exception as ex:
            tb = sys.exc_info()[2]
            linea = tb.tb_lineno if tb else None
            logger.exception('cotimedica admin %s', handler.__name__)
            return err(
                f'{type(ex).__name__}: {ex}',
                linea=linea,
                traceback=traceback.format_exc(limit=3),
                handler=handler.__name__,
            )
    return _wrapped


def safe_view_json(view):
    """Envuelve una vista (GET o POST). Si revienta — incluso al renderizar HTML —
    devuelve JsonResponse con `result, mensaje, linea, view, traceback` y status 500.
    Útil para diagnosticar a través del HTTP en lugar de la pantalla amarilla de Django.
    """
    @wraps(view)
    def _wrapped(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except Exception as ex:
            tb = sys.exc_info()[2]
            linea = tb.tb_lineno if tb else None
            logger.exception('cotimedica admin %s', view.__name__)
            from django.http import JsonResponse
            return JsonResponse({
                'result':    False,
                'mensaje':   f'{type(ex).__name__}: {ex}',
                'linea':     linea,
                'view':      view.__name__,
                'traceback': traceback.format_exc(limit=8),
            }, status=500)
    return _wrapped
