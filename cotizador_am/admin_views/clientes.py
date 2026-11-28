"""Mantenimiento de clientes — las personas que cotizan y emiten.

El cliente NO es un `Usuario` del sistema: no tiene login ni módulos. Es la
tabla `cotizador_am.Cliente`, global, y de qué bróker entró lo sella
`tenant_origen` (`ModeloBase`) al crearlo — el mismo papel que el `entorno` de
`mantenimiento.Clientes` en mgaseguros.

ALCANCE: el de `core/funciones_entorno.py`, igual que cotizaciones y emisiones.
El superusuario ve todos los clientes, con el filtro y la columna de entorno; el
resto ve solo los que entraron por su bróker (`tenant_origen`).

GET  sin action        → listado
GET  action=add        → JSON con el HTML del form (modal)
GET  action=change&id  → JSON con el form precargado
GET  action=ficha&id   → JSON con la ficha (cotizaciones y emisiones del cliente)
POST action=add        → alta
POST action=change     → edición
POST action=delete     → baja lógica (status=False)
"""
import sys
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Max, Q
from django.http import JsonResponse
from django.shortcuts import render
from django.template.loader import get_template

from core.custom_models import FormError
from core.funciones import addData, paginador, secure_module
from core.funciones_adicionales import salva_logs
from core.funciones_entorno import filtrar_por_entorno, visibles
from cotizador_am.admin_views._helpers import safe_view_json
from cotizador_am.forms import ClienteForm
from cotizador_am.models import Cliente, CotizacionAM, EmisionAM


def clientes_visibles(request):
    """Los clientes que este request puede ver.

    Sin ser superusuario, el corte es `tenant_origen`: el bróker ve a quienes
    entraron por su portal. Los clientes viejos sin origen sellado (cargados
    antes de que existiera la columna) solo los ve el administrador de la
    plataforma; asignarlos a un bróker por adivinanza sería peor.
    """
    return visibles(request, Cliente)


@login_required
@secure_module
@safe_view_json
def clientes_admin_view(request):
    data = {
        'titulo': 'Clientes',
        'modulo': 'Cotimédica',
        'ruta': request.path,
        'fecha': str(date.today()),
    }
    addData(request, data)

    if request.method == 'POST':
        action = request.POST['action']
        try:
            if action == 'add':
                form = ClienteForm(request.POST, request=request)
                if not form.is_valid():
                    raise FormError(form)
                cliente = form.save(commit=False)
                cliente.save(request=request)
                messages.success(request, 'Cliente creado.')
                return JsonResponse({'error': False, 'reload': True})

            elif action == 'change':
                cliente = clientes_visibles(request).get(pk=int(request.POST['pk']))
                form = ClienteForm(request.POST, instance=cliente, request=request)
                if not form.is_valid():
                    raise FormError(form)
                cliente = form.save(commit=False)
                cliente.save(request=request)
                messages.success(request, 'Cliente actualizado.')
                return JsonResponse({'error': False, 'reload': True})

            elif action == 'delete':
                cliente = clientes_visibles(request).get(pk=int(request.POST['id']))
                # Baja lógica: las cotizaciones y emisiones apuntan acá con PROTECT,
                # así que borrar de verdad rompería el histórico.
                cliente.status = False
                cliente.save(request=request)
                messages.success(request, 'Cliente dado de baja.')
                return JsonResponse({'error': False, 'reload': True})

            return JsonResponse({'error': True, 'message': 'Acción no reconocida.'})
        except FormError as ex:
            return JsonResponse(ex.dict_error, safe=False)
        except Cliente.DoesNotExist:
            return JsonResponse({'error': True, 'message': 'Ese cliente no está en tu entorno.'})
        except Exception as ex:
            salva_logs(request, __file__, request.method, action, type(ex).__name__,
                       'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
            return JsonResponse({'error': True, 'message': str(ex)})

    elif request.method == 'GET':
        if 'action' in request.GET:
            action = request.GET['action']
            try:
                if action == 'add':
                    data['form'] = ClienteForm(request=request)
                    data['action'] = 'add'
                    return JsonResponse({
                        'result': True,
                        'data': get_template('cotizador_am/admin/form_cliente.html').render(data),
                    })

                elif action == 'change':
                    cliente = clientes_visibles(request).get(pk=int(request.GET['id']))
                    data['form'] = ClienteForm(instance=cliente, request=request)
                    data['filtro'] = cliente
                    data['action'] = 'change'
                    return JsonResponse({
                        'result': True,
                        'data': get_template('cotizador_am/admin/form_cliente.html').render(data),
                    })

                elif action == 'ficha':
                    cliente = clientes_visibles(request).get(pk=int(request.GET['id']))
                    data['cliente'] = cliente
                    cotizaciones = list(
                        visibles(request, CotizacionAM).filter(cliente=cliente)
                        .select_related('empresa')
                        .prefetch_related('planes_cotizados',
                                          'asegurados__planes_cotizados__aseguradora',
                                          'asegurados__planes_cotizados__plan',
                                          'asegurados__planes_cotizados__plan_dental')
                        .order_by('-pk')[:20])
                    for c in cotizaciones:
                        elegidos = [cp for cp in c.planes_cotizados.all() if cp.status and cp.seleccionado]
                        c.plan_comun = c.plan_grupo_comun()
                        c.mezclado = bool(elegidos) and c.plan_comun is None
                        c.mensual = sum(cp.prima_mensual or 0 for cp in elegidos) if elegidos else None
                    data['cotizaciones'] = cotizaciones
                    data['emisiones'] = (
                        visibles(request, EmisionAM).filter(cliente=cliente)
                        .select_related('aseguradora', 'plan')
                        .order_by('-pk')[:20])
                    return JsonResponse({
                        'result': True,
                        'data': get_template('cotizador_am/admin/ficha_cliente.html').render(data),
                    })

                return JsonResponse({'result': False, 'mensaje': 'Acción no reconocida.'})
            except Cliente.DoesNotExist:
                return JsonResponse({'result': False, 'mensaje': 'Ese cliente no está en tu entorno.'})
            except Exception as ex:
                salva_logs(request, __file__, request.method, action, type(ex).__name__,
                           'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
                return JsonResponse({'result': False, 'mensaje': str(ex)})

        filtros = Q(status=True)
        url_vars = ''

        criterio = (request.GET.get('criterio') or '').strip()
        if criterio:
            filtros &= (Q(documento__icontains=criterio) |
                        Q(nombres__icontains=criterio) |
                        Q(apellidos__icontains=criterio) |
                        Q(email__icontains=criterio) |
                        Q(telefono__icontains=criterio))
            data['criterio'] = criterio
            url_vars += '&criterio=' + criterio

        base = clientes_visibles(request)
        filtrado, url_vars = filtrar_por_entorno(request, base, data, url_vars)
        listado = (filtrado.filter(filtros)
                   .select_related('ciudad', 'tenant_origen')
                   .annotate(
                       cotizaciones_cnt=Count('cotizaciones_am', distinct=True),
                       emisiones_cnt=Count('emisiones_am', distinct=True),
                       ultima_cotizacion=Max('cotizaciones_am__fecha_registro'))
                   .order_by('apellidos', 'nombres', 'pk'))

        vigentes = base.filter(status=True)
        hoy = date.today()
        data['kpis'] = {
            'total': vigentes.count(),
            'con_cotizacion': vigentes.filter(cotizaciones_am__isnull=False).distinct().count(),
            'con_emision': vigentes.filter(emisiones_am__isnull=False).distinct().count(),
            'del_mes': vigentes.filter(fecha_registro__year=hoy.year,
                                       fecha_registro__month=hoy.month).count(),
        }

        data['list_count'] = listado.count()
        data['url_vars'] = url_vars
        paginador(request, listado, 25, data)
        return render(request, 'cotizador_am/admin/clientes.html', data)
