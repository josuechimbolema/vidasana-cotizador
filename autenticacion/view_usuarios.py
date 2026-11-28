import sys
import uuid
from datetime import date
from decimal import Decimal
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.core.cache import cache
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render, redirect
from django.template.loader import get_template

from area_geografica.models import Provincia, Ciudad
from core.custom_models import FormError
from core.funciones import addData, paginador, salva_auditoria, secure_module, redirectAfterPostGet, codnombre, log, solo_administrador
from core.funciones_adicionales import salva_logs
from .forms import CargarUsuariosForm, UsuarioForm, GrupoUserForm, ChangeUsernameForm, EstadoCuentaForm
from django.contrib import messages

from .models import Usuario
from .funciones_usuario_carga_excel import (
    PERFIL_CLIENTE, crear_usuario_desde_fila, generar_plantilla_workbook,
    leer_plantilla, omitir_usuario_existente,
)
from .funciones_empresa_usuario import (
    dominio_de_username, empresa_de_usuario, estado_tenant, generar_tenant,
    puede_generar_tenant, reparar_tenant,
)
from .funciones_autenticacion import (
    cambiar_password_admin, cambiar_username,
    proteger_objetivo_superuser as _proteger_objetivo,
)


# Las filas leidas del Excel viven en cache entre la previsualizacion y el alta:
# la pantalla crea de a un cliente por request para poder mostrar el avance.
CACHE_CARGA_CLIENTES = 'carga_masiva_clientes_{}'


@login_required
@secure_module
@solo_administrador
def usuariosView(request):
    data = {
        'titulo': 'Usuarios',
        'descripcion': 'Las personas que entran al sistema. Lo que cada una puede ver y hacer '
                       'lo definen sus grupos.',
        'modulo': 'Autenticación',
        'ruta': request.path,
        'fecha': str(date.today()),
    }
    addData(request, data)
    model = Usuario
    Formulario = UsuarioForm

    if request.method == 'POST':
        res_json = []
        action = request.POST['action']
        try:
            with transaction.atomic():
                if action == 'add':

                    form = Formulario(request.POST, request.FILES, request=request)
                    if form.is_valid():
                        if 'ciudad' in request.POST:
                            form.instance.ciudad_id = request.POST['ciudad']
                        username_ = codnombre(request.POST['first_name'], request.POST['last_name'])
                        form.instance.username = username_
                        form.instance.set_password(request.POST["documento"])
                        obj = form.save()
                        log(f"Registro nueva persona {obj.username} - {obj.get_full_name()}", request, "add", obj=form.instance.id)

                        aviso_tenant = ''
                        if form.cleaned_data.get('usa_cotizador'):
                            resultado = generar_tenant(obj, request)
                            aviso_tenant = ' ' + resultado['mensaje']
                            if resultado['ok']:
                                log('Genero el tenant {} para {}'.format(
                                    resultado['empresa'].host, obj.username), request, 'add')

                        messages.success(request, "Agregado correctamente." + aviso_tenant)
                        res_json.append({'error': False,
                                         "to": redirectAfterPostGet(request)
                                         })
                    else:
                        raise FormError(form)
                elif action == 'change':

                    user = model.objects.get(pk=int(request.POST['pk']))
                    _proteger_objetivo(request, user)

                    form = Formulario(request.POST, request.FILES, instance=user, request=request)
                    if form.is_valid():
                        if 'ciudad' in request.POST:
                            form.instance.ciudad_id = request.POST['ciudad']
                        form.save()
                        log(f"Edito persona {form.instance.username} - {form.instance.get_full_name()}", request,
                            "change", obj=form.instance.id)

                        aviso_tenant = ''
                        if form.cleaned_data.get('usa_cotizador'):
                            # Solo genera si aun no lo tiene; `generar_tenant` no duplica.
                            resultado = generar_tenant(form.instance, request)
                            if resultado['ok']:
                                aviso_tenant = ' ' + resultado['mensaje']
                                log('Genero el tenant {} para {}'.format(
                                    resultado['empresa'].host, form.instance.username),
                                    request, 'add')

                        messages.success(request, "Modificado correctamente." + aviso_tenant)
                        res_json.append({'error': False,
                                         "to": redirectAfterPostGet(request)
                                         })
                    else:
                        raise FormError(form)
                elif action == 'previsualizar_carga_clientes':
                    archivo = request.FILES.get('archivo_excel')
                    if not archivo:
                        return JsonResponse({'error': True, 'message': 'Seleccione un archivo Excel (.xlsx).'})
                    try:
                        lectura = leer_plantilla(archivo, PERFIL_CLIENTE)
                    except ValueError as ex:
                        return JsonResponse({'error': True, 'message': str(ex)})
                    except Exception as ex:
                        return JsonResponse({'error': True, 'message': 'No se pudo leer el archivo: {}'.format(ex)})
                    token = uuid.uuid4().hex
                    cache.set(CACHE_CARGA_CLIENTES.format(token),
                              {'filas': lectura['filas'], 'user_id': request.user.pk},
                              60 * 60)
                    return JsonResponse({
                        'error': False, 'token': token,
                        'total': len(lectura['filas']),
                        'validas': lectura['validas'],
                        'existentes': lectura['existentes'],
                        'con_error': lectura['errores'],
                        'filas': [
                            {'fila': f['fila'], 'errores': f['errores'], **f['resumen']}
                            for f in lectura['filas']
                        ],
                    })

                elif action == 'crear_cliente_masivo':
                    token = request.POST.get('token') or ''
                    indice = int(request.POST.get('indice') or 0)
                    cargado = cache.get(CACHE_CARGA_CLIENTES.format(token))
                    if not cargado:
                        return JsonResponse({'error': True,
                                             'message': 'La carga expiró. Vuelva a subir el archivo.'})
                    if cargado.get('user_id') != request.user.pk:
                        return JsonResponse({'error': True, 'message': 'Carga de otro usuario.'})
                    filas = cargado['filas']
                    if indice < 0 or indice >= len(filas):
                        return JsonResponse({'error': True, 'message': 'Fila fuera de rango.'})
                    fila = filas[indice]
                    if fila.get('existe'):
                        return JsonResponse({'error': False,
                                             'resultado': omitir_usuario_existente(fila)})
                    if fila['errores']:
                        return JsonResponse({'error': False, 'resultado': {
                            'ok': False, 'accion': 'error',
                            'username': fila['resumen'].get('username'),
                            'mensaje': '; '.join(fila['errores']),
                        }})
                    return JsonResponse({'error': False, 'resultado': crear_usuario_desde_fila(
                        fila['datos'], request, PERFIL_CLIENTE)})

                elif action == 'generar_tenant':
                    user = model.objects.get(pk=int(request.POST['id']))
                    resultado = generar_tenant(user, request)
                    if not resultado['ok']:
                        raise ValueError(resultado['mensaje'])
                    log('Genero el tenant {} para {}'.format(
                        resultado['empresa'].host, user.username), request, 'add')
                    messages.success(request, resultado['mensaje'])
                    res_json.append({'error': False, 'reload': True})

                elif action == 'reparar_tenant':
                    user = model.objects.get(pk=int(request.POST['id']))
                    resultado = reparar_tenant(user, request)
                    if not resultado['ok']:
                        raise ValueError(resultado['mensaje'])
                    log('Reparo el tenant de {}'.format(user.username), request, 'change')
                    messages.success(request, resultado['mensaje'])
                    res_json.append({'error': False, 'reload': True})

                elif action == 'changegroup':
                    filtro = model.objects.get(pk=int(request.POST['pk']))
                    _proteger_objetivo(request, filtro)
                    form = GrupoUserForm(request.POST, request.FILES, instance=filtro, request=request)
                    if form.is_valid() and filtro:
                        form.save()
                        log(f"Cambio grupo usuario {filtro.username} - {filtro.get_full_name()}", request, "change")
                        res_json.append({'error': False, "reload": True})
                    else:
                        res_json.append({'error': True,
                                         "form": [{k: v[0]} for k, v in form.errors.items()],
                                         "message": "Error en el formulario"
                                         })
                elif action == 'delete':
                    user = model.objects.get(pk=int(request.POST['id']))
                    _proteger_objetivo(request, user)
                    # Un tenant vivo NO puede quedarse sin dueño: `Empresa.usuario` es un
                    # OneToOne y de él dependen `reparar_tenant`, el portal del bróker y la
                    # administración de ese entorno. Sin esta guarda se podía inhabilitar al
                    # dueño y el tenant seguía en pie mostrando un usuario ya eliminado.
                    from seguridad.models import Empresa
                    _tenant = Empresa.objects.filter(usuario=user, status=True).first()
                    if _tenant is not None:
                        raise ValueError(
                            'No se puede inhabilitar a esta persona: es el dueño del tenant '
                            '«{}». Elimine ese tenant primero, o reasígnelo a otro '
                            'usuario.'.format(_tenant.nombre))
                    user.is_active = False
                    user.status = False
                    user.save(request)
                    # Los grupos NO se tocan: si mañana se rehabilita, vuelve con el
                    # rol que tenía. Lo que corta el acceso es `is_active`.
                    log(f"Inhabilito usuario {user.username} - {user.get_full_name()}", request, "del")
                    messages.success(request, "Inhabilitado correctamente.")
                    res_json = {"error": False}
                elif action == 'estado_cuenta':
                    user = model.objects.get(pk=int(request.POST['pk']))
                    _proteger_objetivo(request, user)
                    form = EstadoCuentaForm(request.POST)
                    if not form.is_valid():
                        raise FormError(form)
                    activo = form.cleaned_data['is_active']
                    if not activo and user.is_active:
                        if user.pk == request.user.pk:
                            raise ValueError('No puede desactivar su propia cuenta.')
                        from seguridad.models import Empresa
                        _tenant = Empresa.objects.filter(usuario=user, status=True).first()
                        if _tenant is not None:
                            raise ValueError(
                                'No se puede desactivar a esta persona: es el dueño del tenant '
                                '«{}». Elimine ese tenant primero, o reasígnelo a otro '
                                'usuario.'.format(_tenant.nombre))
                    user.is_active = activo
                    user.is_staff = form.cleaned_data['is_staff']
                    user.save(request)
                    log(f"Modifico estado de cuenta {user.username} - {user.get_full_name()} "
                        f"(activo={user.is_active}, staff={user.is_staff})", request, "change")
                    messages.success(request, "Estado de la cuenta actualizado.")
                    res_json.append({'error': False, 'reload': True})
                elif action == 'activate':
                    user = model.objects.get(pk=int(request.POST['id']))
                    _proteger_objetivo(request, user)
                    user.is_active = True
                    user.status = True
                    user.save(request)
                    log(f"Habilito persona {user.username} - {user.get_full_name()}", request, "add")
                    messages.success(request, "Habilitado correctamente.")
                    res_json.append({'error': False,'reload': True})
                elif action == 'change_password':
                    user = model.objects.get(pk=int(request.POST['pk']))
                    _proteger_objetivo(request, user)
                    ok, mensaje = cambiar_password_admin(user, request.POST["password"], request)
                    log(f"Cambio contraseña persona {user.username} - {user.get_full_name()}", request, "change")
                    messages.success(request, mensaje)
                    res_json.append({'error': False,'reload': True})
                elif action == 'eliminar_foto':
                    user = model.objects.get(pk=int(request.POST['pk']))
                    user.foto = ""
                    user.save(request)
                    log(f"Elimino foto {user.username} - {user.get_full_name()}", request, "del")
                    return JsonResponse({'state': True})
                elif action == 'change_username':
                    user = model.objects.get(pk=int(request.POST['pk']))
                    _proteger_objetivo(request, user)
                    form = ChangeUsernameForm(request.POST)
                    if not form.is_valid():
                        raise FormError(form)
                    ok, mensaje = cambiar_username(user, form.cleaned_data['username'])
                    if not ok:
                        raise ValueError(mensaje)
                    log(f"Modifico nombre de usuario {user.username} - {user.get_full_name()}", request, "change")
                    messages.success(request, mensaje)
                    res_json.append({'error': False,
                                     "reload": True
                                     })
        except ValueError as ex:
            res_json.append({'error': True,
                             "message": str(ex)
                             })
        except FormError as ex:
            res_json.append(ex.dict_error)
        except Exception as ex:
            salva_logs(request, __file__, request.method,
                       action, type(ex).__name__,
                       'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
            res_json.append({'error': True,
                             "message": "Intente Nuevamente"
                             })
        return JsonResponse(res_json, safe=False)
    elif request.method == 'GET':
        if 'action' in request.GET:
            data["action"] = action = request.GET['action']
            if action == 'add':

                form = Formulario()
                form.fields['provincia'].queryset = Provincia.objects.none()
                form.fields['ciudad'].queryset = Ciudad.objects.none()
                data["form"] = form
                return render(request, 'autenticacion/usuario/form.html', data)

            elif action == 'change':

                # Un pk inexistente (usuario borrado en otra pestaña, enlace viejo)
                # reventaba con DoesNotExist y daba 500 en vez de un aviso.
                try:
                    pk = int(request.GET['pk'])
                    user = model.objects.get(pk=pk)
                except (model.DoesNotExist, ValueError, KeyError):
                    return JsonResponse({"result": False,
                                         "message": "Registro no encontrado."}, status=404)
                data["pk"] = pk
                data["object"] = user
                form = Formulario(instance=user)
                if user.ciudad:
                    form.fields['provincia'].queryset = Provincia.objects.filter(status=True,
                                                                                 id=user.ciudad.provincia.id)
                    form.fields['ciudad'].queryset = Ciudad.objects.filter(status=True, id=user.ciudad.id)
                else:
                    form.fields['provincia'].queryset = Provincia.objects.none()
                    form.fields['ciudad'].queryset = Ciudad.objects.none()
                data["form"] = form
                return render(request, 'autenticacion/usuario/form.html', data)

            elif action == 'changegroup':
                try:
                    data['id'] = id = int(request.GET['pk'])
                    data['filtro'] = filtro = Usuario.objects.get(pk=id)
                    data['form'] = GrupoUserForm(instance=filtro)
                    template = get_template("autenticacion/usuario/formmodal.html")
                    return JsonResponse({"result": True, 'data': template.render(data),
                                         'titulo': f'Roles de {filtro.nombre_corto()}'})
                except Exception as ex:
                    return JsonResponse({"result": False, "message": f"No se pudo abrir los roles: {ex}."})

            elif action == 'estado_cuenta':
                try:
                    data['id'] = id = int(request.GET['pk'])
                    data['filtro'] = usuario = Usuario.objects.get(pk=id)
                    data['form'] = EstadoCuentaForm(initial={'is_active': usuario.is_active,
                                                             'is_staff': usuario.is_staff})
                    template = get_template("autenticacion/usuario/form_estado_cuenta.html")
                    return JsonResponse({"result": True, 'data': template.render(data),
                                         'titulo': f'Estado de la cuenta de {usuario.nombre_corto()}'})
                except Exception as ex:
                    return JsonResponse({"result": False, "message": f"No se pudo abrir el estado de la cuenta: {ex}."})

            elif action == 'ver':

                # Un pk inexistente (usuario borrado en otra pestaña, enlace viejo)
                # reventaba con DoesNotExist y daba 500 en vez de un aviso.
                try:
                    pk = int(request.GET['pk'])
                    user = model.objects.get(pk=pk)
                except (model.DoesNotExist, ValueError, KeyError):
                    return JsonResponse({"result": False,
                                         "message": "Registro no encontrado."}, status=404)
                data["pk"] = pk
                data["object"] = user
                data["form"] = Formulario(instance=user, ver=True)
                return render(request, 'autenticacion/usuario/form.html', data)

            elif action == 'plantilla_clientes':
                wb = generar_plantilla_workbook(PERFIL_CLIENTE)
                respuesta = HttpResponse(
                    content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
                respuesta['Content-Disposition'] = 'attachment; filename=plantilla_clientes.xlsx'
                wb.save(respuesta)
                return respuesta

            elif action == 'carga_masiva':
                data['form'] = CargarUsuariosForm()
                data['titulo'] = 'Carga masiva de clientes'
                data['descripcion'] = 'Suba la plantilla, revise el detalle y confirme el alta fila por fila.'
                return render(request, 'autenticacion/usuario/carga_masiva.html', data)

            elif action == 'ver_empresa':
                data['id'] = id = int(request.GET['pk'])
                data['filtro'] = usuario = Usuario.objects.get(pk=id)
                data['empresa'] = empresa_de_usuario(usuario)
                template = get_template('autenticacion/usuario/ver_empresa.html')
                return JsonResponse({
                    'result': True, 'data': template.render(data),
                    'titulo': 'Empresa de {}'.format(usuario.nombre_corto())})

            elif action =='change_username':
                try:
                    data['id'] = id = int(request.GET['pk'])
                    data['filtro'] = usuario = Usuario.objects.get(pk=id)
                    titulo = f'Cambiar nombre de usuario de {usuario.nombre_corto()}'
                    form = ChangeUsernameForm()
                    data['form'] = form
                    template = get_template("autenticacion/usuario/form_change_username.html")
                    return JsonResponse({"result": True, 'data': template.render(data), 'titulo': titulo})
                except Exception as ex:
                    return JsonResponse({"result": False, "message": f"Error: {ex}."})

        criterio, filtros, url_vars = request.GET.get('criterio', ''), Q(status=True), ''
        id, documento = request.GET.get('id', ''), request.GET.get('documento', '')
        orderby = request.GET.get('orderby', '')

        order = 'last_name'
        if orderby:
            data["orderby"] = orderby
            url_vars += '&orderby=' + orderby
            if orderby == '1':
                order = 'last_name'
            elif orderby == '2':
                order = '-last_name'
            elif orderby == '3':
                order = 'date_joined'
            elif orderby == '4':
                order = '-date_joined'

        if id:
            data['id'] = id
            url_vars += f'&id={id}'
            filtros = filtros & Q(id=id)

        if documento:
            data['documento'] = documento
            url_vars += f'&documento={documento}'
            filtros = filtros & Q(documento=documento)


        # Filtro por criterio (nombre, apellido, username)
        if criterio:
            data['criterio'] = criterio
            url_vars += f'&criterio={criterio}'
            palabras = criterio.strip().split()
            q_obj = Q()

            if len(palabras) == 1:
                palabra = palabras[0]
                q_obj |= Q(first_name__icontains=palabra)
                q_obj |= Q(last_name__icontains=palabra)
                q_obj |= Q(username__icontains=palabra)

            elif 2 <= len(palabras) <= 4:
                # Generar todas las combinaciones posibles de los términos
                from itertools import permutations

                for combo in permutations(palabras, len(palabras)):
                    # Vamos alternando los campos entre first_name y last_name
                    sub_q = Q()
                    for i, palabra in enumerate(combo):
                        if i % 2 == 0:
                            sub_q &= Q(first_name__icontains=palabra)
                        else:
                            sub_q &= Q(last_name__icontains=palabra)
                    q_obj |= sub_q

            else:
                # Fallback: solo usar las 3 primeras para evitar combinaciones excesivas
                q_obj &= (Q(first_name__icontains=palabras[0]) &
                          Q(last_name__icontains=palabras[1]) &
                          Q(last_name__icontains=palabras[2]))

            filtros &= q_obj

        # TODOS los usuarios: ya no hay dos pantallas (administrativos / clientes) porque
        # ya no hay perfiles. Quien quiera acotar por rol filtra por grupo.
        grupo_sel = (request.GET.get('grupo') or '').strip()
        if grupo_sel:
            filtros &= Q(groups__id=int(grupo_sel))
            data['grupo_sel'] = int(grupo_sel)
            url_vars += '&grupo=' + grupo_sel
        listado = model.objects.filter(filtros).distinct().order_by(order)

        data["list_count"] = listado.count()
        paginador(request, listado, 20, data, url_vars)

        # Estado del tenant de los asesores de ESTA pagina, en una sola consulta.
        from seguridad.models import Empresa
        en_pantalla = [u.pk for u in data.get('listado') or []]
        tenants = {e.usuario_id: e for e in
                   Empresa.objects.filter(usuario_id__in=en_pantalla)}
        data['tenants'] = tenants
        data['tenant_de'] = {
            pk: {'empresa': tenants.get(pk),
                 'link': dominio_de_username(tenants[pk].subdominio) if pk in tenants else ''}
            for pk in en_pantalla
        }

        return render(request, 'autenticacion/usuario/listado.html', data)
