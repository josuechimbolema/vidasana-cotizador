import json
import sys
from datetime import date, datetime, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Min, Q, Sum
from django.http import JsonResponse
from django.shortcuts import render
from django.template.loader import get_template

from core.custom_models import FormError
from core.funciones import (addData, log, paginador, redirectAfterPostGet,
                            secure_module, solo_administrador)
from core.funciones_adicionales import salva_logs
from seguridad.models import Empresa

from .funciones.estado_asistente import estado_asistente, voz_global
from .funciones.llaves_globales import (AYUDA_ROLES, AYUDA_USOS, llaves_globales,
                                       roles_de_credenciales)
from .forms import ConfiguracionIAEmpresaForm, CredencialIAForm
from .models import ConfiguracionIAEmpresa, ConsumoIA, ConversacionIA, CredencialIA


@login_required
@secure_module
@solo_administrador
def credencialesIAView(request):
    data = {
        'titulo': 'ApiKeys IA',
        'descripcion': 'Pool central de llaves de los proveedores LLM.',
        'modulo': 'Asistente IA',
        'ruta': request.path,
    }
    addData(request, data)
    model, Formulario = CredencialIA, CredencialIAForm

    if request.method == 'POST':
        res_json = []
        action = request.POST['action']
        try:
            with __import__('django').db.transaction.atomic():
                if action == 'add':
                    form = Formulario(request.POST)
                    if not form.is_valid():
                        raise FormError(form)
                    form.save()
                    log('Registró la credencial IA {}'.format(form.instance), request, 'add')
                    messages.success(request, 'Credencial registrada.')
                    res_json.append({'error': False, 'to': redirectAfterPostGet(request)})

                elif action == 'change':
                    credencial = model.objects.get(pk=int(request.POST['pk']), status=True)
                    form = Formulario(request.POST, instance=credencial)
                    if not form.is_valid():
                        raise FormError(form)
                    form.save()
                    log('Modificó la credencial IA {}'.format(credencial), request, 'change')
                    messages.success(request, 'Credencial actualizada.')
                    res_json.append({'error': False, 'to': redirectAfterPostGet(request)})

                elif action == 'probar':
                    from ia.funciones.pruebas import probar_credencial
                    credencial = model.objects.get(pk=int(request.POST['id']), status=True)
                    resultado = probar_credencial(credencial, request)
                    log('Probó la ApiKey {}: {}'.format(credencial.nombre, resultado['estado']),
                        request, 'change')
                    res_json.append({'error': False, 'prueba': resultado})

                elif action == 'probar_todas':
                    from ia.funciones.pruebas import probar_credencial
                    pruebas = [probar_credencial(c, request)
                               for c in model.objects.filter(status=True).order_by('nombre')]
                    buenas = sum(1 for p in pruebas if p['ok'])
                    log('Probó las {} ApiKeys: {} responden'.format(len(pruebas), buenas),
                        request, 'change')
                    res_json.append({'error': False, 'pruebas': pruebas,
                                     'resumen': '{} de {} responden.'.format(buenas, len(pruebas))})

                elif action == 'limpiar_error':
                    credencial = model.objects.get(pk=int(request.POST['id']), status=True)
                    credencial.ultimo_estado = ''
                    credencial.ultimo_error = ''
                    credencial.ultima_latencia = None
                    credencial.activo = True
                    credencial.save(request)
                    log('Reactivó la ApiKey {}'.format(credencial.nombre), request, 'change')
                    messages.success(request, 'ApiKey reactivada. Probala para confirmar que responde.')
                    res_json.append({'error': False})

                elif action == 'predeterminada':
                    credencial = model.objects.get(pk=int(request.POST['id']), status=True)
                    if not credencial.credenciales_completas():
                        raise ValueError('Esta llave está incompleta: cargale la API Key '
                                         'antes de dejarla como predeterminada.')
                    credencial.predeterminada = True
                    credencial.activo = True
                    credencial.save(request)
                    log('Dejó {} como ApiKey predeterminada'.format(credencial.nombre),
                        request, 'change')
                    messages.success(request, '{} es ahora la ApiKey de las tareas '
                                              'administrativas.'.format(credencial.nombre))
                    res_json.append({'error': False})

                elif action == 'activar':
                    credencial = model.objects.get(pk=int(request.POST['id']), status=True)
                    credencial.activo = not credencial.activo
                    credencial.save(request)
                    log('{} la ApiKey {}'.format(
                        'Activó' if credencial.activo else 'Desactivó', credencial.nombre),
                        request, 'change')
                    messages.success(request, 'ApiKey {}.'.format(
                        'activada' if credencial.activo else 'desactivada'))
                    res_json.append({'error': False})

                elif action == 'uso':
                    from ia.models import (USO_CHATBOT, USO_CREDENCIAL_CHOICES, USO_EMBEDDINGS,
                                           ConfiguracionVoz)
                    credencial = model.objects.get(pk=int(request.POST['id']), status=True)
                    uso_nuevo = (request.POST.get('uso') or '').strip()
                    if uso_nuevo not in dict(USO_CREDENCIAL_CHOICES):
                        raise ValueError('Ese uso no existe.')
                    if uso_nuevo != credencial.uso:
                        if ConfiguracionVoz.objects.filter(credencial=credencial, status=True).exists():
                            raise ValueError('Es la credencial de la voz: elegí otra en el Laboratorio de '
                                             'voz antes de cambiarle el uso.')
                        credencial.uso = uso_nuevo
                        if uso_nuevo != USO_CHATBOT:
                            credencial.predeterminada_chatbot = False
                        if uso_nuevo != USO_EMBEDDINGS:
                            credencial.predeterminada_embeddings = False
                        credencial.save(request)
                        log('Cambió el uso de la ApiKey {} a {}'.format(
                            credencial.nombre, credencial.get_uso_display()), request, 'change')
                        messages.success(request, '{} pasa a {}.'.format(
                            credencial.nombre, credencial.get_uso_display()))
                    res_json.append({'error': False})

                elif action == 'rol':
                    from ia.constantes.proveedores import PROVEEDORES_CON_EMBEDDINGS
                    from ia.models import USO_CHATBOT, USO_EMBEDDINGS
                    credencial = model.objects.get(pk=int(request.POST['id']), status=True)
                    rol = (request.POST.get('rol') or '').strip()
                    if not credencial.activo:
                        raise ValueError('Está apagada: enciéndela antes de asignarle un rol.')
                    if not credencial.credenciales_completas():
                        raise ValueError('Le falta la llave: cárgala antes de asignarle un rol.')
                    if rol == 'chat':
                        if credencial.uso != USO_CHATBOT:
                            raise ValueError('Solo una ApiKey de uso «Chatbot (texto)» puede atender el chat.')
                        model.objects.filter(predeterminada_chatbot=True).update(predeterminada_chatbot=False)
                        credencial.predeterminada_chatbot = True
                        texto = 'el chat de todos los brókers'
                    elif rol == 'embeddings':
                        if credencial.uso != USO_EMBEDDINGS:
                            raise ValueError('Solo una ApiKey de uso «Embeddings (RAG)» puede vectorizar.')
                        if credencial.proveedor not in PROVEEDORES_CON_EMBEDDINGS:
                            raise ValueError('Ese proveedor no tiene embeddings.')
                        model.objects.filter(predeterminada_embeddings=True).update(
                            predeterminada_embeddings=False)
                        credencial.predeterminada_embeddings = True
                        texto = 'vectorizar los RAG'
                    elif rol == 'admin':
                        credencial.predeterminada = True
                        texto = 'las tareas administrativas'
                    else:
                        raise ValueError('Ese rol no existe.')
                    credencial.save(request)
                    log('Dejó {} para {}'.format(credencial.nombre, texto), request, 'change')
                    messages.success(request, '{} queda para {}.'.format(credencial.nombre, texto))
                    res_json.append({'error': False})

                elif action == 'delete':
                    credencial = model.objects.get(pk=int(request.POST['id']), status=True)
                    if ConfiguracionIAEmpresa.todos.filter(credencial=credencial).exists():
                        raise ValueError('La usa al menos una empresa: quítesela primero.')
                    nombre = str(credencial)
                    credencial.status = False
                    credencial.save(request)
                    log('Eliminó la credencial IA {}'.format(nombre), request, 'delete')
                    messages.success(request, 'Credencial eliminada.')
                    res_json.append({'error': False})

        except ValueError as ex:
            res_json.append({'error': True, 'message': str(ex)})
        except FormError as ex:
            res_json.append(ex.dict_error)
        except Exception as ex:
            salva_logs(request, __file__, request.method, action, type(ex).__name__,
                       'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
            res_json.append({'error': True, 'message': 'Intente nuevamente'})
        return JsonResponse(res_json, safe=False)

    if 'action' in request.GET:
        data['action'] = action = request.GET['action']
        if action == 'consumo':
            # Consumo de ESTA llave en el rango pedido (default: últimos 30 días).
            # El detalle llamada por llamada no se duplica acá: vive en
            # /ia/admin/consumo/, que ya tiene el filtro por credencial y el modal
            # con toda la metadata registrada.
            credencial = model.objects.get(pk=int(request.GET['pk']), status=True)
            hoy = date.today()
            try:
                desde = datetime.strptime(request.GET.get('desde', ''), '%Y-%m-%d').date()
            except ValueError:
                desde = hoy - timedelta(days=29)
            try:
                hasta = datetime.strptime(request.GET.get('hasta', ''), '%Y-%m-%d').date()
            except ValueError:
                hasta = hoy

            consumos = ConsumoIA.todos.filter(
                credencial=credencial, fecha__date__gte=desde, fecha__date__lte=hasta)
            totales = consumos.aggregate(
                llamadas=Count('id'), entrada=Sum('tokens_entrada'),
                salida=Sum('tokens_salida'), tokens=Sum('tokens_total'), costo=Sum('costo_usd'))

            por_dia = (consumos.values('fecha__date')
                       .annotate(llamadas=Count('id'), tokens=Sum('tokens_total'),
                                 costo=Sum('costo_usd'))
                       .order_by('fecha__date'))

            from ia.consumo.precios import ORIGEN_CONSUMO_CHOICES
            etiquetas = {
                'origen': dict(ORIGEN_CONSUMO_CHOICES),
                'empresa_id': dict(Empresa.objects.values_list('pk', 'nombre')),
                'modelo': {},
            }
            desgloses = {}
            for campo in ('origen', 'empresa_id', 'modelo'):
                desgloses[campo] = [{
                    'llamadas': f['llamadas'],
                    'tokens': f['tokens'] or 0,
                    'costo': '{:.6f}'.format(f['costo'] or 0),
                    'etiqueta': (etiquetas[campo].get(f[campo])
                                 or str(f[campo] or '') or '(sin dato)'),
                } for f in (consumos.values(campo)
                            .annotate(llamadas=Count('id'), tokens=Sum('tokens_total'),
                                      costo=Sum('costo_usd'))
                            .order_by('-costo', '-tokens')[:15])]
            return JsonResponse({
                'result': True,
                'credencial': str(credencial),
                'desde': str(desde), 'hasta': str(hasta),
                'totales': {
                    'llamadas': totales['llamadas'] or 0,
                    'entrada': totales['entrada'] or 0,
                    'salida': totales['salida'] or 0,
                    'tokens': totales['tokens'] or 0,
                    'costo': '{:.6f}'.format(totales['costo'] or 0),
                },
                'por_dia': [{
                    'dia': str(f['fecha__date']), 'llamadas': f['llamadas'],
                    'tokens': f['tokens'] or 0, 'costo': '{:.6f}'.format(f['costo'] or 0),
                } for f in por_dia],
                'por_origen': desgloses['origen'],
                'por_empresa': desgloses['empresa_id'],
                'por_modelo': desgloses['modelo'],
                'url_trazabilidad': '/ia/admin/consumo/?credencial_id={}&desde={}&hasta={}'.format(
                    credencial.pk, desde, hasta),
            })

        if action in ('add', 'change', 'duplicar'):
            # El selector de modelo se arma en el template con este mapa: solo los
            # modelos del proveedor elegido, más la opción de escribir un tag propio.
            # Sale del Catálogo LLM, así que dar de alta un modelo ahí lo deja
            # disponible acá sin tocar código.
            from ia.constantes.proveedores import PROVEEDORES_MODELO_LIBRE
            from ia.funciones.catalogo_llm import modelos_por_proveedor_json
            data['modelos_por_proveedor'] = json.dumps(
                modelos_por_proveedor_json(), ensure_ascii=False)
            data['proveedores_modelo_libre'] = json.dumps(list(PROVEEDORES_MODELO_LIBRE))
            if action == 'add':
                data['form'] = Formulario()
            elif action == 'duplicar':
                # La misma conexion (proveedor, modelo, endpoint y llave) en una ApiKey
                # nueva, para otro uso: el consumo se registra por ApiKey, asi que la
                # copia lleva su gasto aparte desde el primer uso. Nace sin roles.
                try:
                    original = model.objects.get(pk=int(request.GET['pk']), status=True)
                except (model.DoesNotExist, ValueError, KeyError):
                    return JsonResponse({'result': False, 'message': 'Registro no encontrado.'},
                                        status=404)
                data['action'] = 'add'
                data['form'] = Formulario(initial={
                    'nombre': '{} · copia'.format(original.nombre)[:80],
                    'proveedor': original.proveedor, 'modelo': original.modelo,
                    'base_url': original.base_url, 'api_key': original.api_key,
                    'region_facturacion': original.region_facturacion, 'uso': original.uso,
                    'activo': True, 'predeterminada': False, 'predeterminada_embeddings': False,
                    'predeterminada_chatbot': False,
                    'notas': 'Copia de «{}»: misma llave, gasto aparte.'.format(original.nombre)[:255],
                })
            else:
                # Un pk inexistente (registro borrado en otra pestaña, enlace viejo)
                # reventaba con DoesNotExist y daba un 500 en vez de un aviso.
                try:
                    data['pk'] = pk = int(request.GET['pk'])
                    instancia = model.objects.get(pk=pk, status=True)
                except (model.DoesNotExist, ValueError, KeyError):
                    return JsonResponse({'result': False, 'message': 'Registro no encontrado.'},
                                        status=404)
                data['form'] = Formulario(instance=instancia)
            return JsonResponse({'result': True,
                                 'data': get_template('ia/credenciales/form.html').render(data)})

    filtros, url_vars = Q(status=True), ''
    criterio = request.GET.get('criterio', '').strip()
    if criterio:
        filtros &= (Q(nombre__icontains=criterio) | Q(modelo__icontains=criterio))
        data['criterio'] = criterio
        url_vars += '&criterio=' + criterio

    estado = request.GET.get('estado', '').strip()
    if estado == 'apagadas':
        filtros &= Q(activo=False)
    elif estado == 'con_error':
        filtros &= ~Q(ultimo_error='')
    elif estado == 'sin_probar':
        filtros &= Q(ultima_prueba__isnull=True)
    if estado:
        data['estado'] = estado
        url_vars += '&estado=' + estado

    from ia.models import USO_CREDENCIAL_CHOICES
    data['usos'] = USO_CREDENCIAL_CHOICES
    uso = request.GET.get('uso', '').strip()
    if uso in dict(USO_CREDENCIAL_CHOICES):
        filtros &= Q(uso=uso)
        data['uso'] = uso
        url_vars += '&uso=' + uso

    data['url_vars'] = url_vars
    # Consumo acumulado de cada llave, para que el listado responda "cuánto le pagamos
    # a esta llave" sin abrir nada. El detalle por llamada sigue en Consumo y gasto.
    listado = model.objects.filter(filtros).annotate(
        consumo_llamadas=Count('consumos'),
        consumo_tokens=Sum('consumos__tokens_total'),
        consumo_costo=Sum('consumos__costo_usd'),
    ).order_by('uso', '-activo', 'nombre')
    data['sin_probar'] = model.objects.filter(status=True, ultima_prueba__isnull=True).count()
    data['con_error'] = model.objects.filter(status=True).exclude(ultimo_error='').count()
    paginador(request, listado, 30, data, url_vars)
    roles = roles_de_credenciales()
    for credencial in data.get('listado') or []:
        credencial.roles = roles.get(credencial.pk, [])
        credencial.ayuda_uso = AYUDA_USOS.get(credencial.uso, '')
    data['guia_usos'] = [(etiqueta, AYUDA_USOS.get(valor, '')) for valor, etiqueta in USO_CREDENCIAL_CHOICES]
    data['guia_roles'] = [
        ('Chat de todos los brókers', 'bg-success', AYUDA_ROLES['chat']),
        ('Respaldo si el chat falla', 'bg-info text-dark', AYUDA_ROLES['respaldo']),
        ('Tareas administrativas', 'bg-secondary', AYUDA_ROLES['admin']),
        ('Vectoriza los RAG', 'bg-primary', AYUDA_ROLES['embeddings']),
        ('Voz publicada', 'bg-success', AYUDA_ROLES['voz']),
    ]
    return render(request, 'ia/credenciales/listado.html', data)


@login_required
@secure_module
@solo_administrador
def configuracionIAView(request):
    data = {
        'titulo': 'Asistente IA por empresa',
        'descripcion': 'Active el asistente de cada bróker, fije sus límites y vea su consumo.',
        'modulo': 'Asistente IA',
        'ruta': request.path,
    }
    addData(request, data)
    model, Formulario = ConfiguracionIAEmpresa, ConfiguracionIAEmpresaForm

    if request.method == 'POST':
        res_json = []
        action = request.POST['action']
        try:
            if action in ('add', 'change'):
                pk = int(request.POST.get('pk') or 0)
                instancia = model.todos.filter(pk=pk, status=True).first() if pk else None
                form = Formulario(request.POST, instance=instancia)
                if not form.is_valid():
                    raise FormError(form)
                form.save()
                log('Configuró la IA de {}'.format(form.instance.empresa), request,
                    'change' if pk else 'add')
                messages.success(request, 'Configuración guardada.')
                res_json.append({'error': False, 'to': redirectAfterPostGet(request)})

            elif action == 'crear_faltantes':
                # Los brokers dados de alta antes de que la preparacion del tenant creara
                # esta fila sola. Nacen apagadas y sin llave propia: al encenderlas
                # responden con la llave global del chatbot.
                ya_tienen = model.todos.filter(status=True).values_list('empresa_id', flat=True)
                faltantes = Empresa.objects.filter(status=True, activa=True).exclude(
                    pk__in=list(ya_tienen))
                creadas = 0
                for empresa in faltantes:
                    model(empresa=empresa, activo=False).save(request)
                    creadas += 1
                log('Creó la configuración de IA de {} bróker(s)'.format(creadas),
                    request, 'add')
                messages.success(request, '{} configuración(es) creada(s), apagadas. '
                                          'Encendelas cuando quieras: usan la llave global.'.format(creadas))
                res_json.append({'error': False})

            elif action == 'delete':
                # Faltaba: el menu del listado ya llamaba a 'delete' y el POST no caia en
                # ninguna rama, asi que devolvia [] y la fila no se borraba nunca — sin
                # error visible en pantalla.
                config = model.todos.select_related('empresa').get(
                    pk=int(request.POST['id']), status=True)
                nombre = str(config.empresa)
                # Se apaga al borrar. Si quedara activo=True con status=False, el cotizador
                # de ese broker seguiria pintando el chat contra una configuracion muerta.
                config.activo = False
                config.status = False
                config.save(request)
                log('Eliminó la configuración de IA de {}'.format(nombre), request, 'delete')
                messages.success(request, 'Configuración de {} eliminada.'.format(nombre))
                res_json.append({'error': False})

            elif action == 'activar':
                config = model.todos.select_related('empresa', 'credencial').get(
                    pk=int(request.POST['id']), status=True)

                if config.activo:
                    # Apagar no pregunta nada y NO borra la credencial: queda guardada
                    # para que al reactivar el modal la proponga ya elegida.
                    config.activo = False
                    config.save(request)
                    log('Desactivó la IA de {}'.format(config.empresa), request, 'change')
                    messages.success(request, 'Asistente desactivado.')
                else:
                    # Todos los brókers responden con la llave global del chatbot. Encender
                    # exige que exista y esté completa: si no, el chat aparecería en el
                    # cotizador y recién fallaría delante del cliente.
                    llave = CredencialIA.chatbot_global()
                    if llave is None:
                        raise ValueError('No hay una llave global del chatbot activa y completa: '
                                         'cargala en ApiKeys IA y elegila en IA del sistema.')
                    config.credencial = None
                    config.activo = True
                    config.save(request)
                    log('Activó la IA de {}'.format(config.empresa), request, 'change')
                    messages.success(request, 'Asistente de {} activado con {}.'.format(
                        config.empresa, llave.nombre))
                res_json.append({'error': False})

        except ValueError as ex:
            res_json.append({'error': True, 'message': str(ex)})
        except FormError as ex:
            res_json.append(ex.dict_error)
        except Exception as ex:
            salva_logs(request, __file__, request.method, action, type(ex).__name__,
                       'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
            res_json.append({'error': True, 'message': 'Intente nuevamente'})
        return JsonResponse(res_json, safe=False)

    if 'action' in request.GET:
        data['action'] = action = request.GET['action']
        if action == 'add':
            data['form'] = Formulario()
            return JsonResponse({'result': True,
                                 'data': get_template('ia/configuracion/form.html').render(data)})
        if action == 'change':
            # Sin esto, un pk inexistente (registro borrado en otra pestaña, enlace
            # viejo) reventaba con DoesNotExist y devolvia un 500 en vez de un aviso.
            try:
                data['pk'] = pk = int(request.GET['pk'])
                instancia = model.todos.get(pk=pk, status=True)
            except (model.DoesNotExist, ValueError, KeyError):
                return JsonResponse({'result': False, 'message': 'Registro no encontrado.'},
                                    status=404)
            data['form'] = Formulario(instance=instancia)
            data['estado'] = estado_asistente(instancia)
            data['empresa_nombre'] = instancia.empresa.nombre
            return JsonResponse({'result': True,
                                 'data': get_template('ia/configuracion/form.html').render(data)})

    filtros, url_vars = Q(status=True), ''
    # Se filtra por el ID de la empresa, no por su nombre: es el mismo criterio que
    # `Consumo y gasto` (`?empresa_id=11`), asi el enlace de una pantalla sirve en la
    # otra. Con el nombre, ademas, el filtro se rompia al renombrar un broker y dos
    # brokers de nombre parecido caian juntos en el mismo listado.
    empresa_id = request.GET.get('empresa_id', '').strip()
    if empresa_id.isdigit():
        filtros &= Q(empresa_id=int(empresa_id))
        data['empresa_id'] = int(empresa_id)
        url_vars += '&empresa_id=' + empresa_id

    # El combo del filtro: todas las empresas, no solo las que ya tienen configuracion.
    data['empresas'] = Empresa.objects.filter(status=True).order_by('nombre')
    data['url_vars'] = url_vars
    data['sin_configurar'] = Empresa.objects.filter(status=True).exclude(
        pk__in=model.todos.filter(status=True).values_list('empresa_id', flat=True)).count()
    listado = model.todos.filter(filtros).select_related('empresa', 'credencial')
    paginador(request, listado, 20, data, url_vars)
    data['llaves_globales'] = llaves_globales()
    voz = voz_global()
    for config in data.get('listado') or []:
        config.estado = estado_asistente(config, voz)

    # Consumo de cada entorno: este mes y desde siempre, en tokens y USD, con los
    # enlaces a su trazabilidad ya filtrada. Se suman todas las llaves (chat, voz,
    # embeddings): el gasto es del bróker aunque la llave sea global.
    hoy = date.today()
    inicio_mes = hoy.replace(day=1)
    pks = [c.empresa_id for c in data.get('listado') or []]
    consumos = ConsumoIA.todos.filter(empresa_id__in=pks).order_by().values('empresa_id')
    suma = dict(tokens=Sum('tokens_total'), usd=Sum('costo_usd'))
    total = {r['empresa_id']: r for r in consumos.annotate(primera=Min('fecha'), **suma)}
    mes = {r['empresa_id']: r for r in consumos.filter(fecha__date__gte=inicio_mes).annotate(**suma)}
    conversaciones = ConversacionIA.todos.filter(empresa_id__in=pks, status=True).order_by().values('empresa_id')
    conv_total = {r['empresa_id']: r['n'] for r in conversaciones.annotate(n=Count('id'))}
    conv_mes = {r['empresa_id']: r['n'] for r in conversaciones.filter(
        fecha_registro__date__gte=inicio_mes).annotate(n=Count('id'))}
    primera_conv = {r['empresa_id']: r['f'] for r in conversaciones.annotate(f=Min('fecha_registro'))}
    for config in data.get('listado') or []:
        eid = config.empresa_id
        t, m = total.get(eid) or {}, mes.get(eid) or {}
        fechas = [f.date() for f in (t.get('primera'), primera_conv.get(eid)) if f]
        desde_siempre = min(fechas) if fechas else inicio_mes
        rango_mes = 'empresa_id={}&desde={}&hasta={}'.format(eid, inicio_mes, hoy)
        rango_total = 'empresa_id={}&desde={}&hasta={}'.format(eid, desde_siempre, hoy)
        config.uso = {
            'mes_tokens': m.get('tokens') or 0, 'mes_usd': m.get('usd') or 0,
            'total_tokens': t.get('tokens') or 0, 'total_usd': t.get('usd') or 0,
            'mes_conversaciones': conv_mes.get(eid, 0), 'total_conversaciones': conv_total.get(eid, 0),
            'consumo_mes': '/ia/admin/consumo/?' + rango_mes,
            'consumo_total': '/ia/admin/consumo/?' + rango_total,
            'conversaciones_mes': '/ia/admin/conversaciones/?' + rango_mes,
            'conversaciones_total': '/ia/admin/conversaciones/?' + rango_total,
        }
    return render(request, 'ia/configuracion/listado.html', data)
