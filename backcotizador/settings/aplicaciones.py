"""Apps instaladas y middlewares.

Parte de `backcotizador/settings/`. El orden de importacion lo fija `__init__.py`.
"""

# Las listas viven en core/apps_instaladas.py: ahi se ve de un vistazo que es de
# Django, que es de terceros y que es del producto.
from core.apps_instaladas import instaladas as _apps_instaladas

INSTALLED_APPS = _apps_instaladas()

# El orden IMPORTA y no es alfabetico: cada request entra de arriba hacia abajo y sale al
# reves. Los tres propios van al final a proposito, y en ESTE orden:
#
#   RequestMiddleware   deja el request en el thread-local y lo LIMPIA al salir. Va antes
#                       que los que resuelven empresa, porque el codigo sin acceso al
#                       request lo busca ahi.
#   EmpresaMiddleware   resuelve `request.empresa` por host. Tiene que correr antes que
#                       cualquiera que lea la empresa; `InitialDataApp` puede ir antes
#                       porque su `request.config` es perezoso y se evalua despues.
#   VisitaEmpresaMiddleware  cuenta la visita, ya con la empresa resuelta.
#
# ApiMonitorMiddleware sube al SEGUNDO puesto: medir la latencia del ultimo eslabon no
# sirve de nada — desde arriba mide el request completo, incluida la sesion, el CSRF y la
# resolucion de empresa, que es donde de verdad se pierde el tiempo.
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'core.custom_middleware.ApiMonitorMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    # custom middlewares
    'core.custom_middleware.InitialDataApp',
    'core.custom_middleware.RequestMiddleware',
    'core.custom_middleware.EmpresaMiddleware',
    'core.custom_middleware.VisitaEmpresaMiddleware',
]

DATA_UPLOAD_MAX_MEMORY_SIZE = 2621440 * 10

ROOT_URLCONF = 'backcotizador.urls'
