"""Emisión en línea AM (Vida Buena) — la hace el cliente, en el dominio de su asesor.

Montada en ``/cotizar/emitir/?id=<token>&cp=<pk>``. Es el único camino de emisión:
el formulario del back-office se eliminó. Las funciones de negocio
—``_secciones_desde_post``, ``_files_desde_request``, ``responder_proxy_catalogo``
y ``emitir_vida_buena``— viven en ``funciones_emision.py``.

  * se sirve dentro del cotizador cliente (base de la landing, sin login),
  * el botón «Emitir» vive por producto en ``/cotizar/cotienviada/``,
  * el formulario muestra SOLO los campos obligatorios (doc VidaSana),
  * cada emisión es individual: el asegurado es el miembro dueño de esa card,
    sin dependientes.

URL:  /cotizar/emitir/?id=<token>&cp=<cotizacion_plan_pk>

    token = mismo enlace firmado de la cotización ({'pk': <cotizacion_pk>}); la
    emisión queda acotada a la cotización de ese enlace: el cliente solo puede
    emitir planes que pertenecen a SU cotización y a una aseguradora en modo API.

GET  ?action=disease|banks|plans|consulta_cedula  → proxies Select2 (compartidos).
GET  (render)                                     → form de emisión precargado.
POST                                              → emite contra la aseguradora.
"""
import logging
from datetime import date
from decimal import Decimal

from django.http import JsonResponse
from django.shortcuts import render

from core.funciones import addData, get_decrypt
from cotizador_am.funciones_cotizador_am import cotimedica_habilitado_required, motivo_no_emitible
from cotizador_am.funciones_presentacion import miembros_ordenados
from cotizador_am.models import CotizacionPlanAM
from cotizador_am.funciones_emision import (
    _files_desde_request,
    _secciones_desde_post,
    responder_proxy_catalogo,
)

logger = logging.getLogger('django.request')

PAGO_LEGIBLE = {
    'CREDIT_CARD': 'Tarjeta de crédito',
    'DEBIT_CARD': 'Tarjeta de débito',
    'BANK_ACCOUNT': 'Débito bancario',
    'CASH': 'Efectivo',
    'MONTHLY': 'Mensual',
    'QUARTERLY': 'Trimestral',
    'SEMESTRAL': 'Semestral',
    'SEMIANNUAL': 'Semestral',
    'ANNUAL': 'Anual',
    'YEARLY': 'Anual',
}


def _err(msg, status=400):
    return JsonResponse({'ok': False, 'error': msg}, status=status)


def _resolver_plan(request, token, cp_pk):
    """Resuelve el ``CotizacionPlanAM`` a emitir desde el enlace firmado + cp.

    Devuelve ``(cp, error_msg)``. La emisión queda acotada a la cotización del
    token y a aseguradoras en modo API (hoy: Vida Buena).
    """
    ok_dec, payload = get_decrypt(token or '')
    if not ok_dec or not isinstance(payload, dict):
        return None, 'Enlace inválido o expirado.'
    cot_pk = payload.get('pk') or (payload.get('pks') or [None])[0]
    try:
        cot_pk = int(cot_pk)
        cp_pk = int(cp_pk)
    except (TypeError, ValueError):
        return None, 'Enlace inválido.'

    cp = (CotizacionPlanAM.objects
          .select_related('cotizacion', 'cotizacion__cliente', 'cotizacion__cliente__ciudad',
                          'asegurado', 'aseguradora', 'plan', 'plan_dental')
          .filter(pk=cp_pk, cotizacion_id=cot_pk,
                  cotizacion__empresa=request.empresa, status=True)
          .first())
    if not cp:
        return None, 'No se encontró el plan a emitir para esta cotización.'
    if not (cp.aseguradora and cp.aseguradora.modo_cotizacion == 'API'):
        return None, 'Este plan no se emite en línea (la aseguradora no está en modo API).'
    motivo = motivo_no_emitible(cp.cotizacion)
    if motivo:
        return None, motivo
    return cp, None


def _presentacion_plan(cp):
    """Lo que se emite, como se lee en el paso 3: plan, dental, personas y total.

    La prima de cada persona es la del MISMO producto (plan + dental) que se emite. Si el
    grupo eligió ese producto completo, el total es el de la cotización. Si a alguien le
    falta precio para ese producto, no se inventa un total: se muestra la prima de la
    persona asegurada.
    """
    cot = cp.cotizacion
    personas = []
    total = Decimal('0')
    completo = True
    for a in miembros_ordenados(cot):
        if a.pk == cp.asegurado_id:
            prima = cp.prima_mensual
            cp.asegurado.etiqueta = a.etiqueta
        else:
            igual = next((x for x in a.planes_cotizados.all()
                          if x.status and x.plan_id == cp.plan_id
                          and x.plan_dental_id == cp.plan_dental_id), None)
            prima = igual.prima_mensual if igual else None
        a.prima_producto = prima
        if prima is None:
            completo = False
        else:
            total += prima
        personas.append(a)
    if completo and cot.plan_grupo_comun():
        total = cot.total_mensual_seleccionado
    return {
        'plan': cp.plan,
        'plan_dental': cp.plan_dental,
        'personas': personas,
        'cantidad': len(personas),
        'es_grupo': len(personas) > 1,
        'total_completo': completo,
        'total_mensual': total if completo else cp.prima_mensual,
    }


def _preview_context(emision, cp):
    """Contexto del preview de emisión.

    NO devuelve el payload ni la respuesta cruda de la aseguradora: esta
    pantalla es del cliente (pública, sin login) y ahí el JSON no significa
    nada. Los identificadores que devuelve la API (issuance_id, quote_id,
    policy_id, policy_number, status) ya están persistidos en la EmisionAM y se
    muestran con etiquetas legibles; el JSON completo sigue disponible para el
    back-office en Cotimédica → Trazabilidad de emisiones.
    """
    pago = [('Forma de pago', PAGO_LEGIBLE.get(emision.payment_type, emision.payment_type)),
            ('Frecuencia de pago', PAGO_LEGIBLE.get(emision.payment_period, emision.payment_period))]
    if emision.payment_method:
        pago.append(('Medio de pago', PAGO_LEGIBLE.get(emision.payment_method, emision.payment_method)))
    return {
        'emision': emision,
        'pago': [(etiqueta, valor) for etiqueta, valor in pago if valor],
        'presentacion': _presentacion_plan(emision.plan_cotizado or cp),
    }


@cotimedica_habilitado_required
def emitir_cliente_view(request):
    data = {
        'titulo': 'Emitir en línea',
        'modulo': 'Cotizador',
        'ruta': request.path,
        'fecha': str(date.today()),
    }
    addData(request, data)
    empresa = getattr(request, 'empresa', None)

    # ── Proxies de catálogo (Select2 en vivo) — mismos que el back-office ──────
    proxy = responder_proxy_catalogo(request, empresa)
    if proxy is not None:
        return proxy

    # ── POST: emitir ──────────────────────────────────────────────────────────
    if request.method == 'POST':
        from cotizador_am.vidabuena.urls_de_api import credenciales_listas
        cp, err = _resolver_plan(request, request.POST.get('id'), request.POST.get('cp'))
        if err:
            return _err(err, status=404)
        # No re-emitir: si ya hay una emisión vigente (creada/pendiente), cortar.
        ya = cp.cotizacion.emision_vigente()
        if ya:
            return _err('Esta cotización ya fue emitida (estado {}{}). Recargue la '
                        'página para ver el detalle.'.format(
                            ya.get_estado_display(),
                            ' · póliza ' + ya.policy_number if ya.policy_number else ''),
                        status=409)
        if not credenciales_listas(empresa):
            return _err('La emisión en línea no está disponible en este momento. '
                        'Su asesor completará la emisión por usted.')

        secciones = _secciones_desde_post(request.POST)
        # El plan SIEMPRE es el de la card (no se confía en el POST): evita que se
        # emita un plan distinto al del enlace.
        secciones['plan']['plan_id'] = (cp.plan.plan_id_vidabuena or '').strip()
        if not secciones['plan']['plan_id']:
            return _err('Este plan aún no está mapeado con la aseguradora. '
                        'Su asesor completará la emisión por usted.')
        # Los dependientes (si la cotización los trae) viajan tal como los editó el
        # cliente en el segmento de dependientes (arrays dep_*[] → _secciones_desde_post).
        files = _files_desde_request(request)

        from cotizador_am.vidabuena.servicio_emision import emitir_vida_buena
        try:
            emision = emitir_vida_buena(
                empresa=empresa, secciones=secciones, files=files,
                aseguradora=cp.aseguradora, cotizacion=cp.cotizacion,
                plan_cotizado=cp, plan=cp.plan, request=request)
        except Exception:
            # El detalle queda en errors.log y en las trazas: esta pantalla es
            # pública y sin login, así que al cliente no le sale la excepción.
            logger.exception('emitir_cliente_view POST')
            return _err('No se pudo emitir en este momento. Su asesor completará '
                        'la emisión por usted.', status=500)
        if not emision.con_error:
                from cotizador_am.correo_emision import enviar_correo_emision
                enviar_correo_emision(request, emision, cp, token=request.POST.get('id') or '')

        return JsonResponse({
            'ok': not emision.con_error,
            'emision_id': emision.pk,
            'estado': emision.estado,
            'policy_number': emision.policy_number,
            'issuance_id': emision.issuance_id,
            'mensaje': ('Emisión creada: {}'.format(emision.policy_number)
                        if not emision.con_error else emision.mensaje_error),
        })

    # ── GET: render del form ──────────────────────────────────────────────────
    cp, err = _resolver_plan(request, request.GET.get('id'), request.GET.get('cp'))
    if err:
        data['error'] = err
        return render(request, 'cotizador_am/emitir_cliente.html', data)

    # Si esta cotización YA fue emitida (creada/pendiente), mostrar el PREVIEW
    # con lo que se emitió y la respuesta de la aseguradora, no el formulario.
    ya = cp.cotizacion.emision_vigente()
    if ya:
        data.update({'cp': cp, 'cotizacion': cp.cotizacion, 'miembro': cp.asegurado})
        data.update(_preview_context(ya, cp))
        return render(request, 'cotizador_am/emitir_preview.html', data)

    cot = cp.cotizacion
    cli = cot.cliente
    miembro = cp.asegurado

    # Contratante = cliente de la cabecera (fallback al miembro de la card).
    pre_c = {
        'identificacion': (cli.documento if cli else '') or (miembro.cedula if miembro else ''),
        'nombres': (cli.nombres if cli else '') or (miembro.nombres if miembro else ''),
        'apellidos': (cli.apellidos if cli else '') or (miembro.apellidos if miembro else ''),
        'gender': (cli.sexo if cli else '') or (miembro.sexo if miembro else ''),
        # El estado civil no se guarda en el cliente: lo elige en el formulario.
        'civil': '',
        'birthdate': (cli.fecha_nacimiento.strftime('%Y-%m-%d') if cli and cli.fecha_nacimiento
                      else (miembro.fecha_nacimiento.strftime('%Y-%m-%d')
                            if miembro and miembro.fecha_nacimiento else '')),
        'email': (cli.email if cli else '') or '',
        'telefono': (cli.telefono if cli else '') or '',
        'direccion': (cli.direccion if cli else '') or '',
        'ciudad': (cli.ciudad.nombre if cli and cli.ciudad else ''),
        'sector': (cli.sector if cli else ''),
    }
    # Asegurado = miembro dueño de la card (persona cubierta).
    pre_i = {
        'identificacion': miembro.cedula if miembro else '',
        'nombres': miembro.nombres if miembro else '',
        'apellidos': miembro.apellidos if miembro else '',
        'gender': miembro.sexo if miembro else '',
        'birthdate': (miembro.fecha_nacimiento.strftime('%Y-%m-%d')
                      if miembro and miembro.fecha_nacimiento else ''),
    }

    # Plan dental FIJO del producto elegido (no editable): mapea el código local
    # (BASICO/PLUS) al código de la API Vida Buena (B/P).
    dental_cod = (cp.plan_dental.codigo or '').upper() if cp.plan_dental else ''
    dental_code = 'P' if 'PLUS' in dental_cod else 'B'

    # Dependientes: los DEMÁS miembros de la cotización (distintos al asegurado de
    # esta card). Si existen, la pantalla muestra el segmento para agregar/editar.
    presentacion = _presentacion_plan(cp)
    dependientes = [a for a in presentacion['personas'] if a.pk != miembro.pk]

    from cotizador_am.vidabuena.urls_de_api import credenciales_listas
    data.update({
        'token': request.GET.get('id') or '',
        'cp': cp,
        'cotizacion': cot,
        'miembro': miembro,
        'pre_c': pre_c,
        'pre_i': pre_i,
        'dependientes': dependientes,
        'presentacion': presentacion,
        'asegurado_es_titular': bool(miembro and miembro.parentesco == 'TITULAR'),
        'plan_id_api': (cp.plan.plan_id_vidabuena or '').strip(),
        'dental_code': dental_code,
        'credenciales_listas': credenciales_listas(empresa),
    })

    # Último paso del flujo: acá aparecen las dudas que frenan la emisión
    # (preexistencias, carencias, qué documento subir). La etapa es `enviada`
    # porque ya hay una cotización real detrás del token; lo que distingue esta
    # ventana de la del correo es el ORIGEN.
    from ia.am.pantallas import EMISION, contexto_widget_am
    data.update(contexto_widget_am(request, data['token'], EMISION))
    data['ia_am_cp'] = cp.pk

    return render(request, 'cotizador_am/emitir_cliente.html', data)
