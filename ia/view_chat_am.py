# -*- coding: utf-8 -*-
"""Endpoint público del chat de ALMA, el asistente de asistencia médica.

El widget manda la `pantalla` del cotizador donde está (cotizar, recotizar, planes,
enviada, emision) y su token: en Cotizar uno firmado por la página
(`ia.am.pantallas.token_cotizar`); en el resto, el de la cotización. Todas las
respuestas son JSON. Nunca expone errores internos — van a LogIA.

El turno lo resuelve el motor común (`ia.am.chat` sobre `ia.motor.chat`); aquí solo
se decide QUÉ conversación sigue y se aplican los topes del endpoint público.
"""
import json

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from core.funciones import get_decrypt
from cotizador_am.models import CotizacionAM
from ia.am import pantallas as P
from ia.am import versionado
from ia.am.prompts import BOT_NOMBRE_DEFAULT
from ia.models import ConfiguracionIAEmpresa, ConversacionIA, MensajeIA


def _nombre_bot(request):
    config = ConfiguracionIAEmpresa.objects.filter(empresa=request.empresa, status=True).first()
    return (config.nombre_bot if config else '') or BOT_NOMBRE_DEFAULT


def _draft_cotizacion_planes(request, token, payload):
    """Borrador de la pagina de PLANES, para que el chat hable de «lo que ves».

    La implementacion vive en `cotizador_am.funciones_cotizador_am`: es del flujo
    del cotizador, no de la IA, y desde que el paso 2 persiste siempre el borrador
    la usan los dos. Se mantiene este nombre porque ya lo llama el chat.
    """
    from cotizador_am.funciones_cotizador_am import draft_cotizacion_planes
    return draft_cotizacion_planes(request, token, payload)

def _resolver_cotizacion(request):
    """Resuelve la CotizacionAM del turno desde el token del widget:
    - Token de cotienviada {'pk': id}   → la cotización real.
    - Token de planes (datos del cliente) → draft BORRADOR reutilizable.
    - Fallback: pk en sesión."""
    empresa = request.empresa
    token = request.POST.get('token') or ''
    if token:
        ok, payload = get_decrypt(token)
        if ok and isinstance(payload, dict):
            pk = payload.get('pk') or (payload.get('pks') or [None])[0]
            if pk:
                try:
                    return CotizacionAM.objects.filter(
                        pk=int(pk), empresa=empresa, status=True).first()
                except (TypeError, ValueError):
                    return None
            # Token de la página de planes (trae datos del cliente, no un pk)
            if payload.get('fecha_nacimiento') and payload.get('sexo'):
                return _draft_cotizacion_planes(request, token, payload)
    pk = request.session.get('cotam_pk')
    if pk:
        try:
            return CotizacionAM.objects.filter(pk=int(pk), empresa=empresa, status=True).first()
        except (TypeError, ValueError):
            return None
    return None


def _resolver_conversacion(request):
    from ia.disponibilidad import ia_activa
    empresa = getattr(request, 'empresa', None)
    if getattr(empresa, 'pk', None) is None or not ia_activa(request):
        return None, JsonResponse({'error': True, 'message': 'Asistente no disponible.'}, status=403)

    # La pantalla manda: de ella salen la etapa (dónde está hoy el cliente) y el
    # origen (de dónde nació el hilo, si nace ahora).
    pantalla = P.pantalla_de(request) or P.ENVIADA
    etapa = P.ETAPA_DE_PANTALLA[pantalla]
    origen = P.ORIGEN_DE_PANTALLA[pantalla]

    if pantalla in P.SIN_COTIZACION:
        # Antes de cotizar no hay cotización que respalde el gasto: sin el token que
        # firma la página, el endpoint público no llama al modelo.
        if not P.datos_token_cotizar(request):
            return None, JsonResponse({'error': True, 'message': 'Asistente no disponible.'}, status=403)
        cotizacion = None
    else:
        cotizacion = _resolver_cotizacion(request)
        if cotizacion is None:
            return None, JsonResponse({'error': True, 'message': 'No hay una cotización activa.'}, status=400)

    if not request.session.session_key:
        request.session.save()
    session_key = request.session.session_key or ''

    if cotizacion is None:
        conversacion = _conversacion_de_ventana(request, empresa, session_key, etapa, origen)
    else:
        conversacion = _conversacion_de_cotizacion(
            request, empresa, cotizacion, session_key, etapa, origen)

    conversacion.pantalla_actual = pantalla
    return conversacion, None


def _conversacion_de_ventana(request, empresa, session_key, etapa, origen):
    """Hilo del PASO 1: atado a ESTA carga de página, no a la sesión.

    Antes de cotizar no hay nada que retomar: quien vuelve a la página de cotizar
    empieza de cero, como la primera vez. El widget manda `ventana`, un id que se
    genera en cada carga; mientras coincida con el guardado en la sesión seguimos el
    hilo de ESTA visita, y en cuanto cambia se abre uno nuevo.

    Los hilos anteriores quedan con `status=True` a propósito: son conversaciones
    reales del bróker y tienen que seguir viéndose en el panel. Lo único que no se
    hace es reanudarlas.
    """
    ventana = (request.POST.get('ventana') or '').strip()[:64]

    # Cliente con el JS viejo en caché (sin `ventana`): se comporta como antes, un
    # hilo por sesión. Sin esto cada mensaje abriría una conversación nueva.
    if not ventana:
        previa = ConversacionIA.objects.filter(
            empresa=empresa, cotizacion__isnull=True, session_key=session_key,
            etapa=etapa, status=True).exclude(etapa='voz').order_by('-id').first()
        if previa:
            return previa
    elif ventana == (request.session.get('ia_am_ventana') or ''):
        previa = ConversacionIA.objects.filter(
            pk=request.session.get('ia_am_conversacion') or 0, empresa=empresa,
            cotizacion__isnull=True, session_key=session_key, status=True).exclude(etapa='voz').first()
        if previa:
            return previa

    conversacion = ConversacionIA(
        empresa=empresa, cotizacion=None, session_key=session_key,
        etapa=etapa, origen=origen, version_agente=versionado.numero_activo())
    conversacion.save(request=request)
    request.session['ia_am_ventana'] = ventana
    request.session['ia_am_conversacion'] = conversacion.pk
    return conversacion


def _conversacion_de_cotizacion(request, empresa, cotizacion, session_key, etapa, origen):
    """Hilo ÚNICO por cotización: uno solo desde que hay precios hasta la emisión.

    Antes había uno por etapa, así que el cliente que comparaba planes y después
    preguntaba en el formulario de emisión arrancaba de cero y tenía que repetir
    todo. La ETAPA sí se mueve con él —dice en qué punto del embudo está hoy—; el
    ORIGEN queda como nació, porque dice de dónde vino y es lo que se lee después
    en el panel.
    """
    conversacion = ConversacionIA.objects.filter(
        empresa=empresa, cotizacion=cotizacion, session_key=session_key,
        status=True).exclude(etapa='voz').order_by('-id').first()
    if conversacion is None:
        conversacion = ConversacionIA(
            empresa=empresa, cotizacion=cotizacion, session_key=session_key,
            etapa=etapa, origen=origen, version_agente=versionado.numero_activo())
        conversacion.save(request=request)
    elif etapa and conversacion.etapa != etapa:
        conversacion.etapa = etapa
        conversacion.save(request=request)
    return conversacion


def _ids_planes_seleccionados(cotizacion):
    """IDs de CotizacionPlanAM elegidos por el cliente (si la selección es parcial)."""
    try:
        ids = list(cotizacion.planes_cotizados.filter(seleccionado=True, status=True)
                   .values_list('pk', flat=True))
        total = cotizacion.planes_cotizados.filter(status=True).count()
        if ids and len(ids) < total:
            return ids
    except Exception:
        pass
    return []


def _bienvenida(request, conversacion, nombre_bot):
    from ia.am.bienvenidas import bienvenida
    texto = bienvenida(request, getattr(conversacion, 'pantalla_actual', None),
                       conversacion.cotizacion, nombre_bot)
    return texto or versionado.texto('mensaje_bienvenida').replace('{bot}', nombre_bot)


def _abierta(request, conversacion, historial):
    nombre_bot = _nombre_bot(request)
    pantalla = getattr(conversacion, 'pantalla_actual', None) or P.ENVIADA
    return JsonResponse({
        'error': False,
        'bienvenida': _bienvenida(request, conversacion, nombre_bot),
        'nombre_bot': nombre_bot,
        'textos': P.textos_de(pantalla, nombre_bot),
        'historial': historial,
        'planes': _planes_de_conversacion(conversacion),
        'live': _info_voz(request),
    })


def _info_voz(request):
    """Lo que el widget necesita de la voz (botón Hablar, avatar, motor). Nunca rompe el chat."""
    try:
        from ia.am.voz.vista import info_voz
        return info_voz(request)
    except Exception:
        return {'disponible': False}


def _planes_de_conversacion(conversacion):
    """Chips de planes cotizados (id de CotizacionPlanAM, nombre, aseguradora, prima)."""
    planes = []
    try:
        qs = conversacion.cotizacion.planes_cotizados.filter(status=True).select_related(
            'aseguradora', 'plan').order_by('prima_mensual')
        ids_sel = _ids_planes_seleccionados(conversacion.cotizacion)
        if ids_sel:
            qs = qs.filter(pk__in=ids_sel)
        vistos = set()
        for cp in qs:
            clave = (cp.plan_id, cp.aseguradora_id)
            if clave in vistos:
                continue
            vistos.add(clave)
            # `nombre` es el PRODUCTO ("Predilecto 20.000"), que es lo que
            # distingue un chip de otro: una misma aseguradora tiene varios.
            planes.append({
                'id': cp.pk,
                'nombre': (cp.plan.nombre if cp.plan else '') or '',
                'aseguradora': cp.aseguradora.nombre if cp.aseguradora else '',
                'total': str(cp.prima_mensual or 0),
                'periodo': '/mes',
            })
    except Exception:
        pass
    return planes


@csrf_exempt
@require_POST
def chat_am_view(request):
    action = request.POST.get('action', '')

    from ia.voz.vista import ACCIONES_VOZ
    if action in ACCIONES_VOZ:
        from ia.am.voz.vista import accion_voz
        return accion_voz(request, action)

    if action == 'abrir':
        conversacion, error = _resolver_conversacion(request)
        if error:
            return error
        from ia.disponibilidad import servicio_bloqueado
        if servicio_bloqueado(request):
            return JsonResponse({'error': False, 'bloqueado': True,
                                 'mensaje_bloqueo': versionado.texto('mensaje_servicio_inactivo')})
        historial = [
            {'id': m.pk, 'role': m.role, 'contenido': m.contenido, 'util': m.util}
            for m in conversacion.get_mensajes().exclude(role='ai', proveedor='error')
        ]
        # Los RAGs de la cotización se preparan FUERA del request (cola persistente)
        # para que la ventana del chat abra al instante.
        from ia.am.rag import RAG_AM
        RAG_AM.encolar_preparacion(conversacion)
        return _abierta(request, conversacion, historial)

    if action in ('enviar', 'enviar_stream'):
        conversacion, error = _resolver_conversacion(request)
        if error:
            return error
        pregunta = (request.POST.get('mensaje') or '').strip()
        if not pregunta:
            return JsonResponse({'error': True, 'message': 'Escriba una pregunta.'}, status=400)
        if len(pregunta) > versionado.parametro('max_chars_pregunta', int):
            return JsonResponse({'error': True, 'message': 'Su pregunta es demasiado larga.'}, status=400)
        if conversacion.mensajes.filter(status=True).count() >= versionado.parametro('max_mensajes_conversacion', int):
            return JsonResponse({'error': True, 'message': versionado.texto('mensaje_max_mensajes')}, status=429)
        from ia.red.tope_minuto import excede_tope
        tope = excede_tope(request, 'am', conversacion.pk)
        if tope is not None:
            return tope

        plan_ids = []
        for raw in (request.POST.get('plan_ids') or '').split(','):
            if raw.strip().isdigit():
                plan_ids.append(int(raw.strip()))
        if not plan_ids:
            plan_ids = _ids_planes_seleccionados(conversacion.cotizacion)

        # Idempotencia: el retry del navegador/proxy tras un 504 recibe la MISMA
        # respuesta en vez de disparar (y pagar) el turno otra vez. `turno_id` lo
        # manda el widget y se conserva al recurrir del stream al POST clásico.
        from ia.red.idempotencia import (
            clave_turno, turno_iniciar, turno_guardar, turno_liberar)
        clave = clave_turno('am', conversacion.pk, pregunta,
                            turno_id=request.POST.get('turno_id') or '', foco=plan_ids or None)

        from ia.am.chat import responder_pregunta_am, responder_pregunta_am_stream
        if action == 'enviar_stream':
            from ia.red.sse import respuesta_sse
            return respuesta_sse(
                responder_pregunta_am_stream(conversacion, pregunta, request=request,
                                             plan_ids=plan_ids or None),
                versionado.texto('mensaje_fuera_de_servicio'), clave_idempotencia=clave)

        estado, payload = turno_iniciar(clave)
        if estado == 'listo':
            return JsonResponse(payload)
        if estado == 'en_curso':
            return JsonResponse({
                'error': True, 'en_curso': True,
                'message': 'Su mensaje se está procesando, espere un momento…',
            }, status=202)

        try:
            resultado = responder_pregunta_am(conversacion, pregunta, request=request, plan_ids=plan_ids or None)
        except Exception:
            turno_liberar(clave)
            raise
        payload = {
            'error': resultado.error,
            'respuesta': resultado.respuesta,
            'mensaje_id': resultado.mensaje_id,
        }
        if resultado.error:
            turno_liberar(clave)  # un fallo no debe bloquear el retry legítimo
        else:
            turno_guardar(clave, payload)
        return JsonResponse(payload)

    if action == 'reiniciar':
        conversacion, error = _resolver_conversacion(request)
        if error:
            return error
        conversacion.status = False
        conversacion.save()
        nueva, error = _resolver_conversacion(request)
        if error:
            return error
        return _abierta(request, nueva, [])

    if action == 'feedback':
        conversacion, error = _resolver_conversacion(request)
        if error:
            return error
        try:
            mensaje = MensajeIA.objects.get(
                pk=int(request.POST.get('mensaje_id', 0)), conversacion=conversacion, role='ai')
        except (MensajeIA.DoesNotExist, ValueError, TypeError):
            return JsonResponse({'error': True, 'message': 'Mensaje no encontrado.'}, status=404)
        from ia.am.chat import procesar_feedback_am
        procesar_feedback_am(mensaje, request.POST.get('util') == 'true')
        return JsonResponse({'error': False, 'message': '¡Gracias por su opinión!'})

    return JsonResponse({'error': True, 'message': 'Acción no válida.'}, status=400)
