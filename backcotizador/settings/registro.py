"""Logging.

Parte de `backcotizador/settings/`. El orden de importacion lo fija `__init__.py`.
"""
import os

from .base import BASE_DIR

# Logs persistentes en archivo (logs/) además de la consola: sin esto, al cerrar PyCharm
# o reiniciar el server se perdía toda la evidencia de si el API se cayó y por qué.
#   logs/api.log           — un renglón por request a /api/ (ApiMonitorMiddleware):
#                            método, ruta, status, latencia ms, IP. 5xx/excepciones = ERROR.
#   logs/backcotizador.log — logs de aplicación (django y apps del proyecto).
# Rotación 5 MB × 5 archivos. Uptime externo: monitorear GET /health/.
LOGS_DIR = os.path.join(BASE_DIR, 'logs')
os.makedirs(LOGS_DIR, exist_ok=True)


def _archivo_log_escribible(ruta):
    """True si el proceso puede escribir en ese .log. En producción el uWSGI corre como 'nginx'
    y los .log pueden haber quedado de root (un `manage.py` corrido con sudo) → el
    RotatingFileHandler reventaba en CADA emit con PermissionError: ruido infinito en el log del
    servicio Y logs de app perdidos (por eso no se veían los traceback). Si no es escribible, el
    logger cae a SOLO consola —que uWSGI captura en moai_service_uwsgi.log— en vez de spamear.
    Fix de permisos real: `chown nginx:nginx logs/*.log`."""
    try:
        with open(ruta, 'a'):
            pass
        return True
    except OSError:
        return False


_LOG_APP_OK = _archivo_log_escribible(os.path.join(LOGS_DIR, 'backcotizador.log'))
_LOG_API_OK = _archivo_log_escribible(os.path.join(LOGS_DIR, 'api.log'))
_H_APP = ['console'] + (['archivo'] if _LOG_APP_OK else [])
_H_API = ['console'] + (['archivo_api'] if _LOG_API_OK else [])

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'filters': {
        'scrub_credentials': {'()': 'core.log_filters.ScrubCredentialsFilter'},
    },
    'formatters': {
        'verbose': {
            'format': '[{asctime}] {levelname} {name} {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'verbose',
            'filters': ['scrub_credentials'],
        },
        'archivo': {
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': os.path.join(LOGS_DIR, 'backcotizador.log'),
            'maxBytes': 5 * 1024 * 1024,
            'backupCount': 5,
            'encoding': 'utf-8',
            'delay': True,
            'formatter': 'verbose',
            'filters': ['scrub_credentials'],
        },
        'archivo_api': {
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': os.path.join(LOGS_DIR, 'api.log'),
            'maxBytes': 5 * 1024 * 1024,
            'backupCount': 5,
            'encoding': 'utf-8',
            'delay': True,
            'formatter': 'verbose',
            'filters': ['scrub_credentials'],
        },
    },
    'loggers': {
        'api_monitor': {
            'handlers': _H_API,
            'level': 'INFO',
            'propagate': False,
        },
        'core': {
            'handlers': _H_APP,
            'level': 'INFO',
            'propagate': False,
        },
        'django': {
            'handlers': _H_APP,
            'level': 'WARNING',
            'propagate': False,
        },
    },
}
