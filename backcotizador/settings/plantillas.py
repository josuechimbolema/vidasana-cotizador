"""Templates, WSGI y archivos estaticos.

Parte de `backcotizador/settings/`. El orden de importacion lo fija `__init__.py`.
"""
import os

from .base import BASE_DIR

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [os.path.join(BASE_DIR, 'templates')]
        ,
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'pwa.context_processors.pwa_settings',
            ],
        },
    },
]

WSGI_APPLICATION = 'backcotizador.wsgi.application'
