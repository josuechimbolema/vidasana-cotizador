"""Base de datos.

Parte de `backcotizador/settings/`. El orden de importacion lo fija `__init__.py`.
"""
from .base import (POSTGRES_DBNAME, POSTGRES_HOST, POSTGRES_PASSWORD,
                   POSTGRES_PORT, POSTGRES_USER)

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql_psycopg2',
        'NAME': POSTGRES_DBNAME,
        'USER': POSTGRES_USER,
        'PASSWORD': POSTGRES_PASSWORD,
        'HOST': POSTGRES_HOST,
        'PORT': POSTGRES_PORT,
        # ATOMIC_REQUESTS desactivado a propósito: una request lenta (consumo de una API
        # de aseguradora, generación de PDF) mantendría UNA transacción Postgres abierta
        # todo ese tiempo reteniendo locks. Lo crítico se envuelve en @transaction.atomic
        # donde corresponde, no a nivel de request.
        'ATOMIC_REQUESTS': False,
        'CONN_MAX_AGE': 60,
    },

}
