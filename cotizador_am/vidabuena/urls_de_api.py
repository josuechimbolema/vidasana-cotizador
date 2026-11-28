"""Endpoints de la API de Vida Buena y resolucion de credenciales por empresa."""
from core.custom_middleware import get_empresa_actual

from seguridad.funciones_credenciales_api import get_credencial

# NOTA (ambigüedad DEV): la doc que envió Vida Buena apunta el POST de creación a
# ``/api/v1/online-issuance`` (misma familia que plans/disease/banks). La colección
# Postman en cambio usó ``/api/v1/issuances`` (ese fue el que devolvió 201). Dejamos
# el de la doc como default y el otro documentado para conmutar si hiciera falta.
RUTA_EMISION_DOC = 'online-issuance'      # doc oficial del correo
RUTA_EMISION_POSTMAN = 'issuances'        # visto en la colección Postman (201)


def empresa_actual():
    """Empresa del request en curso, o None fuera de un request."""
    return get_empresa_actual()


def host_vidabuena(empresa=None):
    """URL base sin barra final, ej. ``https://portaltest.vidasana.ec``."""
    t = empresa if empresa is not None else empresa_actual()
    return (get_credencial('VIDA_BUENA_AM.Host', None, empresa=t) or '').rstrip('/')


def token_vidabuena(empresa=None):
    t = empresa if empresa is not None else empresa_actual()
    return get_credencial('VIDA_BUENA_AM.Token', None, empresa=t)


def _base(empresa=None):
    return '{}/api/v1'.format(host_vidabuena(empresa))


def url_planes(empresa=None):
    return '{}/online-issuance/plans'.format(_base(empresa))


def url_enfermedades(empresa=None):
    return '{}/online-issuance/disease'.format(_base(empresa))


def url_bancos(empresa=None):
    return '{}/online-issuance/banks'.format(_base(empresa))


def url_emision(empresa=None, ruta=RUTA_EMISION_DOC):
    return '{}/{}'.format(_base(empresa), ruta)


def credenciales_listas(empresa=None):
    """True si el empresa tiene host y token configurados (para gatear el flujo)."""
    return bool(host_vidabuena(empresa) and token_vidabuena(empresa))
