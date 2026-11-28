# -*- coding: utf-8 -*-
"""Indicadores de la cola persistente, sin inspeccionar secretos ni procesos."""
from datetime import timedelta
from django.db.models import Count, Q
from django.utils import timezone

VENTANA_LATIDO = 90


def registrar_latido(identificador, trabajo_id=None):
    """La fecha permite distinguir un worker vivo de una cola simplemente vacía."""
    if not identificador:
        return
    import os
    import time
    from django.core.cache import caches
    caches['general'].set('ia_worker_latido:%s' % identificador,
        {'fecha': time.time(), 'pid': os.getpid(), 'trabajo_id': trabajo_id}, 3600)


def estado_workers():
    import time
    from django.conf import settings
    from django.core.cache import caches
    ahora = time.time()
    resultado = []
    for identificador in getattr(settings, 'IA_WORKERS_ESPERADOS', ('1', '2')):
        dato = caches['general'].get('ia_worker_latido:%s' % identificador) or {}
        edad = max(0, int(ahora-dato['fecha'])) if dato.get('fecha') else None
        resultado.append({'id': str(identificador), 'activo': edad is not None and edad <= VENTANA_LATIDO,
                          'edad': edad, 'trabajo_id': dato.get('trabajo_id')})
    return resultado


def salud_cola():
    from ia.models import TrabajoIA
    ahora = timezone.now()
    trabajos = TrabajoIA.objects.filter(status=True)
    datos = trabajos.aggregate(
        pendientes=Count('pk', filter=Q(estado='pendiente')),
        demorados=Count('pk', filter=Q(estado='pendiente', disponible__lt=ahora-timedelta(minutes=5))),
        ejecutando=Count('pk', filter=Q(estado='ejecutando')),
        vencidos=Count('pk', filter=Q(estado='ejecutando') & (Q(arrendamiento__lt=ahora) | Q(arrendamiento__isnull=True))),
        fallidos=Count('pk', filter=Q(estado='fallido')),
        completados_24h=Count('pk', filter=Q(estado='completado', terminado__gte=ahora-timedelta(hours=24))))
    datos['alerta'] = bool(datos['demorados'] or datos['vencidos'] or datos['fallidos'])
    datos['workers'] = estado_workers()
    datos['workers_sin_latido'] = sum(not w['activo'] for w in datos['workers'])
    datos['alerta'] = datos['alerta'] or bool(datos['workers_sin_latido'])
    return datos
