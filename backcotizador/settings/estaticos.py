"""Estaticos, media y varios de Django.

Parte de `backcotizador/settings/`. El orden de importacion lo fija `__init__.py`.
"""
import os
from pathlib import Path

from .base import BASE_DIR, DEBUG

STATIC_URL = '/static/'

if DEBUG:
    STATICFILES_DIRS = [
        os.path.join(BASE_DIR, 'static'),
    ]
    # Con DEBUG el estático se sirve desde static/ directo; STATIC_ROOT apunta a otra
    # carpeta solo para que collectstatic no reviente si un deploy lo corre igual
    # (no puede ser la misma carpeta que STATICFILES_DIRS — Django lo rechaza).
    STATIC_ROOT = os.path.join(BASE_DIR, 'staticfiles')
else:
    STATIC_ROOT = os.path.join(BASE_DIR, 'static')

MEDIA_ROOT = os.path.join(BASE_DIR, 'media')
MEDIA_URL = '/media/'

# Default primary key field type
# https://docs.djangoproject.com/en/4.1/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

TEST_RUNNER = 'django.test.runner.DiscoverRunner'  # If you wish to delay updates to your test suite
# JSON en vez de Pickle (2026-07-10): Pickle en sesiones habilita RCE si el backend de
# sesión o el SECRET_KEY se comprometen. La sesión ya solo guarda tipos JSON (ids, strings,
# listas — 'perfilprincipal' pasó a 'perfilprincipal_id'). Las sesiones Pickle previas se
# invalidan solas (Django las decodifica a vacío → re-login una única vez).
SESSION_SERIALIZER = 'django.contrib.sessions.serializers.JSONSerializer'

SITE_STORAGE = Path(BASE_DIR) / 'media'

# SITE_STORAGE = os.path.dirname(os.path.realpath("manage.py"))

FILE_CHARSET = 'utf-8'
DEFAULT_CHARSET = 'utf-8'
