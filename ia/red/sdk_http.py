# -*- coding: utf-8 -*-
"""Transporte SDK con trazas sin cuerpos y presupuesto compartido del turno."""
import threading
import time
import httpx
from ia.red.http import url_publicable
from ia.operacion.trazabilidad import datos_traza_actual

PRESUPUESTO_TURNO = 90
# Llamadas de CHAT por turno (cada intento del modelo, cada vuelta de herramientas).
# Los embeddings (RAG, caché semántico) no cuentan: son baratos y rápidos, y antes
# se comían el cupo y dejaban al failover sin intentos ("fuera de servicio").
MAX_SOLICITUDES_TURNO = 6
_clientes = {}
_cerrojo = threading.Lock()


def iniciar_presupuesto(request):
    if not hasattr(request, '_ia_deadline'):
        request._ia_deadline = time.monotonic() + PRESUPUESTO_TURNO
        request._ia_solicitudes = 0


def reiniciar_intentos():
    """El failover arranca con el cupo de llamadas completo: es otro proveedor y su
    turno no debe heredar los intentos que gastó la credencial caída. El plazo total
    (PRESUPUESTO_TURNO) sí se mantiene."""
    from core.custom_middleware import get_current_request
    request = get_current_request()
    if request is not None and hasattr(request, '_ia_solicitudes'):
        request._ia_solicitudes = 0


def _es_embedding(request):
    try:
        return request.url.path.rstrip('/').endswith('/embeddings')
    except Exception:
        return False


def restante():
    from core.custom_middleware import get_current_request
    request = get_current_request()
    if request is None:
        return 60.0
    iniciar_presupuesto(request)
    segundos = request._ia_deadline - time.monotonic()
    if segundos <= 0:
        raise TimeoutError('Se agotó el plazo total del motor IA.')
    return segundos


class fuera_del_presupuesto(object):
    """Bloque que no consume el plazo del motor IA: una herramienta lenta (cotizar con
    varias aseguradoras) no le quita tiempo a la respuesta del modelo que viene después.
    Solo corre el reloj si el turno ya lo había iniciado."""

    def __enter__(self):
        self.inicio = time.monotonic()
        return self

    def __exit__(self, *exc):
        from core.custom_middleware import get_current_request
        request = get_current_request()
        if request is not None and hasattr(request, '_ia_deadline'):
            request._ia_deadline += time.monotonic() - self.inicio
        return False


class FlujoTrazado(httpx.SyncByteStream):
    def __init__(self, flujo, plazo, registrar):
        self.flujo, self.plazo, self.registrar = flujo, plazo, registrar
        self.cerrado = False
        self.temporizador = threading.Timer(max(0.001, plazo-time.monotonic()), self.close)
        self.temporizador.daemon = True
        self.temporizador.start()

    def __iter__(self):
        try:
            for dato in self.flujo:
                if time.monotonic() >= self.plazo:
                    raise TimeoutError('Se agotó el plazo de respuesta IA.')
                yield dato
            if time.monotonic() >= self.plazo:
                raise TimeoutError('Se agotó el plazo de respuesta IA.')
        except Exception as error:
            self.registrar(type(error).__name__)
            raise
        finally:
            self.close()

    def close(self):
        if self.cerrado:
            if threading.current_thread() is not self.temporizador:
                self.registrar('TimeoutError' if time.monotonic() >= self.plazo else None)
            return
        self.cerrado = True
        self.temporizador.cancel()
        try:
            self.flujo.close()
        finally:
            # El temporizador no escribe en BD: la traza se guarda al cerrar
            # el consumidor para no heredar conexiones entre hilos.
            if threading.current_thread() is not self.temporizador:
                self.registrar()


class TransporteIA(httpx.HTTPTransport):
    def __init__(self, proveedor='', **kwargs):
        self.proveedor = proveedor
        super().__init__(**kwargs)

    def handle_request(self, request):
        from ia.funciones.registros import registrar_log_ia
        from core.custom_middleware import get_current_request
        segundos = min(60.0, restante())
        actual = get_current_request()
        if actual is not None and not _es_embedding(request):
            actual._ia_solicitudes += 1
            if actual._ia_solicitudes > MAX_SOLICITUDES_TURNO:
                raise TimeoutError('Se agotaron los intentos totales del motor IA.')
        request.extensions['timeout'] = {k: min(segundos, 5.0) if k in ('connect', 'pool') else segundos
                                         for k in ('connect', 'read', 'write', 'pool')}
        inicio = time.monotonic()
        contexto = dict(datos_traza_actual())
        contexto['proveedor'] = self.proveedor
        try:
            import json
            contexto['modelo'] = str(json.loads(request.content).get('model') or '')[:100]
        except (ValueError, TypeError, AttributeError, httpx.RequestNotRead):
            pass
        respuesta = None
        registrado = [False]
        def registrar(error=None):
            if registrado[0]:
                return
            registrado[0] = True
            estado = respuesta.status_code if respuesta is not None else None
            meta = dict(contexto, url=url_publicable(request.url), metodo=request.method,
                http_status=estado, latencia_ms=round((time.monotonic()-inicio)*1000),
                error_tipo=error, sdk=True)
            registrar_log_ia('sdk_http', '%s %s — %s' % (request.method, meta['url'], error or estado),
                nivel='warning' if error or (estado and estado >= 400) else 'info', metadatos=meta)
        try:
            respuesta = super().handle_request(request)
            respuesta.stream = FlujoTrazado(respuesta.stream, inicio+segundos, registrar)
            return respuesta
        except Exception as error:
            registrar(type(error).__name__)
            raise


def cliente_sdk(proveedor=''):
    """Cliente reutilizable por proceso; ninguna API key se guarda en el cliente."""
    import os
    pid = (os.getpid(), proveedor)
    with _cerrojo:
        if pid not in _clientes:
            _clientes[pid] = httpx.Client(transport=TransporteIA(proveedor=proveedor, retries=0), timeout=60,
                limits=httpx.Limits(max_connections=32, max_keepalive_connections=16))
        return _clientes[pid]
