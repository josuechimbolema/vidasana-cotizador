"""Trazabilidad de las llamadas a la API de Vida Buena (emisión AM).

Espejo reducido de ``cotizador_api/trazabilidad.py`` pero para asistencia médica:
cada request/response se guarda en ``EmisionApiRequestAM`` ligado al empresa, a la
emisión y a la cotización AM en curso.

A diferencia de vehículos, aquí NO parcheamos ``requests`` globalmente: cada
cliente de ``api_requests`` llama a ``registrar_traza_emision_am`` de forma
explícita. El context manager ``TrazaEmisionAM`` solo fija (en un stack
thread-local) el empresa/emisión/cotización activos para no pasarlos a mano.
"""
import json
import threading
from contextlib import contextmanager

MAX_LEN = 30000

_local = threading.local()


def _stack():
    s = getattr(_local, 'stack', None)
    if s is None:
        s = _local.stack = []
    return s


def traza_actual():
    s = _stack()
    return s[-1] if s else None


def _tid(empresa):
    if empresa is None:
        return None
    if isinstance(empresa, int):
        return empresa
    return getattr(empresa, 'pk', None) or getattr(empresa, 'id', None)


def _to_text(value):
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        try:
            value = json.dumps(value, default=str, ensure_ascii=False)
        except Exception:
            value = str(value)
    elif not isinstance(value, str):
        value = str(value)
    return value[:MAX_LEN]


def registrar_traza_emision_am(*, url, accion=None, datos=None, respuesta=None,
                               con_error=False, empresa=None, emision_id=None,
                               cotizacion_am_id=None):
    """Crea un ``EmisionApiRequestAM``. Nunca lanza hacia el flujo de emisión.

    Para no llenar la traza con las búsquedas de catálogo del formulario
    (autocompletar CIE10/bancos disparan una llamada por tecla), solo se
    registra cuando hay un contexto de emisión activo (``TrazaEmisionAM``) o
    cuando la llamada falló. Así la trazabilidad queda por cotización/emisión.
    """
    from cotizador_am.models import EmisionApiRequestAM
    ctx = traza_actual()
    if ctx is None and not con_error:
        return
    ctx = ctx or {}
    try:
        EmisionApiRequestAM.objects.create(
            empresa_id=_tid(empresa) if empresa is not None else ctx.get('empresa_id'),
            emision_id=emision_id or ctx.get('emision_id'),
            cotizacion_am_id=cotizacion_am_id or ctx.get('cotizacion_am_id'),
            nombre_api='VIDA BUENA',
            accion=(accion or url or '')[:255],
            url=(url or '')[:MAX_LEN],
            datos=_to_text(datos),
            respuesta=_to_text(respuesta),
            con_error=bool(con_error),
        )
    except Exception:
        # La trazabilidad jamás debe romper la emisión.
        pass


@contextmanager
def TrazaEmisionAM(empresa=None, cotizacion_am_id=None, emision_id=None):
    """Fija empresa/cotización/emisión activos durante el bloque de llamadas."""
    ctx = {
        'empresa_id': _tid(empresa),
        'cotizacion_am_id': cotizacion_am_id,
        'emision_id': emision_id,
    }
    _stack().append(ctx)
    try:
        yield ctx
    finally:
        try:
            _stack().pop()
        except Exception:
            pass
