"""Cotizador AM — PASO 3: cotización enviada (resultado).

URL:  /cotizar/cotienviada/?id=<token>     (token = {'pk': <cotizacion_pk>})

GET  → render con la cotización (1 grupo, N miembros, M planes propuestos).

POST con dispatch por `action`:
    action=seleccionar    cotizacion_plan_id=<pk>   → marca ese CotizacionPlanAM
                                                       como elegido y desmarca
                                                       las demás opciones del
                                                       mismo miembro.
GET (alternativo): ?action=pdf → PDF inline (1 PDF por grupo).
"""
import logging
from collections import OrderedDict
from datetime import date
from decimal import Decimal

from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from core.funciones import addData, get_decrypt
from cotizador_am.funciones_cotizador_am import (
    cotimedica_habilitado_required,
    err_json as _err,
    generar_pdf_bytes,
    generar_pdf_plan_bytes,
    motivo_no_emitible,
    ok_json as _ok,
    read_body,
)
from cotizador_am.funciones_presentacion import coberturas_agrupadas, miembros_ordenados
from cotizador_am.models import CotizacionAM, CotizacionPlanAM


logger = logging.getLogger('django.request')


@cotimedica_habilitado_required
def cotienviada_view(request):
    data = {
        'titulo': 'Cotización enviada',
        'modulo': 'Cotizador',
        'ruta': request.path,
        'fecha': str(date.today()),
    }
    addData(request, data)

    if request.method == 'POST':
        body = read_body(request)
        action = (body.get('action') or '').strip().lower()
        try:
            if action == 'seleccionar':
                return _seleccionar(request, body)
            return _err(f'action POST no soportado: {action}. Válido: seleccionar.')
        except Exception:
            logger.exception('cotimedica cotienviada_view %s', action)
            return JsonResponse({'ok': False, 'error': 'No se pudo procesar la solicitud.'}, status=500)

    accion_get = (request.GET.get('action') or '').strip().lower()
    if accion_get == 'pdf':
        return _pdf_inline(request)
    if accion_get == 'pdf-plan':
        return _pdf_plan_inline(request)

    token = request.GET.get('id') or ''
    ok_dec, payload = get_decrypt(token)
    if not ok_dec or not isinstance(payload, dict):
        data['error'] = 'Enlace inválido o expirado.'
        return render(request, 'cotizador_am/cotizacion_enviada.html', data)

    # Token nuevo: {'pk': ...}. Compat con tokens viejos: {'pks': [..]}.
    cot_pk = payload.get('pk') or (payload.get('pks') or [None])[0]
    try:
        cot_pk = int(cot_pk)
    except (TypeError, ValueError):
        data['error'] = 'Enlace inválido.'
        return render(request, 'cotizador_am/cotizacion_enviada.html', data)

    cotizacion = (
        CotizacionAM.objects.filter(pk=cot_pk, empresa=request.empresa, status=True)
        .select_related('cliente', 'asesor')
        .prefetch_related(
            'asegurados__planes_cotizados__aseguradora',
            'asegurados__planes_cotizados__plan__coberturas',
            'asegurados__planes_cotizados__plan_dental',
        )
        .first()
    )
    if not cotizacion:
        data['error'] = 'No se encontró la cotización.'
        return render(request, 'cotizador_am/cotizacion_enviada.html', data)

    asegurados = miembros_ordenados(cotizacion)
    titular = next((a for a in asegurados if a.parentesco == 'TITULAR'), None) \
              or (asegurados[0] if asegurados else None)

    productos = OrderedDict()
    miembros_vm = []
    for a in asegurados:
        planes = sorted(
            (cp for cp in a.planes_cotizados.all() if cp.status),
            key=lambda cp: (not cp.seleccionado, cp.prima_mensual, cp.pk),
        )
        for cp in planes:
            cp.clave_producto = f'{cp.plan_id}-{cp.plan_dental_id}'
            productos.setdefault(cp.clave_producto, cp)
        miembros_vm.append({
            'asegurado':         a,
            'etiqueta':          a.etiqueta,
            'nombre_real':       a.nombre_real,
            'miembro_label':     a.nombre_real or a.etiqueta,
            'edad':              a.edad_calculada,
            'sexo_display':      a.get_sexo_display(),
            'es_titular':        a.parentesco == 'TITULAR',
            'planes_cotizados':  planes,
            'plan_seleccionado': next((p for p in planes if p.seleccionado), None),
            'n_opciones':        len(planes),
        })

    coberturas_json = {
        clave: [{'titulo': g['titulo'], 'items': g['items']}
                for g in coberturas_agrupadas(cp.plan, dental=cp.plan_dental)]
        for clave, cp in productos.items()
    }

    cantidad = len(miembros_vm)
    es_grupo = cantidad > 1
    total_mes_sel = cotizacion.total_mensual_seleccionado or Decimal('0')
    total_mes_min = cotizacion.total_mensual_min or Decimal('0')

    grupo_plan = None
    base = cotizacion.plan_grupo_comun()
    if base:
        grupo_plan = {
            'aseguradora': base.aseguradora,
            'plan':        base.plan,
            'plan_dental': base.plan_dental,
            'clave':       f'{base.plan_id}-{base.plan_dental_id}',
            'es_api':      bool(base.aseguradora
                                and base.aseguradora.modo_cotizacion == 'API'
                                and base.plan.plan_id_vidabuena),
            'cp_titular':  cotizacion.cp_titular_seleccionado() or base,
            'total':       total_mes_sel,
            'personas':    cotizacion.personas_plan_grupo(),
        }

        # Estado posterior a la cotización: ¿ya se emitió? ¿ya se pagó?
    emision = cotizacion.emision_vigente()
    data['emision'] = emision
    data['pagada'] = bool(emision and (emision.status_api or '').upper() == 'PAID')




    data.update({
        'motivo_no_emitible': motivo_no_emitible(cotizacion),
        'grupo_plan':         grupo_plan,
        'cotizacion':         cotizacion,
        'titular':            titular,
        'asegurado':          titular,
        'miembros':           miembros_vm,
        'cantidad_miembros':  cantidad,
        'es_grupo':           es_grupo,
        'tipo_grupo':         cotizacion.tipo_grupo or 'INDIVIDUAL',
        'tipo_grupo_label':   ('Titular + 1' if cotizacion.tipo_grupo == 'TITULAR_MAS_UNO'
                               else 'Familia' if es_grupo else 'Individual'),
        'total_mes':          total_mes_sel,
        'total_mes_min':      total_mes_min,
        'todos_eligieron':    all(m['plan_seleccionado'] for m in miembros_vm),
        'productos':          list(productos.values()),
        'coberturas_json':    coberturas_json,
    })

    # Widget del asistente: solo si la empresa tiene la IA activa y configurada.
    # El widget resuelve la cotizacion por el mismo token firmado de este enlace.
    from ia.am.pantallas import ENVIADA, contexto_widget_am
    data.update(contexto_widget_am(request, token, ENVIADA))
    return render(request, 'cotizador_am/cotizacion_enviada.html', data)


# ─────────────────────────────────────────────────────────────────────────────
# Sub-handlers
# ─────────────────────────────────────────────────────────────────────────────
def _seleccionar(request, body):
    """Marca un CotizacionPlanAM como elegido y desmarca las otras opciones
    del mismo miembro (exclusivo por miembro).
    """
    cot_plan_id = body.get('cotizacion_plan_id') or body.get('plan_cotizado_id')
    if not cot_plan_id:
        return _err('cotizacion_plan_id es requerido.')
    try:
        cp = (CotizacionPlanAM.objects
              .select_related('cotizacion', 'asegurado')
              .get(pk=int(cot_plan_id),
                   cotizacion__empresa=request.empresa,
                   status=True))
    except (CotizacionPlanAM.DoesNotExist, ValueError, TypeError):
        return _err('Opción de plan no encontrada.', status=404)

    ahora = timezone.now()
    # Desmarcar las otras opciones del MISMO miembro.
    CotizacionPlanAM.objects.filter(
        asegurado_id=cp.asegurado_id, status=True,
    ).exclude(pk=cp.pk).update(seleccionado=False, fecha_seleccion=None)

    cp.seleccionado = True
    cp.fecha_seleccion = ahora
    cp.save(update_fields=['seleccionado', 'fecha_seleccion'])

    # Si todos los miembros del grupo ya eligieron, mover estado a APROBADA.
    cot = cp.cotizacion
    todos_eligieron = not cot.asegurados.exclude(
        planes_cotizados__seleccionado=True,
    ).exists()
    if todos_eligieron and cot.estado == 'BORRADOR':
        cot.estado = 'APROBADA'
        cot.save(update_fields=['estado'])

    return _ok({
        'cotizacion_id':      cot.pk,
        'cotizacion_plan_id': cp.pk,
        'asegurado_id':       cp.asegurado_id,
        'todos_eligieron':    todos_eligieron,
        'estado':             cot.estado,
        'total_mensual_seleccionado': float(cot.total_mensual_seleccionado),
    })


def _pk_firmado(token):
    """El id que viaja firmado con `|encrypt_id`, o None.

    Estricto a propósito: no acepta un número en claro. Con `?id=<pk>` cualquiera podía
    recorrer los números y bajar cotizaciones ajenas, con nombre, cédula y teléfono.
    """
    ok, valor = get_decrypt(token or '')
    if not ok:
        return None
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _pdf_inline(request):
    """PDF master del grupo — ?action=pdf&id=<cotizacion_pk firmado con |encrypt_id>"""
    pk = _pk_firmado(request.GET.get('id'))
    if not pk:
        return HttpResponseForbidden('Enlace inválido.')
    cotizacion = get_object_or_404(
        CotizacionAM.objects.prefetch_related(
            'asegurados__planes_cotizados__aseguradora',
            'asegurados__planes_cotizados__plan__coberturas',
            'asegurados__planes_cotizados__plan_dental__procedimientos',
        ),
        pk=pk, empresa=request.empresa,
    )
    try:
        pdf_bytes = generar_pdf_bytes(request, cotizacion)
    except Exception as ex:
        logger.exception('cotimedica _pdf_inline pk=%s', pk)
        return JsonResponse({'ok': False, 'error': 'No se pudo generar el PDF.'}, status=500)
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = (
        f'inline; filename="{cotizacion.numero_cotizacion}.pdf"'
    )
    return response


def _pdf_plan_inline(request):
    """PDF individual de un plan cotizado — ?action=pdf-plan&id=<cot_plan_pk firmado>"""
    pk = _pk_firmado(request.GET.get('id'))
    if not pk:
        return HttpResponseForbidden('Enlace inválido.')
    cp = get_object_or_404(
        CotizacionPlanAM.objects.select_related(
            'cotizacion', 'asegurado', 'aseguradora',
            'plan', 'plan_dental',
        ).prefetch_related(
            'plan__coberturas', 'plan_dental__procedimientos',
        ),
        pk=pk, cotizacion__empresa=request.empresa, status=True,
    )
    try:
        pdf_bytes = generar_pdf_plan_bytes(request, cp)
    except Exception as ex:
        logger.exception('cotimedica _pdf_plan_inline pk=%s', pk)
        return JsonResponse({'ok': False, 'error': 'No se pudo generar el PDF.'}, status=500)
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    # Nombre identificable: AM-XXX-<rol>-<plan-codigo>.pdf
    rol = (cp.asegurado.parentesco or 'TITULAR').lower()
    if cp.asegurado.parentesco != 'TITULAR' and cp.asegurado.indice_miembro:
        rol = f'{rol}{cp.asegurado.indice_miembro}'
    filename = (f'{cp.cotizacion.numero_cotizacion}-{rol}-'
                f'{cp.plan.codigo}.pdf').lower()
    response['Content-Disposition'] = f'inline; filename="{filename}"'
    return response
