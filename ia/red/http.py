# -*- coding: utf-8 -*-
"""Cliente HTTP trazable para integraciones IA; nunca almacena cuerpos ni claves."""
import time
from urllib.parse import urlsplit, urlunsplit

import requests


def url_publicable(url):
    """Quita usuario, contraseña, query y fragmento de la URL de diagnóstico."""
    partes = urlsplit(str(url))
    return urlunsplit((partes.scheme, partes.netloc.rsplit('@', 1)[-1], partes.path, '', ''))


def solicitar_http(metodo, url, **kwargs):
    """Mismo contrato que requests.request; agrega resultado y duración a Logs IA.

    El costo se registra exclusivamente en Consumo IA cuando hay tokens.
    Un HTTP exitoso no significa costo cero: la factura externa se concilia aparte.
    """
    from ia.funciones.registros import registrar_log_ia
    from ia.operacion.trazabilidad import id_traza_actual
    inicio = time.monotonic()
    respuesta = None
    error = None
    kwargs.setdefault('timeout', (5, 30))
    from ia.red.sdk_http import restante
    plazo = restante()
    limite = kwargs['timeout']
    kwargs['timeout'] = tuple(min(float(v or plazo), plazo) for v in limite) if isinstance(limite, tuple) else min(float(limite or plazo), plazo)
    try:
        respuesta = requests.request(metodo, url, **kwargs)
        return respuesta
    except requests.RequestException as ex:
        error = type(ex).__name__
        raise
    finally:
        estado = respuesta.status_code if respuesta is not None else None
        empresa = None
        try:
            from core.custom_middleware import get_current_request
            request = get_current_request()
            empresa = getattr(request, 'empresa', None)
        except Exception:
            pass
        registrar_log_ia('http_externo', '%s %s — %s' % (
            metodo.upper(), url_publicable(url), error or estado), empresa=empresa,
            nivel='warning' if error or (estado and estado >= 400) else 'info',
            metadatos={'traza_id': id_traza_actual(), 'metodo': metodo.upper(),
                       'url': url_publicable(url), 'http_status': estado,
                       'latencia_ms': round((time.monotonic() - inicio) * 1000),
                       'error_tipo': error, 'costo_estado': 'Ver consumo asociado o factura externa'})
