"""CORS, CSRF y cabeceras.

Parte de `backcotizador/settings/`. El orden de importacion lo fija `__init__.py`.
"""
import re

from .base import DOMINIO_GENERAL

# CORS acotado a `/api/`: el resto de la webapp es same-origin y no necesita cabeceras CORS.
#
# `CORS_ALLOW_ALL_ORIGINS` queda en False. Estaba en True "porque todavía no hay rutas /api/",
# que es una bomba de tiempo: el día que se publique el API, el `allow-all` ya está puesto y
# nadie se acuerda de sacarlo. Los orígenes válidos son los de abajo — el desarrollo local y,
# por regex, cualquier subdominio de DOMINIO_GENERAL, que es como entra cada bróker.
#
# Un bróker con dominio propio (`Empresa.dominio_propio`) NO entra por ese regex: cuando haya
# uno que consuma el API desde su web, hay que sumarlo a CORS_ALLOWED_ORIGINS.
CORS_ALLOW_ALL_ORIGINS = False
CORS_URLS_REGEX = r'^/api/.*$'

CORS_ALLOWED_ORIGINS = [
    # url produccion
    'http://127.0.0.1:8080',
    'http://127.0.0.1:8001',
    'http://127.0.0.1',
    'http://localhost:8000',
    'http://localhost:8001',
    'http://localhost:8080',
    'http://localhost:3000',
    'http://localhost',
]

# Cada broker entra por `<subdominio>.<DOMINIO_GENERAL>`, y esos origenes no se
# pueden enumerar: son tantos como brokers. La lista fija de arriba solo cubre el
# desarrollo local. Ojo: `*.dominio` NO es comodin de Django ni de django-cors —
# para hosts es `.dominio` y para origenes CORS hace falta este regex.
CORS_ALLOWED_ORIGIN_REGEXES = [
    r'^https?://([a-z0-9-]+\.)?' + re.escape(DOMINIO_GENERAL) + r'(:\d+)?$',
] if DOMINIO_GENERAL else []

CORS_ORIGIN_WHITELIST = [
    # url produccion
    'http://localhost:3000'
]

CORS_ALLOW_METHODS = [
    "DELETE",
    "GET",
    "OPTIONS",
    "PATCH",
    "POST",
    "PUT",
]

CSRF_TRUSTED_ORIGINS = [
    # url produccion
    'http://localhost:3000'
]

CORS_ALLOW_HEADERS = [
    "accept",
    "accept-encoding",
    "authorization",
    "content-type",
    "dnt",
    "origin",
    "user-agent",
    "x-csrftoken",
    "x-requested-with",
]

CORS_ALLOW_CREDENTIALS = False


X_FRAME_OPTIONS = 'SAMEORIGIN'
