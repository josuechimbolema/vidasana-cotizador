# -*- coding: utf-8 -*-
"""Conversaciones del asistente IA: qué le están preguntando los clientes, por bróker y fechas.

Consumo y gasto responde "cuánto se gastó". Esta pantalla responde la otra mitad: "en qué
se gastó" — el hilo completo de cada conversación, con el 👍/👎 del cliente y qué modelo
contestó cada turno.

El consumo de una conversación NO sale del FK `ConsumoIA.conversacion` (es legacy y el
motor AM no lo usa): el enlace vive en `metadatos['am_conversacion_id']`, igual que en
`ConversacionIA.get_consumos()`. Acá se agrega en bloque para toda la página, en vez de
consultar conversación por conversación.
"""
import sys
from datetime import date, datetime, timedelta

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Max, Q, Sum
from django.http import JsonResponse
from django.shortcuts import render

from core.funciones import addData, paginador, secure_module
from core.funciones_adicionales import salva_logs
from core.funciones_entorno import es_plataforma, filtrar_por_entorno, visibles
from ia.funciones.reportes_consumo import trazas_de_conversacion

from .models import (ConsumoIA, ConversacionIA, ETAPA_CONVERSACION_CHOICES,
                     ORIGEN_CONVERSACION_CHOICES)

FEEDBACK_CHOICES = (
    ('', 'Todas'),
    ('util', 'Con 👍'),
    ('no_util', 'Con 👎'),
    ('sin_feedback', 'Sin calificar'),
)


@login_required
@secure_module
def conversacionesIAView(request):
    data = {
        'titulo': 'Conversaciones IA',
        'descripcion': 'Qué le preguntan al asistente, por bróker y fechas.',
        'modulo': 'Asistente IA',
        'ruta': request.path,
        'fecha': str(date.today()),
    }
    addData(request, data)
    # El modulo se comparte con el asesor, que lee las conversaciones de su entorno.
    # Costos, tokens, modelos y prompts son solo del superusuario: si no lo es, no
    # salen del servidor.
    data['ver_costos'] = ver_costos = es_plataforma(request)

    if 'action' in request.GET:
        data['action'] = action = request.GET['action']
        if action == 'hilo':
            try:
                conversacion = visibles(request, ConversacionIA).select_related(
                    'empresa', 'cotizacion').get(pk=int(request.GET['pk']), status=True)
                mensajes = [{
                    'id': m.pk,
                    'role': m.role,
                    'quien': m.get_role_display(),
                    'contenido': m.contenido or '',
                    'util': m.util,
                    'en_rag': m.en_rag,
                    'canal': m.canal or 'chat',
                    'voz': _resumen_voz(m.traza_voz),
                    'dia': m.fecha_registro.strftime('%d/%m/%Y') if m.fecha_registro else '',
                    'hora': m.fecha_registro.strftime('%H:%M') if m.fecha_registro else '',
                } for m in conversacion.get_mensajes()[:400]]
                return JsonResponse({
                    'result': True,
                    'conversacion': {
                        'id': conversacion.pk,
                        'empresa': conversacion.empresa.nombre if conversacion.empresa else '(global)',
                        'cotizacion': conversacion.cotizacion_id,
                        'etapa': conversacion.get_etapa_display(),
                        'origen': conversacion.get_origen_display(),
                        'resumen': conversacion.resumen_historial or '',
                        'mensajes': len(mensajes),
                        'util': sum(1 for m in mensajes if m['util'] is True),
                        'no_util': sum(1 for m in mensajes if m['util'] is False),
                    },
                    'mensajes': mensajes,
                })
            except ConversacionIA.DoesNotExist:
                return JsonResponse({'result': False, 'message': 'La conversación no existe.'})
            except Exception as ex:
                salva_logs(request, __file__, request.method, action, type(ex).__name__,
                           'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
                return JsonResponse({'result': False, 'message': 'Intente nuevamente'})

        elif action == 'traza':
            # Solo el superusuario: modelos, tokens, costos y prompts no salen del
            # servidor para nadie más.
            if not ver_costos:
                return JsonResponse({'result': False, 'message': 'No tiene acceso a la traza de consumo.'})
            try:
                conversacion = visibles(request, ConversacionIA).select_related(
                    'empresa', 'cotizacion').get(pk=int(request.GET['pk']), status=True)
                # La traza de cada turno (modelo, tokens in/out, costo, latencia,
                # RAGs y prompt de sistema) vive en el JSON del consumo: se reparte
                # entre las respuestas del asistente y cada una se acompaña de la
                # pregunta que la provocó.
                lista = list(conversacion.get_mensajes()[:400])
                por_mensaje, andamiaje = trazas_de_conversacion(conversacion, lista)
                turnos, pregunta = [], ''
                for m in lista:
                    if m.role != 'ai':
                        pregunta = m.contenido or ''
                        continue
                    detalle = por_mensaje.get(m.pk)
                    turnos.append({
                        'id': m.pk,
                        'numero': len(turnos) + 1,
                        'pregunta': pregunta or (detalle or {}).get('pregunta') or '',
                        'respuesta': m.contenido or '',
                        'fecha': m.fecha_registro.strftime('%d/%m/%Y %H:%M') if m.fecha_registro else '',
                        'canal': m.canal or 'chat',
                        'util': m.util,
                        'traza': detalle,
                    })
                    pregunta = ''
                tokens, costo, llamadas = conversacion.totales_consumo()
                latencias = [t['traza']['latencia_ms'] for t in turnos
                             if t['traza'] and t['traza'].get('latencia_ms')]
                modelos = sorted({'%s · %s' % (t['traza']['proveedor'], t['traza']['modelo'])
                                  for t in turnos if t['traza'] and t['traza'].get('modelo')})
                return JsonResponse({
                    'result': True,
                    'conversacion': {
                        'id': conversacion.pk,
                        'empresa': conversacion.empresa.nombre if conversacion.empresa else '(global)',
                        'cotizacion': conversacion.cotizacion_id,
                        'etapa': conversacion.get_etapa_display(),
                        'origen': conversacion.get_origen_display(),
                        'tokens': tokens,
                        'costo': '{:.6f}'.format(costo),
                        'llamadas': llamadas,
                        'turnos': len(turnos),
                        'con_traza': sum(1 for t in turnos if t['traza']),
                        'latencia_media': int(sum(latencias) / len(latencias)) if latencias else 0,
                        'modelos': modelos,
                        'costo_andamiaje': '{:.6f}'.format(sum(float(a['costo']) for a in andamiaje)),
                    },
                    'turnos': turnos,
                    'andamiaje': andamiaje,
                })
            except ConversacionIA.DoesNotExist:
                return JsonResponse({'result': False, 'message': 'La conversación no existe.'})
            except Exception as ex:
                salva_logs(request, __file__, request.method, action, type(ex).__name__,
                           'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
                return JsonResponse({'result': False, 'message': 'Intente nuevamente'})

    hoy = date.today()
    try:
        desde = datetime.strptime(request.GET.get('desde', ''), '%Y-%m-%d').date()
    except ValueError:
        desde = hoy - timedelta(days=29)
    try:
        hasta = datetime.strptime(request.GET.get('hasta', ''), '%Y-%m-%d').date()
    except ValueError:
        hasta = hoy

    filtros = Q(status=True, fecha_registro__date__gte=desde, fecha_registro__date__lte=hasta)
    url_vars = '&desde=%s&hasta=%s' % (desde, hasta)

    etapa = request.GET.get('etapa', '').strip()
    if etapa:
        filtros &= Q(etapa=etapa)
        data['etapa'] = etapa
        url_vars += '&etapa=' + etapa

    origen = request.GET.get('origen', '').strip()
    if origen:
        filtros &= Q(origen=origen)
        data['origen'] = origen
        url_vars += '&origen=' + origen

    criterio = request.GET.get('criterio', '').strip()
    if criterio:
        filtros &= (Q(mensajes__contenido__icontains=criterio) |
                    Q(cotizacion__numero_cotizacion__icontains=criterio))
        data['criterio'] = criterio
        url_vars += '&criterio=' + criterio

    feedback = request.GET.get('feedback', '').strip()
    if feedback == 'util':
        filtros &= Q(mensajes__util=True)
    elif feedback == 'no_util':
        filtros &= Q(mensajes__util=False)
    if feedback:
        data['feedback'] = feedback
        url_vars += '&feedback=' + feedback

    base, url_vars = filtrar_por_entorno(request, visibles(request, ConversacionIA), data, url_vars)
    listado = base.filter(filtros).select_related(
        'empresa', 'cotizacion').annotate(
        total_mensajes=Count('mensajes', filter=Q(mensajes__status=True), distinct=True),
        pulgares_arriba=Count('mensajes', filter=Q(mensajes__util=True), distinct=True),
        pulgares_abajo=Count('mensajes', filter=Q(mensajes__util=False), distinct=True),
        ultima_actividad=Max('mensajes__fecha_registro'),
    ).distinct()

    if feedback == 'sin_feedback':
        listado = listado.filter(pulgares_arriba=0, pulgares_abajo=0)

    data['totales'] = {
        'conversaciones': listado.count(),
        'mensajes': sum(c.total_mensajes for c in listado),
    }
    paginador(request, listado.order_by('-fecha_registro'), 20, data, url_vars)

    # Consumo de las conversaciones de ESTA página, en una sola consulta: el enlace es
    # la clave `am_conversacion_id` del JSON de metadatos, no un FK.
    pagina = data.get('listado') or []
    ids = [c.pk for c in pagina]
    consumos = {}
    if ids and ver_costos:
        for fila in (ConsumoIA.todos
                     .filter(metadatos__am_conversacion_id__in=ids)
                     .values('metadatos__am_conversacion_id')
                     .annotate(tokens=Sum('tokens_total'), costo=Sum('costo_usd'),
                               llamadas=Count('id'))):
            consumos[fila['metadatos__am_conversacion_id']] = fila
    for conversacion in pagina:
        fila = consumos.get(conversacion.pk) or {}
        conversacion.consumo_tokens = fila.get('tokens') or 0
        conversacion.consumo_costo = fila.get('costo') or 0
        conversacion.consumo_llamadas = fila.get('llamadas') or 0

    data['desde'], data['hasta'] = desde, hasta
    data['url_vars'] = url_vars
    data['etapas'] = ETAPA_CONVERSACION_CHOICES
    data['origenes'] = ORIGEN_CONVERSACION_CHOICES
    data['feedback_choices'] = FEEDBACK_CHOICES
    return render(request, 'ia/conversaciones/listado.html', data)


def _resumen_voz(traza):
    """Cómo sonó y cómo se escuchó una respuesta hablada (lo reporta el navegador)."""
    if not traza:
        return ''
    from ia.voz.costos import ESCUCHAS
    from ia.voz.traza import NOMBRES_API
    partes = []
    if traza.get('voz'):
        partes.append('habló con %s' % NOMBRES_API.get(traza['voz'], traza['voz']))
    if traza.get('escucha'):
        partes.append('escuchó con %s' % ESCUCHAS.get(traza['escucha'], (traza['escucha'],))[0].lower())
    if traza.get('primer_audio_ms'):
        partes.append('primer audio en %s ms' % traza['primer_audio_ms'])
    if traza.get('fallaron'):
        partes.append('%s frase(s) fallaron' % traza['fallaron'])
    if traza.get('interrumpido'):
        partes.append('el cliente lo interrumpió')
    return ' · '.join(partes)
