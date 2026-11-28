"""Health check liviano para balanceadores / monitoreo.

GET /health/ → 200 si la BD responde; 503 si falla.
No requiere autenticación. No expone datos sensibles, solo flags de estado.

El proyecto no usa Redis (cache LocMem, sin Celery), así que el chequeo es solo Postgres.
"""
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt


@csrf_exempt
def health_view(request):
    estado = {'db': False}

    try:
        with connection.cursor() as cur:
            cur.execute('SELECT 1')
            cur.fetchone()
        estado['db'] = True
    except Exception as ex:
        estado['db_error'] = str(ex)[:200]

    ok = bool(estado['db'])
    return JsonResponse({'ok': ok, **estado}, status=200 if ok else 503)
