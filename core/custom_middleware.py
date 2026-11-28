import logging
import threading
import time

from django.utils.functional import SimpleLazyObject
from core.funciones import get_client_ip

_local = threading.local()
_logger_api = logging.getLogger('api_monitor')


class InitialDataApp:
    """Deja `request.config`, `request.is_ajax` y `request.ipAdd` en cada request.

    `config` es perezoso: antes se consultaba la fila de Configuración en TODAS las
    requests —estáticos, health checks, webhooks— aunque la vista nunca la mirara.
    Ahora la consulta se paga sólo cuando la plantilla o la vista la lee.
    """

    def __init__(self, get_response=None):
        self.get_response = get_response

    def __call__(self, request):
        self.process_request(request)
        return self.get_response(request)

    def process_request(self, request):
        from seguridad.models import Configuracion
        cabecera = (request.headers.get('X-Requested-With') or '').lower().replace(' ', '')
        request.is_ajax = cabecera == 'xmlhttprequest'
        # Se cuelga del PROPIO request, no del thread-local: `InitialDataApp` corre antes
        # que `EmpresaMiddleware`, pero al ser perezoso el valor se resuelve mas tarde, ya
        # con `request.empresa` puesto. Atarlo al thread-local fallaba en cuanto alguien
        # leia `request.config` despues de terminado el request.
        request.config = SimpleLazyObject(
            lambda: Configuracion.get_instancia(getattr(request, 'empresa', None)))
        request.ipAdd = get_client_ip(request)


class RequestMiddleware:
    """Deja el request en un thread-local para que el código sin acceso a él lo consulte.

    Lo LIMPIA al terminar, en `finally`. Antes no lo hacía, y el hilo quedaba apuntando al
    último request atendido: cualquier trabajo posterior en ese mismo hilo —un cron, una
    tarea de fondo, el siguiente test— veía una petición vieja y, con el alcance por
    empresa, terminaba filtrando por la empresa equivocada.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        _local.request = request
        try:
            return self.get_response(request)
        finally:
            _local.request = None


def get_current_request():
    return getattr(_local, 'request', None)


class ApiMonitorMiddleware:
    """Auditoría persistente de los endpoints /api/: cada request queda en logs/api.log
    (logger 'api_monitor') con método, ruta, status, latencia e IP — la fuente para saber
    si el API se cayó, cuándo y con qué error, sin depender de la consola del IDE.
    Los 5xx y las excepciones no manejadas se loguean como ERROR (grep ERROR logs/api.log).
    Uptime externo: apuntar el monitor (UptimeRobot o similar) a GET /health/.

    Hoy el proyecto no publica ninguna ruta `/api/`, así que el middleware pasa de largo en
    toda request. Queda puesto para el API de cotización, que es donde va a hacer falta."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith('/api/'):
            return self.get_response(request)

        inicio = time.time()
        try:
            response = self.get_response(request)
        except Exception:
            _logger_api.exception(
                '%s %s EXCEPCION %dms ip=%s',
                request.method, request.path, int((time.time() - inicio) * 1000),
                get_client_ip(request) or '-',
            )
            raise

        ms = int((time.time() - inicio) * 1000)
        nivel = _logger_api.error if response.status_code >= 500 else (
            _logger_api.warning if response.status_code >= 400 else _logger_api.info
        )
        nivel(
            '%s %s %s %dms ip=%s',
            request.method, request.path, response.status_code, ms,
            get_client_ip(request) or '-',
        )
        return response


class EmpresaMiddleware:
    """Resuelve la empresa (tenant) de cada request a partir del host.

    Regla de resolución, en orden:

    1. Host completo contra `Empresa.dominio_propio` — el bróker que trae su dominio.
    2. Etiqueta izquierda contra `Empresa.subdominio`, cuando el host cuelga de
       `DOMINIO_GENERAL` (credenciales.json). Cambiar el dominio del sistema no obliga
       a tocar ninguna fila: el host de cada empresa se arma en `Empresa.host`.
    3. En desarrollo (`localhost`, `127.0.0.1`) y ante cualquier host desconocido,
       la empresa marcada `es_principal`.

    Deja `request.empresa` (o `None`) y `request.empresa_id`. Es perezoso: una request de
    estáticos que nunca lee la empresa no paga la consulta.
    """

    def __init__(self, get_response=None):
        self.get_response = get_response

    def __call__(self, request):
        from django.utils.functional import SimpleLazyObject
        request.empresa = SimpleLazyObject(lambda: self._resolver(request))
        return self.get_response(request)

    @staticmethod
    def _resolver(request):
        from django.conf import settings
        from seguridad.models import Empresa

        host = (request.get_host() or '').split(':')[0].strip().lower()
        base = (getattr(settings, 'DOMINIO_GENERAL', '') or '').strip().lower()

        if host and host not in ('localhost', '127.0.0.1'):
            empresa = Empresa.objects.filter(
                modo_resolucion='dominio', dominio_propio__iexact=host,
                activa=True, status=True,
            ).first()
            if empresa:
                return empresa

            if base and host.endswith('.' + base):
                etiqueta = host[: -(len(base) + 1)]
                empresa = Empresa.objects.filter(
                    modo_resolucion='subdominio', subdominio__iexact=etiqueta,
                    activa=True, status=True,
                ).first()
                if empresa:
                    return empresa

        return Empresa.objects.filter(es_principal=True, activa=True, status=True).first()


def get_empresa_actual():
    """Empresa del request en curso, o `None` fuera de un request.

    Fuera de un ciclo request/response —comandos, crons, hilos de fondo— devuelve `None`
    a propósito: esos caminos reciben `empresa_id` explícito. Nunca se adivina la empresa.
    """
    request = get_current_request()
    if request is None:
        return None
    # `request.empresa` es un SimpleLazyObject: NUNCA es None aunque adentro no haya nada.
    # Se comprueba la pk, que además fuerza la evaluación.
    empresa = getattr(request, 'empresa', None)
    return empresa if getattr(empresa, 'pk', None) else None


class VisitaEmpresaMiddleware:
    """Cuenta una visita al portal público de cada bróker.

    Va después de `EmpresaMiddleware` porque necesita `request.empresa` resuelta.
    Solo cuenta GET de páginas: ni estáticos, ni AJAX, ni el panel administrativo,
    ni la sesión de un usuario con sesión iniciada —esos son el bróker mirando su
    propio sitio, no un cliente—. Una fila por sesión, empresa y día.

    Si algo falla, la visita se pierde en silencio: contar visitas nunca puede
    tumbar el cotizador.
    """

    PREFIJOS_IGNORADOS = (
        '/static/', '/media/', '/admin/', '/panel/', '/seguridad/', '/autenticacion/',
        '/area-geografica/', '/cotimedica/admin/', '/ia/admin/', '/ajaxrequest',
        '/consultas/', '/select2/', '/health/', '/webpush/', '/favicon',
        '/serviceworker.js', '/clear-site-data/', '/notificaciones/', '/perfilpanel/',
    )

    def __init__(self, get_response=None):
        self.get_response = get_response

    def __call__(self, request):
        try:
            self._registrar(request)
        except Exception:
            pass
        return self.get_response(request)

    def _registrar(self, request):
        from datetime import date

        if request.method != 'GET' or getattr(request, 'is_ajax', False):
            return
        ruta = request.path or '/'
        if ruta.startswith(self.PREFIJOS_IGNORADOS):
            return
        if getattr(request, 'user', None) is not None and request.user.is_authenticated:
            return
        empresa = getattr(request, 'empresa', None)
        if empresa is None or not getattr(empresa, 'pk', None):
            return

        sesion = getattr(request, 'session', None)
        if sesion is None:
            return
        marca = '{}:{}'.format(empresa.pk, date.today().isoformat())
        if sesion.get('visita_portal') == marca:
            return
        sesion['visita_portal'] = marca

        from seguridad.models import VisitaEmpresa
        VisitaEmpresa.objects.create(
            empresa_id=empresa.pk,
            sesion=(sesion.session_key or '')[:64],
            ip=(getattr(request, 'ipAdd', '') or '')[:60],
            dispositivo=(request.META.get('HTTP_USER_AGENT') or '')[:300],
        )
