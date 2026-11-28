"""Cache.

Parte de `backcotizador/settings/`. El orden de importacion lo fija `__init__.py`.
"""

# Cache en memoria del proceso. El proyecto no usa Redis ni Celery: no hay tareas de fondo
# ni cache compartido entre workers. Si algún día hacen falta, se agregan acá.
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'backcotizador',
    },
    # Alias que usan las credenciales de API, la idempotencia del chat IA y el motor
    # de asistencia medica. Faltaba, y como `_lookup_bd` atrapa toda excepcion, el
    # resultado era silencioso: NINGUNA credencial de BD se resolvia nunca.
    # Compartido entre workers (tabla en Postgres, sin Redis): la cuarentena de
    # credenciales, los topes por minuto/hora y la idempotencia del chat tienen que
    # verse igual desde cualquier proceso de gunicorn. Con LocMem cada worker tenia
    # su propio contador. La tabla se crea con `manage.py createcachetable`.
    'general': {
        'BACKEND': 'django.core.cache.backends.db.DatabaseCache',
        'LOCATION': 'cache_compartido',
        'TIMEOUT': 600,
        'OPTIONS': {'MAX_ENTRIES': 20000, 'CULL_FREQUENCY': 4},
    },
    # Catalogos de la aseguradora (bancos, enfermedades CIE10, planes): cambian poco y
    # cada consulta es una llamada HTTP a Vida Buena. Sin este alias declarado,
    # `caches['catalogos']` tiraba InvalidCacheBackendError y el proxy Select2 de bancos
    # respondia 500: en el navegador se cortaba el JS de la pantalla de emision y los
    # demas combos (preexistencias CIE10) quedaban sin inicializar.
    'catalogos_10_min': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'backcotizador-catalogos-10',
        'TIMEOUT': 600,
    },
    # Muestras de voz de Gemini TTS: tope bajo de pedidos por minuto, se guardan un mes.
    'catalogos_mensual': {
        'BACKEND': 'django.core.cache.backends.db.DatabaseCache',
        'LOCATION': 'cache_compartido',
        'TIMEOUT': 60 * 60 * 24 * 30,
        'KEY_PREFIX': 'mensual',
    },
    'catalogos': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'backcotizador-catalogos',
        'TIMEOUT': 3600,
    },
}

# Workers de la cola IA (`vidasana-ia-worker@<id>`). Con ninguno vivo, la web corre
# cada trabajo en un hilo de respaldo; Salud IA marca los que no laten.
IA_WORKERS_ESPERADOS = ('1',)
