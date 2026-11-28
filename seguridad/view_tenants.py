import sys
from datetime import date, datetime, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Max, Q
from django.http import JsonResponse
from django.shortcuts import render
from django.template.loader import get_template

from core.custom_models import FormError
from core.funciones import (addData, log, paginador, redirectAfterPostGet,
                            secure_module, solo_administrador)
from core.funciones_adicionales import salva_logs

from .forms import EmpresaForm
from .models import Empresa, VisitaEmpresa

# Ventanas de uso que ofrece el filtro, en días.
DIAS_USO = (7, 30, 90)
DIAS_USO_POR_DEFECTO = 30


@login_required
@secure_module
@solo_administrador
def tenantsView(request):
    data = {
        'titulo': 'Tenants',
        'descripcion': 'El portal de cada bróker: su dominio, su marca, su uso y el '
                       'estado de su integración con las aseguradoras.',
        'modulo': 'Seguridad',
        'ruta': request.path,
    }
    addData(request, data)

    if request.method == 'POST':
        res_json = []
        action = request.POST['action']
        try:
            from autenticacion.funciones_empresa_usuario import (
                preparar_empresa_en_background, reparar_tenant)

            if action == 'add':
                form = EmpresaForm(request.POST, request.FILES, request=request)
                if not form.is_valid():
                    raise FormError(form)
                form.save()
                log('Registró el tenant {}'.format(form.instance), request, 'add',
                    obj=form.instance.id)
                # Habilitar aseguradoras y avisar puede tardar: va a un hilo.
                preparar_empresa_en_background(form.instance, aviso_a=request.user)
                messages.success(request, 'Tenant registrado. Se está preparando '
                                          'en segundo plano.')
                return JsonResponse([{'error': False, 'to': redirectAfterPostGet(request)}],
                                    safe=False)

            if action == 'change':
                empresa = Empresa.objects.get(pk=int(request.POST['pk']), status=True)
                form = EmpresaForm(request.POST, request.FILES, instance=empresa,
                                   request=request)
                if not form.is_valid():
                    raise FormError(form)
                form.save()
                log('Editó el tenant {}'.format(empresa), request, 'change', obj=empresa.id)
                messages.success(request, 'Tenant modificado.')
                return JsonResponse([{'error': False, 'to': redirectAfterPostGet(request)}],
                                    safe=False)

            empresa = Empresa.objects.get(pk=int(request.POST['id']), status=True)

            if action == 'delete':
                from cotizador_am.models import CotizacionAM
                if empresa.es_principal:
                    raise ValueError('No se puede eliminar el tenant por defecto. '
                                     'Marque otro como predeterminado primero.')
                if CotizacionAM.todos.filter(empresa=empresa).exists():
                    empresa.activa = False
                    empresa.save(request)
                    log('Desactivó el tenant {}'.format(empresa), request, 'change',
                        obj=empresa.id)
                    messages.success(request, 'Tenant desactivado: tiene cotizaciones '
                                              'y su historial se conserva.')
                else:
                    empresa.status = False
                    empresa.activa = False
                    empresa.save(request)
                    log('Eliminó el tenant {}'.format(empresa), request, 'del', obj=empresa.id)
                    messages.success(request, 'Tenant eliminado.')
                res_json = {'error': False}

            elif action == 'marcar_principal':
                Empresa.objects.exclude(pk=empresa.pk).update(es_principal=False)
                empresa.es_principal = True
                empresa.activa = True
                empresa.save(request)
                log('Marcó {} como tenant por defecto'.format(empresa), request, 'change',
                    obj=empresa.id)
                messages.success(request, '{} es ahora el tenant por defecto.'.format(empresa))
                res_json = {'error': False}

            elif action == 'ia':
                from ia.models import ConfiguracionIAEmpresa, CredencialIA

                config = ConfiguracionIAEmpresa.todos.filter(
                    empresa=empresa, status=True).first()
                if config is None:
                    if CredencialIA.chatbot_global() is None:
                        raise ValueError(
                            'No hay una llave global del chatbot activa y completa. Cárguela en '
                            'ApiKeys IA y elíjala en IA del sistema antes de encender el asistente.')
                    config = ConfiguracionIAEmpresa(empresa=empresa)
                    config.activo = True
                else:
                    config.activo = not config.activo
                if config.activo and not config.credenciales_completas():
                    raise ValueError(
                        'La credencial de este tenant está incompleta: revísela en '
                        'Asistente por empresa.')
                config.save(request)
                log('{} el asistente IA de {}'.format(
                    'Activó' if config.activo else 'Desactivó', empresa.nombre),
                    request, 'change')
                mensaje = 'Asistente IA {} para {}.'.format(
                    'activado' if config.activo else 'desactivado', empresa.nombre)
                messages.success(request, mensaje)
                res_json.append({'error': False, 'ia_activa': config.activo,
                                 'message': mensaje})

            elif action == 'voz':
                from ia.models import ConfiguracionIAEmpresa

                config = ConfiguracionIAEmpresa.todos.filter(
                    empresa=empresa, status=True).first()
                if config is None:
                    raise ValueError('Este tenant todavía no tiene asistente IA: enciéndalo '
                                     'primero y después la voz.')
                config.voz_habilitada = not config.voz_habilitada
                config.save(request)
                log('{} la voz del asistente de {}'.format(
                    'Activó' if config.voz_habilitada else 'Desactivó', empresa.nombre),
                    request, 'change')
                mensaje = 'Voz del asistente {} para {}.'.format(
                    'activada' if config.voz_habilitada else 'desactivada', empresa.nombre)
                messages.success(request, mensaje)
                res_json.append({'error': False, 'voz_activa': config.voz_habilitada,
                                 'message': mensaje})

            elif action == 'reparar':
                if empresa.usuario is None:
                    raise ValueError('Este tenant no tiene un usuario dueño: asígnelo '
                                     'primero desde Empresas.')
                resultado = reparar_tenant(empresa.usuario, request)
                if not resultado['ok']:
                    raise ValueError(resultado['mensaje'])
                log('Reparó el tenant {}'.format(empresa.host), request, 'change')
                messages.success(request, resultado['mensaje'])
                res_json.append({'error': False, 'message': resultado['mensaje']})

            elif action == 'aseguradora':
                from cotizador_am.models import AseguradoraAM, AseguradoraEmpresaAM

                aseguradora = AseguradoraAM.objects.get(pk=int(request.POST['aseguradora']))
                fila = AseguradoraEmpresaAM.todos.filter(
                    empresa=empresa, aseguradora=aseguradora).first()
                if fila is None:
                    fila = AseguradoraEmpresaAM(empresa=empresa, aseguradora=aseguradora,
                                                habilitada=True)
                elif not fila.status:
                    # Estaba eliminada: se revive habilitada, no en el estado que tenia.
                    fila.status, fila.habilitada = True, True
                else:
                    fila.habilitada = not fila.habilitada
                fila.save(request)
                verbo = 'Habilitó' if fila.habilitada else 'Quitó'
                log('{} {} para {}'.format(verbo, aseguradora.nombre, empresa.nombre),
                    request, 'change')
                res_json.append({
                    'error': False, 'habilitada': fila.habilitada,
                    'message': '{} para {}.'.format(
                        '{} habilitada'.format(aseguradora.nombre) if fila.habilitada
                        else '{} ya no se cotiza'.format(aseguradora.nombre),
                        empresa.nombre),
                })

            elif action == 'activar':
                empresa.activa = not empresa.activa
                empresa.save(request)
                log('{} el tenant {}'.format(
                    'Activó' if empresa.activa else 'Desactivó', empresa.host),
                    request, 'change')
                mensaje = 'Tenant {}.'.format(
                    'activado' if empresa.activa else 'desactivado')
                messages.success(request, mensaje)
                res_json.append({'error': False, 'activa': empresa.activa,
                                 'message': mensaje})

        except ValueError as ex:
            res_json = [{'error': True, 'message': str(ex)}]
        except FormError as ex:
            res_json = [ex.dict_error]
        except Exception as ex:
            salva_logs(request, __file__, request.method, action, type(ex).__name__,
                       'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
            res_json = [{'error': True, 'message': 'Intente nuevamente'}]
        return JsonResponse(res_json, safe=False)

    if 'action' in request.GET:
        data['action'] = accion_get = request.GET['action']
        if accion_get == 'add':
            data['form'] = EmpresaForm()
            return JsonResponse({'result': True,
                                 'data': get_template('seguridad/empresa/form.html').render(data)})
        if accion_get == 'change':
            # Un pk inexistente daba 500 en vez de un aviso.
            try:
                data['pk'] = pk = int(request.GET['pk'])
                instancia = Empresa.objects.get(pk=pk, status=True)
            except (Empresa.DoesNotExist, ValueError, KeyError):
                return JsonResponse({'result': False, 'message': 'Registro no encontrado.'},
                                    status=404)
            data['form'] = EmpresaForm(instance=instancia)
            return JsonResponse({'result': True,
                                 'data': get_template('seguridad/empresa/form.html').render(data)})

    filtros, url_vars = Q(status=True), ''

    criterio = request.GET.get('criterio', '').strip()
    if criterio:
        filtros &= (Q(nombre__icontains=criterio) | Q(subdominio__icontains=criterio) |
                    Q(dominio_propio__icontains=criterio) |
                    Q(usuario__first_name__icontains=criterio) |
                    Q(usuario__last_name__icontains=criterio))
        data['criterio'] = criterio
        url_vars += '&criterio=' + criterio

    estado = request.GET.get('estado', '')
    if estado == 'sin_dueno':
        filtros &= Q(usuario__isnull=True)
    elif estado == 'sin_aseguradoras':
        filtros &= ~Q(aseguradoras_am__habilitada=True)
    elif estado == 'inactivos':
        filtros &= Q(activa=False)
    elif estado == 'activos':
        filtros &= Q(activa=True)
    if estado:
        data['estado'] = estado
        url_vars += '&estado=' + estado

    aseguradora = request.GET.get('aseguradora', '')
    if aseguradora.isdigit():
        filtros &= Q(aseguradoras_am__aseguradora_id=int(aseguradora),
                     aseguradoras_am__habilitada=True,
                     aseguradoras_am__status=True)
        data['aseguradora'] = int(aseguradora)
        url_vars += '&aseguradora=' + aseguradora

    dias = request.GET.get('dias', '')
    dias = int(dias) if dias.isdigit() and int(dias) in DIAS_USO else DIAS_USO_POR_DEFECTO
    data['dias'] = dias
    data['dias_opciones'] = DIAS_USO
    if dias != DIAS_USO_POR_DEFECTO:
        url_vars += '&dias={}'.format(dias)
    corte = date.today() - timedelta(days=dias)

    desde = _fecha(request.GET.get('desde', ''))
    hasta = _fecha(request.GET.get('hasta', ''))
    if desde:
        data['desde'] = request.GET['desde']
        url_vars += '&desde=' + request.GET['desde']
    if hasta:
        data['hasta'] = request.GET['hasta']
        url_vars += '&hasta=' + request.GET['hasta']
    if desde or hasta:
        cotizadas = Q(status=True)
        if desde:
            cotizadas &= Q(fecha_registro__gte=desde)
        if hasta:
            cotizadas &= Q(fecha_registro__lt=hasta + timedelta(days=1))
        filtros &= Q(pk__in=_empresas_con_cotizacion(cotizadas))

    uso = request.GET.get('uso', '')
    if uso in ('con', 'sin'):
        activos = _empresas_con_cotizacion(Q(status=True, fecha_registro__gte=corte))
        filtros &= Q(pk__in=activos) if uso == 'con' else ~Q(pk__in=activos)
        data['uso'] = uso
        url_vars += '&uso=' + uso

    listado = Empresa.objects.filter(filtros).select_related('usuario').annotate(
        num_aseguradoras=Count('aseguradoras_am',
                               filter=Q(aseguradoras_am__habilitada=True,
                                        aseguradoras_am__status=True), distinct=True),
        num_emisiones=Count('emisiones_am', filter=Q(emisiones_am__status=True),
                            distinct=True),
        num_errores_api=Count('trazas_api_am', filter=Q(trazas_api_am__con_error=True),
                              distinct=True),
    ).distinct()

    orden = request.GET.get('orden', '')
    if orden not in ('nombre', 'errores', 'cotizaciones', 'visitas', 'ultima'):
        orden = ''
    if orden == 'nombre':
        listado = listado.order_by('nombre')
    elif orden == 'errores':
        listado = listado.order_by('-num_errores_api', 'nombre')
    else:
        listado = listado.order_by('-es_principal', 'nombre')
    if orden:
        data['orden'] = orden
        url_vars += '&orden=' + orden

    data['url_vars'] = url_vars
    data['list_count'] = listado.count()
    # En desarrollo el servidor no atiende en el 80: sin el puerto el enlace no abre.
    # Se toma del Host de la peticion y no de `get_port()`, que devuelve el puerto en
    # el que escucha el proceso: detras de un proxy no es el que ve el navegador.
    puerto = request.get_host().partition(':')[2]
    data['puerto'] = '' if puerto in ('', '80', '443') else ':' + puerto
    data['sin_dueno'] = Empresa.objects.filter(status=True, usuario__isnull=True).count()
    data['sin_logo'] = Empresa.objects.filter(status=True).filter(
        Q(logo='') | Q(logo__isnull=True)).count()
    data['catalogo_aseguradoras'] = _catalogo_aseguradoras()
    data['voz_publicada'] = _voz_publicada()

    paginador(request, listado, 12, data, url_vars)
    data['filas'] = _filas(data.get('listado') or [], corte)

    if orden in ('cotizaciones', 'visitas', 'ultima'):
        # Se ordena sobre la pagina ya armada: cotizaciones y visitas no son columnas
        # de la tabla, se calculan aparte.
        clave = {'cotizaciones': 'cot_total', 'visitas': 'visitas_total',
                 'ultima': 'ultima_cot'}[orden]
        data['filas'].sort(key=lambda f: (f[clave] is not None, f[clave] or 0),
                           reverse=True)

    return render(request, 'seguridad/tenants/listado.html', data)


def _fecha(texto):
    try:
        return datetime.strptime(texto, '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return None


def _empresas_con_cotizacion(condicion):
    from cotizador_am.models import CotizacionAM
    return (CotizacionAM.todos.filter(condicion)
            .values_list('empresa_id', flat=True).distinct())


def _catalogo_aseguradoras():
    from cotizador_am.models import AseguradoraAM
    return list(AseguradoraAM.objects.filter(status=True).order_by('nombre'))


def _filas(empresas, corte):
    """Arma, por tenant, sus aseguradoras y sus números de uso.

    El catálogo de `AseguradoraAM` es global y `AseguradoraEmpresaAM` dice cuál puede
    cotizar cada bróker. Las que el tenant todavía no tiene se muestran apagadas: así
    se habilitan con un clic sin pasar por otra pantalla.

    Cotizaciones y visitas van en consultas agregadas aparte y no como anotaciones:
    sumadas a las de aseguradoras/emisiones/errores multiplicarían las filas del JOIN.
    """
    from cotizador_am.models import AseguradoraEmpresaAM, CotizacionAM

    empresas = list(empresas)
    if not empresas:
        return []

    pks = [e.pk for e in empresas]
    catalogo = _catalogo_aseguradoras()

    habilitadas = {}
    for empresa_id, aseguradora_id, habilitada in AseguradoraEmpresaAM.todos.filter(
            empresa_id__in=pks, status=True).values_list(
            'empresa_id', 'aseguradora_id', 'habilitada'):
        habilitadas[(empresa_id, aseguradora_id)] = habilitada

    cotizaciones = CotizacionAM.todos.filter(empresa_id__in=pks, status=True)
    cot_total = _mapa(cotizaciones.values('empresa_id').annotate(v=Count('id')))
    cot_periodo = _mapa(cotizaciones.filter(fecha_registro__gte=corte)
                        .values('empresa_id').annotate(v=Count('id')))
    ultima = _mapa(cotizaciones.values('empresa_id').annotate(v=Max('fecha_registro')))

    visitas = VisitaEmpresa.objects.filter(empresa_id__in=pks)
    vis_total = _mapa(visitas.values('empresa_id').annotate(v=Count('id')))
    vis_periodo = _mapa(visitas.filter(fecha__gte=corte)
                        .values('empresa_id').annotate(v=Count('id')))

    ia = _estado_ia(pks)

    filas = []
    for empresa in empresas:
        filas.append({
            'empresa': empresa,
            'aseguradoras': [
                {'pk': a.pk, 'nombre': a.nombre, 'producto': a.nombre_producto,
                 'activa': habilitadas.get((empresa.pk, a.pk), False)}
                for a in catalogo
            ],
            'cot_total': cot_total.get(empresa.pk, 0),
            'cot_periodo': cot_periodo.get(empresa.pk, 0),
            'ultima_cot': ultima.get(empresa.pk),
            'visitas_total': vis_total.get(empresa.pk, 0),
            'visitas_periodo': vis_periodo.get(empresa.pk, 0),
            'ia': ia.get(empresa.pk) or {'activa': False, 'credencial': '', 'usd_mes': 0},
        })
    return filas


def _estado_ia(pks):
    """Asistente IA de cada tenant: si esta encendido, con que credencial y cuanto
    lleva gastado este mes. Es lo que decide si el boton flotante aparece en su
    cotizador (`ia.disponibilidad.ia_activa`)."""
    from ia.models import ConfiguracionIAEmpresa

    estado = {}
    for config in ConfiguracionIAEmpresa.todos.filter(
            empresa_id__in=pks, status=True).select_related('credencial'):
        estado[config.empresa_id] = {
            'activa': bool(config.activo and config.credenciales_completas()),
            'encendida': bool(config.activo),
            'credencial': config.credencial_nombre(),
            'usd_mes': config.costo_consumido_mes(),
            'supera': config.supera_limite_mensual(),
            'voz': bool(config.voz_habilitada),
            'configurada': True,
        }
    return estado


def _voz_publicada():
    """Interruptor global del Laboratorio de voz: sin él, ningún bróker muestra el
    botón "Hablar" aunque tenga su voz encendida."""
    try:
        from ia.am.voz.perfil import PERFIL_AM
        return bool(PERFIL_AM.config().activo_cotizador)
    except Exception:
        return False


def _mapa(consulta):
    return {fila['empresa_id']: fila['v'] for fila in consulta}
