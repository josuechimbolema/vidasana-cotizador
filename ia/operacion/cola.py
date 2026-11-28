# -*- coding: utf-8 -*-
"""Cola PostgreSQL: reclamación breve con SKIP LOCKED y recuperación por lease."""
import uuid
from datetime import timedelta
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from ia.motor.sanitizar import sin_secretos
from ia.operacion.trazabilidad import id_traza_actual

MAX_INTENTOS = 3
LEASE_SEGUNDOS = 45


def encolar(tipo, clave, datos, empresa_id=None):
    from ia.models import TrabajoIA
    # No se difiere el INSERT: participa en la transacción del solicitante;
    # otro worker solo lo ve después del commit.
    with transaction.atomic():
        trabajo, nuevo = TrabajoIA.objects.get_or_create(
            clave='%s:%s' % (tipo, clave), defaults={'tipo': tipo, 'datos': datos,
                'empresa_id': empresa_id, 'traza_id': id_traza_actual()})
        trabajo = TrabajoIA.objects.select_for_update().get(pk=trabajo.pk)
        if (not nuevo and trabajo.estado in ('completado', 'fallido') and
                not (tipo.startswith('preparar_') and trabajo.terminado and
                     trabajo.terminado > timezone.now() - timedelta(minutes=5))):
            TrabajoIA.objects.filter(pk=trabajo.pk).update(
                estado='pendiente', intentos=0, datos=datos, error='', resultado={},
                disponible=timezone.now(), terminado=None, propietario=None,
                traza_id=id_traza_actual(), status=True)
        if not nuevo and trabajo.estado in ('pendiente', 'ejecutando'):
            TrabajoIA.objects.filter(pk=trabajo.pk).update(solicitudes=F('solicitudes')+1, datos=datos)
    return trabajo.pk


def reclamar(pk=None):
    from ia.models import TrabajoIA
    ahora = timezone.now()
    with transaction.atomic():
        vencidos = TrabajoIA.objects.filter(Q(arrendamiento__lt=ahora) | Q(arrendamiento__isnull=True),
                                           status=True, estado='ejecutando')
        vencidos.filter(intentos__gte=MAX_INTENTOS).update(estado='fallido', terminado=ahora, error='Worker perdido; se agotaron los intentos.')
        vencidos.filter(intentos__lt=MAX_INTENTOS).update(estado='pendiente', disponible=ahora, propietario=None)
        pendientes = TrabajoIA.objects.select_for_update(skip_locked=True).filter(
            status=True, estado='pendiente', disponible__lte=ahora)
        if pk is not None:
            pendientes = pendientes.filter(pk=pk)
        trabajo = pendientes.order_by('disponible', 'id').first()
        if trabajo is None:
            return None
        propietario = uuid.uuid4()
        TrabajoIA.objects.filter(pk=trabajo.pk).update(
            estado='ejecutando', propietario=propietario, intentos=trabajo.intentos + 1,
            arrendamiento=ahora + timedelta(seconds=LEASE_SEGUNDOS))
        trabajo.propietario = propietario
        trabajo.intentos += 1
        return trabajo


def renovar(trabajo):
    from ia.models import TrabajoIA
    return TrabajoIA.objects.filter(pk=trabajo.pk, propietario=trabajo.propietario, estado='ejecutando').update(
        arrendamiento=timezone.now() + timedelta(seconds=LEASE_SEGUNDOS))


def terminar(trabajo, resultado=None, error=''):
    from ia.models import TrabajoIA
    estado = 'completado' if not error else ('fallido' if trabajo.intentos >= MAX_INTENTOS else 'pendiente')
    with transaction.atomic():
        actual = TrabajoIA.objects.select_for_update().filter(pk=trabajo.pk,
            propietario=trabajo.propietario, estado='ejecutando').first()
        if actual is None:
            return 0
        repetir = not error and actual.solicitudes > trabajo.solicitudes
        if repetir:
            estado = 'pendiente'
        return TrabajoIA.objects.filter(pk=trabajo.pk).update(
            estado=estado, resultado=resultado or {}, error=sin_secretos(str(error))[:2000],
            intentos=0 if repetir else trabajo.intentos,
            terminado=timezone.now() if estado in ('completado', 'fallido') else None,
            disponible=timezone.now() + timedelta(seconds=0 if repetir else 30 * 2 ** trabajo.intentos),
            propietario=None, arrendamiento=None)


# Tareas de la cola: tipo → función (ruta) que recibe los `datos` del trabajo y su
# id, y devuelve un dict. Las de cada agente viven en su app (`<app>/tareas.py`);
# el motor solo conoce sus nombres, nunca importa a un agente.
TAREAS = {
    'rag_am': 'ia.tareas.construir_rag',
    'preparar_am': 'ia.tareas.preparar_conversacion',
    'resumen': 'ia.tareas.resumir_conversacion',
}


def ejecutar(trabajo):
    from django.utils.module_loading import import_string
    from ia.operacion.trazabilidad import contexto_traza
    ruta = TAREAS.get(trabajo.tipo)
    if ruta is None:
        raise ValueError('Tipo de trabajo no permitido: %s' % trabajo.tipo)
    with contexto_traza(str(trabajo.traza_id), trabajo_id=trabajo.pk, empresa_id=trabajo.empresa_id):
        return import_string(ruta)(trabajo.datos, trabajo_id=trabajo.pk)

def despachar(tipo, clave, datos, empresa_id=None):
    """Encola el trabajo y, si no hay un worker vivo, lo corre en un hilo.

    En producción `procesar_cola_ia` corre como servicio y la cola manda. En
    desarrollo (solo `runserver`) nadie la consume: sin el hilo de respaldo los
    resúmenes y los RAGs no se harían nunca. El hilo reclama ESE trabajo con el
    mismo arrendamiento que el worker, así que no se ejecuta dos veces."""
    pk = encolar(tipo, clave, datos, empresa_id=empresa_id)
    try:
        from ia.operacion.operacion import estado_workers
        if any(w['activo'] for w in estado_workers()):
            return pk
    except Exception:
        pass
    import threading
    transaction.on_commit(lambda: threading.Thread(target=_procesar_en_hilo, args=(pk,), daemon=True).start())
    return pk


def _procesar_en_hilo(pk):
    from django.db import connection
    try:
        trabajo = reclamar(pk=pk)
        if trabajo is None:
            return
        try:
            terminar(trabajo, ejecutar(trabajo))
        except Exception as ex:
            terminar(trabajo, error='%s: %s' % (type(ex).__name__, ex))
    finally:
        connection.close()
