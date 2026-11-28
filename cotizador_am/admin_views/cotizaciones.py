"""Listado admin de cotizaciones AM (cross-empresa).

Cada fila representa UNA CotizacionAM (= un grupo cotizado en una sesión).
Por dentro, una cotización tiene N AseguradoCotizacionAM (titular +
acompañantes) y M CotizacionPlanAM (planes propuestos por miembro,
con `seleccionado` que marca el elegido por el cliente).

Las cuatro entradas de menú (todas, listas, pendientes, archivadas) son la misma vista
con el filtro fijo: `_cotizaciones_listado` sigue el patrón `if action` del proyecto.
"""
import logging
import sys
from datetime import date
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.template.loader import get_template

from core.funciones import addData, get_encrypt, paginador, secure_module
from core.funciones_entorno import filtrar_por_entorno

from ._alcance import cotizaciones_visibles
from cotizador_am.admin_views._helpers import err, ok, safe_view_json
from cotizador_am.funciones_presentacion import miembros_ordenados, opciones_por_producto
from cotizador_am.models import (
    AseguradoraAM, CotizacionAM, CotizacionPlanAM, EmisionAM, EmisionApiRequestAM, PlanAM,
)

logger = logging.getLogger('django.request')

TITULOS_SEGMENTO = {
    'si': ('Cotizaciones Listas',
           'El cliente ya eligió su producto: estas son las que se pueden emitir.'),
    'no': ('Cotizaciones Pendientes',
           'Cotizadas y sin producto elegido todavía: son las que hay que seguir.'),
}

PREFETCH_GRUPO = (
    'asegurados__planes_cotizados__aseguradora',
    'asegurados__planes_cotizados__plan',
    'asegurados__planes_cotizados__plan_dental',
    'planes_cotizados__aseguradora',
    'planes_cotizados__plan',
    'planes_cotizados__plan_dental',
)


@login_required
@secure_module
@safe_view_json
def cotizaciones_admin_view(request):
    return _cotizaciones_listado(request)


@login_required
@secure_module
@safe_view_json
def cotizaciones_listas_view(request):
    """Cotizaciones donde el cliente YA eligio producto."""
    return _cotizaciones_listado(request, segmento='si', archivadas_fijo='no')


@login_required
@secure_module
@safe_view_json
def cotizaciones_pendientes_view(request):
    """Cotizaciones sin producto elegido: las que hay que seguir."""
    return _cotizaciones_listado(request, segmento='no', archivadas_fijo='no')


@login_required
@secure_module
@safe_view_json
def cotizaciones_archivadas_view(request):
    """Cotizaciones archivadas: salieron del listado y se pueden restaurar."""
    return _cotizaciones_listado(request, archivadas_fijo='si')


def _cotizaciones_listado(request, segmento=None, archivadas_fijo=None):
    """Listado de cotizaciones por grupo.

    `segmento` fija el filtro de seleccion y lo saca de la pantalla:
      'si' → LISTAS: el cliente ya eligio su producto.
      'no' → PENDIENTES: cotizo y todavia no eligio; son las que hay que seguir.
    `archivadas_fijo` hace lo mismo con el archivado ('si' = la pantalla de archivadas).
    """
    if archivadas_fijo == 'si':
        titulo = 'Cotizaciones Archivadas'
        descripcion = 'Salieron del listado pero no se borraron: se pueden restaurar.'
    else:
        titulo, descripcion = TITULOS_SEGMENTO.get(
            segmento, ('Cotizaciones', 'Cada fila es un grupo: titular y acompañantes.'))
    data = {
        'titulo': titulo,
        'descripcion': descripcion,
        'segmento': segmento or '',
        'modulo': 'Cotizador',
        'ruta': request.path,
        'fecha': str(date.today()),
    }
    addData(request, data)

    if request.method == 'POST':
        action = request.POST.get('action', '')
        try:
            if action == 'cambiar_estado':
                with transaction.atomic():
                    pk = int(request.POST['id'])
                    nuevo = (request.POST.get('estado') or '').upper()
                    estados_validos = {v for v, _ in CotizacionAM._meta.get_field('estado').choices}
                    if nuevo not in estados_validos:
                        return err('Estado no válido.')
                    obj = cotizaciones_visibles(request, CotizacionAM).get(pk=pk)
                    obj.estado = nuevo
                    obj.save(request)
                    return ok(f'Estado: {obj.get_estado_display()}')

            elif action == 'eliminar':
                with transaction.atomic():
                    pk = int(request.POST['id'])
                    cotizaciones_visibles(request, CotizacionAM).filter(pk=pk).update(status=False)
                    return ok('Cotización archivada.')

            elif action == 'desarchivar':
                with transaction.atomic():
                    pk = int(request.POST['id'])
                    n = cotizaciones_visibles(request, CotizacionAM).filter(
                        pk=pk, status=False).update(status=True)
                    if not n:
                        return err('Esa cotización no está archivada.')
                    return ok('Cotización restaurada.')

            elif action == 'elegir_plan':
                # Un plan y su dental para todo el grupo, igual que el paso 2 del cotizador:
                # cotización nueva en «Listas» y esta archivada. Si la cotización ya tenía
                # planes elegidos pero distintos por persona (el histórico mezclado), elegir
                # uno común es justamente lo que la corrige.
                from cotizador_am.funciones_cotizador_am import elegir_plan_de_borrador
                pk = int(request.POST.get('id') or 0)
                cot = (cotizaciones_visibles(request, CotizacionAM)
                       .filter(pk=pk, status=True).select_related('empresa', 'cliente')
                       .prefetch_related(*PREFETCH_GRUPO).first())
                if not cot:
                    return err('Cotización no encontrada.')
                if cot.plan_grupo_comun() is not None:
                    return err('Esta cotización ya tiene un plan elegido para todo el grupo.')
                if cotizaciones_visibles(request, EmisionAM).filter(
                        cotizacion_id=cot.pk, con_error=False, status=True).exists():
                    return err('Esta cotización ya se emitió: no se puede cambiar el plan.')
                nueva, error = elegir_plan_de_borrador(
                    cot, request.POST.get('plan_id'), request.POST.get('plan_dental_id'),
                    asesor=request.user)
                if error:
                    return err(error)
                return ok(f'Plan elegido. La cotización {nueva.numero_cotizacion} pasó a «Cotizaciones Listas».')

            return err(f'Acción no soportada: {action}')
        except Exception as ex:
            logger.exception('cotizaciones admin POST %s', action)
            return err(f'{type(ex).__name__}: {ex}', linea=sys.exc_info()[-1].tb_lineno)

    elif request.method == 'GET':
        if 'action' in request.GET:
            action = (request.GET.get('action') or '').lower()
            id_txt = (request.GET.get('id') or '0').strip()
            if not id_txt.isdigit():
                return err('id inválido', status=400)
            pk = int(id_txt)
            try:
                if action == 'detalle':
                    cot = (cotizaciones_visibles(request, CotizacionAM).filter(pk=pk, status=True)
                           .select_related('cliente', 'asesor', 'empresa')
                           .prefetch_related(*PREFETCH_GRUPO).first())
                    if not cot:
                        return err('Cotización no encontrada.', status=404)

                    miembros = miembros_ordenados(cot)
                    elegidos = {cp.asegurado_id: cp for cp in cot.planes_cotizados.all()
                                if cp.status and cp.seleccionado}
                    personas = [{
                        'asegurado':     a,
                        'etiqueta':      a.etiqueta,
                        'nombre_real':   a.nombre_real,
                        'plan_cotizado': elegidos.get(a.pk),
                    } for a in miembros]
                    plan_grupo = cot.plan_grupo_comun()
                    emitida = cotizaciones_visibles(request, EmisionAM).filter(
                        cotizacion_id=cot.pk, con_error=False, status=True).exists()

                    opciones = opciones_por_producto(cot)
                    for o in opciones:
                        por_asegurado = {p['asegurado'].pk: p for p in o['personas']}
                        o['celdas'] = [por_asegurado.get(a.pk) for a in miembros]

                    planes_elegibles = []
                    if plan_grupo is None and not emitida:
                        from cotizador_am.funciones_cotizador_am import miembros_de_cotizacion
                        from cotizador_am.view_planes import _armar_planes
                        planes_elegibles, _, _ = _armar_planes(
                            cot.empresa, miembros_de_cotizacion(cot), 'todos')
                        posicion = {a.pk: (i, a) for i, a in enumerate(miembros)}
                        por_idx = list(cot.asegurados.order_by('indice_miembro', 'pk')
                                       .values_list('pk', flat=True))
                        for p in planes_elegibles:
                            for o in p['opciones_dental']:
                                desglose = []
                                for d in o['detalle_miembros']:
                                    orden, a = posicion[por_idx[d['idx']]]
                                    desglose.append({'orden': orden, 'etiqueta': a.etiqueta,
                                                     'nombre_real': a.nombre_real,
                                                     'prima_mensual': d['prima_mensual']})
                                o['desglose'] = sorted(desglose, key=lambda x: x['orden'])

                    hay_seleccion = bool(elegidos)
                    contexto = {
                        'cotizacion':       cot,
                        'miembros':         miembros,
                        'n_personas':       len(miembros),
                        'personas':         personas,
                        'plan_grupo':       plan_grupo,
                        'hay_seleccion':    hay_seleccion,
                        'mezclado':         hay_seleccion and plan_grupo is None,
                        'emitida':          emitida,
                        'total_elegido':    sum((cp.prima_mensual or Decimal('0'))
                                                for cp in elegidos.values()),
                        'desde':            cot.total_mensual_min,
                        'opciones':         opciones,
                        'ver_historico':    bool(opciones) and plan_grupo is None
                                            and (hay_seleccion or not planes_elegibles),
                        'planes_elegibles': planes_elegibles,
                        'ruta':             request.path,
                    }
                    html = get_template('cotizador_am/admin/detalle_cotizacion.html').render(contexto)
                    return JsonResponse({'result': True, 'data': html})

                elif action == 'emision':
                    from cotizador_am.admin_views._presentacion_emision import (
                        resumen_respuesta, secciones_desde_payload,
                    )
                    cot = (cotizaciones_visibles(request, CotizacionAM).filter(pk=pk, status=True)
                           .select_related('cliente', 'empresa').first())
                    if not cot:
                        return err('Cotización no encontrada.', status=404)
                    emisiones = list(cotizaciones_visibles(request, EmisionAM)
                                     .filter(cotizacion_id=cot.pk)
                                     .select_related('aseguradora', 'plan', 'plan_cotizado__plan_dental',
                                                     'asegurado')
                                     .order_by('-pk'))
                    if not emisiones:
                        return err('Esta cotización todavía no tiene emisión registrada.', status=404)
                    emision = next((e for e in emisiones if not e.con_error), emisiones[0])

                    elegidos = list(cotizaciones_visibles(request, CotizacionPlanAM)
                                    .filter(cotizacion_id=cot.pk, status=True, seleccionado=True)
                                    .select_related('plan_dental', 'asegurado'))
                    plan_dental = (emision.plan_cotizado.plan_dental if emision.plan_cotizado_id
                                   else next((cp.plan_dental for cp in elegidos
                                              if cp.asegurado.parentesco == 'TITULAR'), None))

                    es_super = request.user.is_superuser
                    previas, trazas = [], []
                    if es_super:
                        previas = [{'emision': e, 'respuesta': resumen_respuesta(e.respuesta_cruda)}
                                   for e in emisiones if e.pk != emision.pk]
                        trazas = [{'traza': t, 'respuesta': resumen_respuesta(t.respuesta)}
                                  for t in cotizaciones_visibles(request, EmisionApiRequestAM)
                                  .filter(Q(emision_id=emision.pk) | Q(cotizacion_am_id=cot.pk))
                                  .order_by('-pk')[:20]]

                    contexto = {
                        'cotizacion':        cot,
                        'emision':           emision,
                        'plan_dental':       plan_dental,
                        'total_grupo':       sum((cp.prima_mensual or Decimal('0')) for cp in elegidos),
                        'n_personas':        len({cp.asegurado_id for cp in elegidos}),
                        'secciones':         secciones_desde_payload(emision.request_payload),
                        'respuesta':         resumen_respuesta(emision.respuesta_cruda),
                        'es_super':          es_super,
                        'emisiones_previas': previas,
                        'trazas':            trazas,
                        'ruta':              request.path,
                    }
                    html = get_template('cotizador_am/admin/detalle_emision.html').render(contexto)
                    return JsonResponse({'result': True, 'data': html})

                elif action == 'pdf':
                    from cotizador_am.funciones_cotizador_am import generar_pdf_bytes
                    cot = (cotizaciones_visibles(request, CotizacionAM).filter(pk=pk, status=True)
                           .select_related('empresa')
                           .prefetch_related(
                               'asegurados__planes_cotizados__aseguradora',
                               'asegurados__planes_cotizados__plan__coberturas',
                               'asegurados__planes_cotizados__plan_dental__procedimientos',
                           ).first())
                    if not cot:
                        return err('Cotización no encontrada.', status=404)
                    resp = HttpResponse(generar_pdf_bytes(request, cot), content_type='application/pdf')
                    resp['Content-Disposition'] = f'inline; filename="{cot.numero_cotizacion}.pdf"'
                    return resp

                elif action == 'pdf-plan':
                    from cotizador_am.funciones_cotizador_am import generar_pdf_plan_bytes
                    cp = (cotizaciones_visibles(request, CotizacionPlanAM).filter(pk=pk, status=True)
                          .select_related('cotizacion__empresa', 'asegurado', 'aseguradora',
                                          'plan', 'plan_dental')
                          .prefetch_related('plan__coberturas', 'plan_dental__procedimientos')
                          .first())
                    if not cp:
                        return err('Plan cotizado no encontrado.', status=404)
                    rol = (cp.asegurado.parentesco or 'TITULAR').lower()
                    if cp.asegurado.parentesco != 'TITULAR' and cp.asegurado.indice_miembro:
                        rol = f'{rol}{cp.asegurado.indice_miembro}'
                    filename = f'{cp.cotizacion.numero_cotizacion}-{rol}-{cp.plan.codigo}.pdf'.lower()
                    resp = HttpResponse(generar_pdf_plan_bytes(request, cp), content_type='application/pdf')
                    resp['Content-Disposition'] = f'inline; filename="{filename}"'
                    return resp

                return err(f'Acción no soportada: {action}')
            except Exception as ex:
                logger.exception('cotizaciones admin GET %s', action)
                return err(f'{type(ex).__name__}: {ex}', linea=sys.exc_info()[-1].tb_lineno)

    aseg_id     = request.GET.get('aseguradora_id')
    plan_id     = request.GET.get('plan_id')
    estado      = request.GET.get('estado')
    origen      = request.GET.get('origen')
    seleccion   = segmento or request.GET.get('seleccion', 'todas')
    fecha_desde = request.GET.get('fecha_desde')
    fecha_hasta = request.GET.get('fecha_hasta')
    criterio    = (request.GET.get('criterio') or '').strip()

    # `archivadas_fijo` vale en las TRES pantallas dedicadas (oculta el desplegable) y,
    # como es un string, 'no' también es verdadero: «esta es LA pantalla de archivadas»
    # se mira por su valor.
    archivadas = archivadas_fijo or request.GET.get('archivadas', 'no')
    if archivadas == 'si':
        filtros = Q(status=False)
    elif archivadas == 'todas':
        filtros = Q()
    else:
        archivadas = 'no'
        filtros = Q(status=True)
    data['archivadas_sel'] = archivadas
    data['archivadas_fijo'] = bool(archivadas_fijo)
    data['es_archivadas'] = archivadas_fijo == 'si'
    url_vars = '' if archivadas == 'no' else f'&archivadas={archivadas}'
    if aseg_id and aseg_id.isdigit():
        filtros &= Q(planes_cotizados__aseguradora_id=int(aseg_id))
        url_vars += f'&aseguradora_id={aseg_id}'
    if plan_id and plan_id.isdigit():
        filtros &= Q(planes_cotizados__plan_id=int(plan_id))
        url_vars += f'&plan_id={plan_id}'
    if estado:
        filtros &= Q(estado=estado)
        url_vars += f'&estado={estado}'
    if origen:
        filtros &= Q(origen=origen)
        url_vars += f'&origen={origen}'
    if seleccion == 'si':
        filtros &= Q(planes_cotizados__seleccionado=True)
        url_vars += '&seleccion=si'
    elif seleccion == 'no':
        filtros &= ~Q(planes_cotizados__seleccionado=True)
        url_vars += '&seleccion=no'
    if fecha_desde:
        filtros &= Q(fecha_registro__gte=fecha_desde)
        url_vars += f'&fecha_desde={fecha_desde}'
    if fecha_hasta:
        filtros &= Q(fecha_registro__lte=fecha_hasta)
        url_vars += f'&fecha_hasta={fecha_hasta}'
    if criterio:
        filtros &= (
            Q(numero_cotizacion__icontains=criterio) |
            Q(asegurados__cedula__icontains=criterio) |
            Q(asegurados__nombres__icontains=criterio) |
            Q(asegurados__apellidos__icontains=criterio) |
            Q(cliente__nombres__icontains=criterio) |
            Q(cliente__apellidos__icontains=criterio) |
            Q(cliente__documento__icontains=criterio) |
            Q(planes_cotizados__plan__nombre__icontains=criterio) |
            Q(planes_cotizados__aseguradora__nombre__icontains=criterio)
        )
        url_vars += f'&criterio={criterio}'

    qs = (
        cotizaciones_visibles(request, CotizacionAM).filter(filtros)
        .select_related('cliente', 'asesor', 'empresa', 'usuario_modificacion')
        .prefetch_related('asegurados', *PREFETCH_GRUPO)
        .distinct()
        .order_by('-pk')
    )
    qs, url_vars = filtrar_por_entorno(request, qs, data, url_vars)

    # Resumen por cotización y por persona, no por fila de plan cotizado: un grupo de
    # cuatro que eligió un plan es UNA cotización y cuatro personas cubiertas.
    cot_pks = list(qs.values_list('pk', flat=True))
    elegidos_resumen = cotizaciones_visibles(request, CotizacionPlanAM).filter(
        cotizacion_id__in=cot_pks, status=True, seleccionado=True,
    )
    resumen = elegidos_resumen.aggregate(
        cotizaciones=Count('cotizacion_id', distinct=True),
        personas=Count('asegurado_id', distinct=True),
        total=Sum('prima_mensual'),
    )

    estados_choices = CotizacionAM._meta.get_field('estado').choices
    por_estado_dict = {row['estado']: row['n']
                       for row in qs.values('estado').annotate(n=Count('pk'))}
    por_estado_lista = [(v, l, por_estado_dict.get(v, 0)) for v, l in estados_choices]

    planes_qs = PlanAM.objects.filter(status=True).select_related('aseguradora')
    if aseg_id and aseg_id.isdigit():
        planes_qs = planes_qs.filter(aseguradora_id=int(aseg_id))
    planes_disponibles = list(planes_qs.order_by('aseguradora__nombre', 'monto_cobertura'))

    data.update({
        'resumen': {
            'total_grupos':        len(cot_pks),
            'con_plan_elegido':    resumen['cotizaciones'] or 0,
            'personas_cubiertas':  resumen['personas'] or 0,
            'total_mensual':       resumen['total'] or Decimal('0'),
        },
        'list_count':                 len(cot_pks),
        'url_vars':                   url_vars,
        'por_estado_lista':           por_estado_lista,
        'aseguradoras_disponibles':   AseguradoraAM.objects.filter(status=True),
        'planes_disponibles':         planes_disponibles,
        'estados':                    estados_choices,
        'origenes':                   CotizacionAM._meta.get_field('origen').choices,
        'origen_sel':                 origen or '',
        'aseguradora_id_sel':         aseg_id or '',
        'plan_id_sel':                plan_id or '',
        'estado_sel':                 estado or '',
        'seleccion_sel':              seleccion or '',
        'fecha_desde':                fecha_desde or '',
        'fecha_hasta':                fecha_hasta or '',
        'criterio':                   criterio,
    })
    paginador(request, qs, 30, data)

    listado_pag = data.get('listado', [])
    emisiones_map = {}
    pks_pag = [c.pk for c in listado_pag]
    if pks_pag:
        for em in (cotizaciones_visibles(request, EmisionAM)
                   .filter(cotizacion_id__in=pks_pag, con_error=False)
                   .order_by('cotizacion_id', '-pk')):
            emisiones_map.setdefault(em.cotizacion_id, em)

    puerto = request.get_host().partition(':')[2]
    for c in listado_pag:
        c.emision = emisiones_map.get(c.pk)
        c.miembros = miembros_ordenados(c)
        c.miembros_cnt = len(c.miembros)
        c.titular_obj = c.miembros[0] if c.miembros else None
        c.acompanantes = c.miembros[1:]
        vigentes = [p for p in c.planes_cotizados.all() if p.status]
        seleccionados = [p for p in vigentes if p.seleccionado]
        c.seleccionados_cnt = len(seleccionados)
        c.total_elegido = sum((p.prima_mensual or Decimal('0')) for p in seleccionados)
        c.plan_comun = c.plan_grupo_comun()
        c.planes_distintos = len({p.plan_id for p in vigentes})
        c.aseguradoras_cotizadas = ', '.join(sorted({p.aseguradora.nombre for p in vigentes
                                                     if p.aseguradora}))
        c.desde = Decimal('0') if seleccionados else c.total_mensual_min

        # La emisión la hace el cliente en el dominio de SU asesor: el enlace se arma con
        # el host del tenant dueño de la cotización, desde el plan elegido del titular.
        c.emitir_url = ''
        cp_tit = None
        if c.titular_obj:
            cp_tit = next((cp for cp in c.titular_obj.planes_cotizados.all()
                           if cp.seleccionado and cp.status), None)
        if (cp_tit and (c.plan_comun or len(c.miembros) <= 1)
                and cp_tit.aseguradora and cp_tit.aseguradora.modo_cotizacion == 'API'
                and cp_tit.plan and cp_tit.plan.plan_id_vidabuena):
            ok_enc, token = get_encrypt({'pk': c.pk})
            base = (c.empresa.url or '').rstrip('/') if c.empresa else ''
            if base and puerto not in ('', '80', '443'):
                base = '{}:{}'.format(base, puerto)
            if ok_enc and base:
                c.emitir_url = '{}/cotizar/emitir/?id={}&cp={}'.format(base, token, cp_tit.pk)

    return render(request, 'cotizador_am/admin/cotizaciones.html', data)
