"""Rutas, credenciales.json y banderas del entorno.

Parte de `backcotizador/settings/`. El orden de importacion lo fija `__init__.py`.
"""

import os
import sys
from pathlib import Path

# Tres niveles: este archivo vive en backcotizador/settings/base.py, asi que hay que
# subir settings/ y backcotizador/ para llegar a la raiz del proyecto.
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ALLOWED_HOSTS = ["*"]

VERSION_CSS = '3.0'

# SESSION CONFIGURATION
SESSION_EXPIRE_AT_BROWSER_CLOSE = False
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_AGE = 60 * 60 * 24 * 365 * 5
SESSION_SAVE_EVERY_REQUEST = True


EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
# EMAIL_USE_TLS = True
# EMAIL_HOST = 'smtp.gmail.com'

# EMAIL_PORT = 587
EMAIL_USE_SSL = True

EMAIL_USE_TLS = False
EMAIL_HOST = 'smtp.sendgrid.net'
EMAIL_PORT = 465
DEFAULT_FROM_EMAIL = 'notisimweb@gmail.com'

# CREDENCIALES
import json

with open(os.path.join(BASE_DIR, 'credenciales.json'), encoding='utf-8', errors='ignore') as json_file:
    data = json.load(json_file)
    
    
    # POSTGRES
    POSTGRES_USER = data.get('POSTGRES_USER', 'postgres')
    POSTGRES_PASSWORD = data['POSTGRES_PASSWORD']
    POSTGRES_HOST = data['POSTGRES_HOST']
    POSTGRES_PORT = data['POSTGRES_PORT']
    POSTGRES_DBNAME = data['POSTGRES_DBNAME']

    BASE_URL_PRODUCCION = data['BASE_URL_PRODUCCION']
    # SECURITY WARNING: keep the secret key used in production secret!
    SECRET_KEY = data['SECRET_KEY']
    EMAIL_HOST_USER = data['EMAIL_HOST_USER']
    # DEFAULT_FROM_EMAIL = data['DEFAULT_FROM_EMAIL']
    EMAIL_HOST_PASSWORD = data.get('EMAIL_HOST_PASSWORD') or ''
        # Host/puerto/SSL/TLS tambien desde credenciales.json; sin la clave, quedan los de arriba.
    def _bool_json(valor, defecto):
        if valor is None or valor == '':
            return defecto
        return str(valor).strip().lower() in ('1', 'true', 'si', 'yes')

    EMAIL_HOST = data.get('EMAIL_HOST') or EMAIL_HOST
    EMAIL_PORT = int(data.get('EMAIL_PORT') or EMAIL_PORT)
    EMAIL_USE_SSL = _bool_json(data.get('EMAIL_USE_SSL'), EMAIL_USE_SSL)
    EMAIL_USE_TLS = _bool_json(data.get('EMAIL_USE_TLS'), EMAIL_USE_TLS)
    DEFAULT_FROM_EMAIL = data.get('DEFAULT_FROM_EMAIL') or DEFAULT_FROM_EMAIL
    # Destinatarios de las alertas automáticas cuando falla un proceso o un cron.
    ALERTAS_NOTIFY_EMAILS = data.get('ALERTAS_NOTIFY_EMAILS', data.get('CHATBOT_ERROR_NOTIFY_EMAILS', [])) or []
    SENDGRID_API_KEY = data['SENDGRID_API_KEY']
    # Consulta por cedula del cotizador publico. Se puede sobreescribir desde
    # Configuracion -> Credenciales de APIs (CONSULTA_CEDULA.*).
    CONSULTA_CEDULA_URL = data.get('CONSULTA_CEDULA_URL', '')
    CONSULTA_CEDULA_USUARIO = data.get('CONSULTA_CEDULA_USUARIO', '')
    CONSULTA_CEDULA_PASSWORD = data.get('CONSULTA_CEDULA_PASSWORD', '')
    # SSL
    USE_SSL = data['USE_SSL']
    SECURE_SSL_REDIRECT = USE_SSL
    DEBUG = data["DEBUG"]
    # Dominio base del sistema. Sobre él se arma el host de cada empresa
    # (`<subdominio>.<DOMINIO_GENERAL>`), así que se guarda SIEMPRE como host pelado:
    # se le quita el esquema y la barra final aunque en credenciales.json venga con
    # "https://" adelante, porque concatenarlo produciría hosts inválidos.
    DOMINIO_GENERAL = (data["DOMINIO_GENERAL"] or '').strip()
    for _prefijo in ('https://', 'http://'):
        if DOMINIO_GENERAL.startswith(_prefijo):
            DOMINIO_GENERAL = DOMINIO_GENERAL[len(_prefijo):]
    DOMINIO_GENERAL = DOMINIO_GENERAL.rstrip('/').lower()
    WINDOWS = data["WINDOWS"]
    URL_GENERAL = ("https://" if USE_SSL else "http://") + DOMINIO_GENERAL
    # Endurecimiento de despliegue (2026-07-10). Con DEBUG=False el Host header deja de
    # aceptar cualquier valor; con USE_SSL las cookies solo viajan por HTTPS y se activa
    # HSTS. SECURE_PROXY_SSL_HEADER: detrás de nginx, Django detecta el HTTPS original.
    if not DEBUG:
        from urllib.parse import urlparse as _urlparse
        _host_prod = _urlparse(BASE_URL_PRODUCCION).hostname or _urlparse('//' + (DOMINIO_GENERAL or '')).hostname or ''
        # Cada bróker entra por `<subdominio>.<DOMINIO_GENERAL>`, asi que el comodin
        # `.dominio` (que Django lee como "cualquier subdominio") es imprescindible:
        # con la lista de hosts exactos, NINGUN broker podia entrar a su portal.
        ALLOWED_HOSTS = [h for h in [
            _host_prod,
            f'www.{_host_prod}' if _host_prod else '',
            f'.{DOMINIO_GENERAL}' if DOMINIO_GENERAL else '',
            DOMINIO_GENERAL,
            'localhost', '.localhost', '127.0.0.1',
        ] if h]
        # OJO con los brokers de DOMINIO PROPIO: no cuelgan de DOMINIO_GENERAL, asi
        # que el comodin no los cubre y Django rechaza su Host antes de que corra
        # ningun middleware (no se puede resolver desde la BD). Cada dominio propio
        # hay que agregarlo aca o en HOSTS_EXTRA de credenciales.json.
        ALLOWED_HOSTS += [h.strip().lower() for h in (data.get('HOSTS_EXTRA') or []) if h.strip()]
    SESSION_COOKIE_SECURE = USE_SSL
    CSRF_COOKIE_SECURE = USE_SSL
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = 'same-origin'
    if USE_SSL:
        SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
        SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30
        SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    ADMINS = data["ADMINS"]
    ID_GRUPO_ADMINISTRADOR = data['ID_GRUPO_ADMINISTRADOR']
    ID_GRUPO_CLIENTE = data['ID_GRUPO_CLIENTE']
    # Ruta al ejecutable pg_dump para `manage.py backup_bd` cuando no está en el PATH
    # (típico en Windows). Vacío = busca en el PATH y si no hay, cae a dumpdata.
    PG_DUMP_CMD = (data.get('PG_DUMP_CMD') or '').strip()

# Fontconfig para WeasyPrint en Windows: sin esto no encuentra su configuracion.
# OJO: la ruta se arma con os.path.join a proposito. Escrita a mano, el `` de
# `onts` se convertia en un form feed y el path quedaba en 'etconts', asi
# que el `isdir` nunca daba verdadero y esto no hacia nada.
# Se decide por el SISTEMA OPERATIVO REAL, no por la bandera WINDOWS de
# credenciales.json: esa es una preferencia de configuracion y estaba en false en
# maquinas Windows, asi que el bloque no corria, fontconfig no encontraba su config
# ('Fontconfig error: Cannot load default config file') y generar un PDF podia tumbar
# el proceso entero, no solo fallar la respuesta.
GTK_FONTS = os.path.join('C:', os.sep, 'Program Files', 'GTK3-Runtime Win64',
                         'etc', 'fonts')
if sys.platform == 'win32' and os.path.isdir(GTK_FONTS):
    os.environ.setdefault('FONTCONFIG_PATH', GTK_FONTS)
    os.environ.setdefault('FONTCONFIG_FILE', os.path.join(GTK_FONTS, 'fonts.conf'))

WEBPUSH_SETTINGS = {'VAPID_PUBLIC_KEY': '', 'VAPID_PRIVATE_KEY': '', 'VAPID_ADMIN_EMAIL': ''}
try:
    with open(os.path.join(BASE_DIR, 'constantes_vapid.json')) as _vapid_file:
        _vapid_data = json.load(_vapid_file)
        WEBPUSH_SETTINGS = {
            'VAPID_PUBLIC_KEY': _vapid_data.get('VAPID_PUBLIC_KEY', ''),
            'VAPID_PRIVATE_KEY': _vapid_data.get('VAPID_PRIVATE_KEY', ''),
            'VAPID_ADMIN_EMAIL': _vapid_data.get('VAPID_ADMIN_EMAIL', ''),
        }
except (FileNotFoundError, ValueError):
    pass


from pwa.app_settings import *  # noqa: F401,F403


# Application definition
