"""Trazabilidad de la API de asistencia médica (Vida Buena) — back-office.

Espejo de ``cotizacion/view_trazabilidadapis.py`` pero para AM: lista las
llamadas ``EmisionApiRequestAM`` por empresa/emisión/cotización, con detalle
request↔response, credenciales efectivas por empresa y prueba de login en vivo.

Montada bajo ``/cotimedica/admin/trazabilidad/`` (ver admin_urls.py).
"""
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.template.loader import get_template

from core.funciones import addData, paginador, obtener_permisos_usuario, solo_superuser
from cotizador_am.models import EmisionApiRequestAM, EmisionAM
from seguridad.models import Empresa


def _es_staff(request):
    return request.user.is_superuser or request.user.is_staff


def _mask(valor):
    v = str(valor or '')
    if not v:
        return '(no configurado)'
    if len(v) <= 8:
        return '••••••'
    return v[:4] + '••••••' + v[-4:]


def _empresa_para_credenciales(request):
    """Tenant sobre el que se muestran/validan credenciales: el filtrado (staff)
    o el propio del request."""
    if _es_staff(request):
        tid = request.GET.get('empresa') or ''
        if tid:
            t = Empresa.objects.filter(pk=tid).first()
            if t:
                return t
    return getattr(request, 'empresa', None)


def _config_credenciales_vida_buena(request):
    """Credenciales efectivas de Vida Buena para el empresa (host/token con origen)."""
    from cotizador_am.vidabuena import urls_de_api as u
    from seguridad.funciones_credenciales_api import get_credencial, origen_credencial
    empresa = _empresa_para_credenciales(request)
    host = get_credencial('VIDA_BUENA_AM.Host', None, empresa=empresa)
    token = get_credencial('VIDA_BUENA_AM.Token', None, empresa=empresa)
    return {
        'empresa': empresa,
        'items': [
            {'clave': 'VIDA_BUENA_AM.Host', 'valor': host or '(no configurado)',
             'origen': origen_credencial('VIDA_BUENA_AM.Host', empresa), 'secreto': False},
            {'clave': 'VIDA_BUENA_AM.Token (global)', 'valor': _mask(token),
             'origen': origen_credencial('VIDA_BUENA_AM.Token', empresa), 'secreto': True},
        ],
        'endpoints': [
            {'nombre': 'Planes', 'url': u.url_planes(empresa)},
            {'nombre': 'Enfermedades (CIE10)', 'url': u.url_enfermedades(empresa)},
            {'nombre': 'Bancos', 'url': u.url_bancos(empresa)},
            {'nombre': 'Crear emisión', 'url': u.url_emision(empresa)},
        ],
        'listo': bool(host and token),
    }


@login_required
@solo_superuser
def trazabilidad_am_view(request):
    data = {
        'titulo': 'Trazabilidad',
        'descripcion': 'Historial de llamadas a las APIs de aseguradoras: request, respuesta y credenciales.',
        'modulo': 'Cotizador AM',
        'ruta': request.path,
        'fecha': str(date.today()),
        'user': request.user,
        'entornos': Empresa.objects.filter(activa=True, status=True).order_by('nombre'),
    }
    addData(request, data)
    data.update(obtener_permisos_usuario(request))

    # ── Acciones AJAX ────────────────────────────────────────────────────────
    if request.method == 'GET' and 'action' in request.GET:
        action = request.GET['action']

        if action == 'detalle':
            try:
                reg = EmisionApiRequestAM.objects.select_related('emision', 'empresa').get(
                    pk=int(request.GET['id']))
                if not request.user.is_superuser and reg.empresa_id != (request.empresa and request.empresa.id):
                    return JsonResponse({'result': False, 'mensaje': 'Sin permisos'})
                data['reg'] = reg
                template = get_template('cotizador_am/admin/trazabilidad_detalle.html')
                return JsonResponse({'result': True, 'data': template.render(data)})
            except Exception:
                return JsonResponse({'result': False, 'mensaje': 'Inténtelo más tarde'})

        if action == 'emision':
            try:
                em = EmisionAM.objects.select_related('aseguradora', 'plan', 'cotizacion').get(
                    pk=int(request.GET['id']))
                if not request.user.is_superuser and em.empresa_id != (request.empresa and request.empresa.id):
                    return JsonResponse({'result': False, 'mensaje': 'Sin permisos'})
                data['em'] = em
                data['trazas'] = em.trazas.all().order_by('-pk')
                template = get_template('cotizador_am/admin/trazabilidad_emision.html')
                return JsonResponse({'result': True, 'data': template.render(data)})
            except Exception:
                return JsonResponse({'result': False, 'mensaje': 'Inténtelo más tarde'})

        if action == 'validar_login_api':
            if not _es_staff(request):
                return JsonResponse({'result': False, 'mensaje': 'Sin permisos'})
            from seguridad.funciones_credenciales_api import validar_login_api
            return JsonResponse(validar_login_api('VIDA_BUENA_AM',
                                                  empresa=_empresa_para_credenciales(request)))

    # ── Listado ──────────────────────────────────────────────────────────────
    try:
        filtros = Q()
        url_vars = ''

        if _es_staff(request):
            empresa_id = request.GET.get('empresa', '')
            if empresa_id:
                filtros &= Q(empresa_id=empresa_id)
                data['busc_empresa'] = empresa_id
                url_vars += '&empresa=' + empresa_id
                data['empresa_obj'] = Empresa.objects.filter(pk=empresa_id).first()
        elif getattr(request, 'empresa', None):
            filtros &= Q(empresa_id=request.empresa.id)

        criterio = request.GET.get('criterio', '')
        if criterio:
            filtros &= (Q(url__icontains=criterio) | Q(accion__icontains=criterio) |
                        Q(respuesta__icontains=criterio))
            data['criterio'] = criterio
            url_vars += '&criterio=' + criterio

        cotizacion_id = request.GET.get('cotizacion', '')
        if cotizacion_id:
            filtros &= Q(cotizacion_am_id=cotizacion_id)
            data['cotizacion_id'] = cotizacion_id
            url_vars += '&cotizacion=' + cotizacion_id
            # Emisiones de esa cotización, para ofrecer el detalle desde la
            # cabecera: el botón de la columna "Emisión" es un "#26" que se lee
            # como un id y no como una acción, y el detalle quedaba escondido.
            data['emisiones_cotizacion'] = list(
                EmisionAM.objects.filter(cotizacion_id=cotizacion_id)
                .select_related('aseguradora').order_by('-pk')
            )

        estado = request.GET.get('estado', '')
        if estado == 'error':
            filtros &= Q(con_error=True)
            data['busc_estado'] = estado
            url_vars += '&estado=error'
        elif estado == 'ok':
            filtros &= Q(con_error=False)
            data['busc_estado'] = estado
            url_vars += '&estado=ok'

        desde = request.GET.get('desde', '')
        if desde:
            filtros &= Q(fecha_registro__gte=desde)
            data['desde'] = desde
            url_vars += '&desde=' + desde

        hasta = request.GET.get('hasta', '')
        if hasta:
            filtros &= Q(fecha_registro__lte=hasta)
            data['hasta'] = hasta
            url_vars += '&hasta=' + hasta

        listado = EmisionApiRequestAM.objects.filter(filtros).select_related('empresa', 'emision').order_by('-id')

        # Resumen de las tarjetas de arriba. Se calcula sobre el listado YA FILTRADO
        # (antes de paginar), asi los numeros acompañan al filtro y no al total de la
        # tabla. Una sola consulta agregada, no una por tarjeta.
        from django.db.models import Count, Max, Q as _Q
        resumen = listado.aggregate(
            total=Count('id'),
            ok=Count('id', filter=_Q(con_error=False)),
            con_error=Count('id', filter=_Q(con_error=True)),
            ultima=Max('fecha_registro'),
        )
        resumen['pct_ok'] = round(resumen['ok'] * 100.0 / resumen['total'], 1) if resumen['total'] else 0
        data['resumen'] = resumen

        paginador(request, listado, 30, data, url_vars)
        data['list_count'] = data['paging']['total']
        # Credenciales del empresa en foco, para la tarjeta superior.
        data['cred'] = _config_credenciales_vida_buena(request)
        return render(request, 'cotizador_am/admin/trazabilidad.html', data)
    except Exception as ex:
        messages.error(request, 'Error al ver la trazabilidad AM: {}'.format(ex))
        return redirect('/panel/')
