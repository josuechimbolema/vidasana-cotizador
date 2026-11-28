"""
WSGI config for backcotizador project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/4.1/howto/deployment/wsgi/
"""

import os
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"
from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')

application = get_wsgi_application()
