"""Configuracion del proyecto, repartida por temas.

El orden de los imports NO es decorativo: `base` lee credenciales.json y define
DEBUG y WINDOWS, de los que dependen el resto. Cambiarlo rompe el arranque.

    base           rutas, credenciales.json, DEBUG, correo, endurecimiento
    aplicaciones   INSTALLED_APPS (ver core/apps_instaladas.py) y MIDDLEWARE
    plantillas     TEMPLATES y WSGI
    base_datos     DATABASES
    autenticacion  validadores de clave, sesion, idioma, AUTH_USER_MODEL
    estaticos      STATIC, MEDIA y varios de Django
    cors           CORS, CSRF y cabeceras
    cache          CACHES
    registro       LOGGING
"""
from .base import *          # noqa: F401,F403
from .aplicaciones import *  # noqa: F401,F403
from .plantillas import *    # noqa: F401,F403
from .base_datos import *    # noqa: F401,F403
from .autenticacion import * # noqa: F401,F403
from .estaticos import *     # noqa: F401,F403
from .cors import *          # noqa: F401,F403
from .cache import *         # noqa: F401,F403
from .registro import *      # noqa: F401,F403
