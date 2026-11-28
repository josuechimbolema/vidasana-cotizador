# -*- coding: utf-8 -*-
"""Listado de emisiones del back-office.

Hasta ahora lo emitido solo se veía entrando por su cotización, una por una, o leyendo la
trazabilidad de las llamadas a la API. Esta pantalla responde la pregunta que faltaba: qué
se emitió, para quién y cómo salió.

El DETALLE no se duplica: el modal es el mismo partial que ya usa Cotizaciones AM
(`?action=emision&id=<cotizacion>`), con el payload enviado, la respuesta de la aseguradora
y —para el superusuario— los intentos previos y las trazas HTTP.
"""
from datetime import date, datetime
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum

from core.funciones import addData, paginador, secure_module
from django.shortcuts import render

from core.funciones_entorno import filtrar_por_entorno
from cotizador_am.admin_views._alcance import cotizaciones_visibles
from cotizador_am.models import CotizacionPlanAM, EmisionAM, ESTADO_EMISION_AM_CHOICES


@login_required
@secure_module
def emisiones_admin_view(request):
    data = {
        'titulo': 'Emisiones',
        'descripcion': 'Lo que se emitió contra la aseguradora, y cómo respondió.',
        'modulo': 'Cotizador',
        'ruta': request.path,
        'fecha': str(date.today()),
    }
    addData(request, data)

    hoy = date.today()
    try:
        desde = datetime.strptime(request.GET.get('desde', ''), '%Y-%m-%d').date()
    except ValueError:
        desde = hoy.replace(day=1)
    try:
        hasta = datetime.strptime(request.GET.get('hasta', ''), '%Y-%m-%d').date()
    except ValueError:
        hasta = hoy

    filtros = Q(status=True, fecha_registro__date__gte=desde, fecha_registro__date__lte=hasta)
    url_vars = '&desde=%s&hasta=%s' % (desde, hasta)

    criterio = request.GET.get('criterio', '').strip()
    if criterio:
        filtros &= (Q(contratante_nombre__icontains=criterio) |
                    Q(contratante_identificacion__icontains=criterio) |
                    Q(policy_number__icontains=criterio) |
                    Q(cotizacion__numero_cotizacion__icontains=criterio))
        data['criterio'] = criterio
        url_vars += '&criterio=' + criterio

    estado = request.GET.get('estado', '').strip()
    if estado:
        filtros &= Q(estado=estado)
        data['estado'] = estado
        url_vars += '&estado=' + estado

    # Mismo alcance que las cotizaciones (core/funciones_entorno.py).
    listado = (cotizaciones_visibles(request, EmisionAM).filter(filtros)
               .select_related('empresa', 'aseguradora', 'plan', 'plan_cotizado',
                               'cotizacion', 'asegurado')
               .order_by('-pk'))
    listado, url_vars = filtrar_por_entorno(request, listado, data, url_vars)

    resumen = listado.aggregate(
        total=Count('id'),
        creadas=Count('id', filter=Q(estado='CREADA')),
        con_error=Count('id', filter=Q(estado='ERROR')),
        pendientes=Count('id', filter=Q(estado='PENDIENTE')),
    )
    # Lo emitido se paga por grupo: el total mensual es la suma de lo elegido en cada
    # cotización con emisión creada, contada una sola vez aunque haya tenido reintentos.
    cot_creadas = listado.filter(estado='CREADA').order_by().values('cotizacion_id').distinct()
    resumen['total_mensual'] = (cotizaciones_visibles(request, CotizacionPlanAM)
                                .filter(cotizacion_id__in=cot_creadas, status=True, seleccionado=True)
                                .aggregate(s=Sum('prima_mensual'))['s'] or Decimal('0'))
    data['resumen'] = resumen

    data['desde'], data['hasta'] = desde, hasta
    data['url_vars'] = url_vars
    data['estados'] = ESTADO_EMISION_AM_CHOICES
    paginador(request, listado, 20, data, url_vars)

    pagina = data.get('listado', [])
    grupos = {
        fila['cotizacion_id']: fila
        for fila in (cotizaciones_visibles(request, CotizacionPlanAM)
                     .filter(cotizacion_id__in={e.cotizacion_id for e in pagina if e.cotizacion_id},
                             status=True, seleccionado=True)
                     .values('cotizacion_id')
                     .annotate(total=Sum('prima_mensual'), personas=Count('asegurado_id', distinct=True)))
    }
    for e in pagina:
        grupo = grupos.get(e.cotizacion_id)
        if grupo:
            e.total_grupo, e.personas_grupo = grupo['total'], grupo['personas']
        else:
            e.total_grupo = e.plan_cotizado.prima_mensual if e.plan_cotizado_id else None
            e.personas_grupo = 1
    return render(request, 'cotizador_am/admin/emisiones.html', data)
