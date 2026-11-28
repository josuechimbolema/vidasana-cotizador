import sys

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import render
from django.template.loader import get_template

from core.custom_models import FormError
from core.funciones import (addData, log, paginador, redirectAfterPostGet,
                            secure_module, solo_administrador)
from core.funciones_adicionales import salva_logs

from .forms import CredencialApiForm
from .funciones_credenciales_api import invalidar_cache_credencial
from .models import ConfiguracionCredenciales


def _probar_integracion(aseguradora, empresa_id=None):
    """Golpea la API de la aseguradora y devuelve lo que respondio, tal cual.

    No cachea ni registra traza: es un diagnostico del administrador, no una
    llamada del negocio, y ensuciar la trazabilidad con pruebas confunde.
    """
    import time

    import requests

    from seguridad.models import Empresa

    # El codigo de la integracion sale de core.constantes (fuente unica): el modelo
    # guarda 'VIDA_BUENA'. Aca habia quedado el codigo viejo 'VIDA_BUENA_AM', que es
    # el prefijo de las CLAVES (VIDA_BUENA_AM.Host/.Token) y no el de la integracion.
    # Resultado: el boton «Probar conexion» de cada fila mandaba 'VIDA_BUENA' y la
    # vista lo rechazaba diciendo «Solo la integracion de Vida Buena tiene prueba de
    # conexion» — justamente probando Vida Buena. Se aceptan los dos por compatibilidad.
    from core.constantes import INTEGRACION_VIDA_BUENA
    if aseguradora not in (INTEGRACION_VIDA_BUENA, 'VIDA_BUENA_AM'):
        return {'error': True,
                'message': 'Solo la integración de Vida Buena tiene prueba de conexión.'}

    empresa = Empresa.objects.filter(pk=empresa_id).first() if empresa_id else None
    from cotizador_am.vidabuena.urls_de_api import (host_vidabuena, token_vidabuena,
                                                    url_planes)

    host = host_vidabuena(empresa)
    token = token_vidabuena(empresa) or ''
    if not host:
        return {'error': True, 'message': 'Falta VIDA_BUENA_AM.Host: cárguelo aquí '
                                          'o en credenciales.json.'}
    if not token:
        return {'error': True, 'message': 'Falta VIDA_BUENA_AM.Token: cárguelo aquí '
                                          'o en credenciales.json.'}

    url = url_planes(empresa)
    # El curl se arma con el token enmascarado: esta pantalla se comparte y se
    # pega en tickets, y ahi es donde se filtran las llaves.
    curl = "curl -X GET '{}' \\\n  -H 'Accept: application/json' \\\n  -H 'Authorization: Bearer {}'".format(
        url, _enmascarar(token))

    inicio = time.time()
    try:
        r = requests.get(url, timeout=20, headers={
            'Accept': 'application/json',
            'Authorization': 'Bearer {}'.format(token),
        })
    except requests.RequestException as ex:
        return {'error': True, 'ok': False, 'url': url, 'curl': curl,
                'host': host, 'token': _enmascarar(token),
                'estado': 'sin respuesta',
                'respuesta': '{}: {}'.format(type(ex).__name__, str(ex)[:600]),
                'message': 'No se pudo conectar con {}.'.format(host)}

    ms = int((time.time() - inicio) * 1000)
    cuerpo = (r.text or '')[:4000]
    try:
        import json as _json
        cuerpo = _json.dumps(r.json(), indent=2, ensure_ascii=False)[:4000]
    except ValueError:
        pass

    ok = 200 <= r.status_code < 300
    return {
        'error': False, 'ok': ok, 'url': url, 'curl': curl,
        'host': host, 'token': _enmascarar(token),
        'estado': 'HTTP {} · {} ms'.format(r.status_code, ms),
        'respuesta': cuerpo or '(respuesta vacía)',
        'message': ('Conexión correcta con {}.'.format(host) if ok
                    else 'La aseguradora respondió HTTP {}.'.format(r.status_code)),
    }


def _enmascarar(valor):
    valor = (valor or '').strip()
    if len(valor) <= 8:
        return '••••' if valor else ''
    return '{}••••{}'.format(valor[:4], valor[-4:])


@login_required
@secure_module
@solo_administrador
def credencialesApiView(request):
    data = {
        'titulo': 'Credenciales de APIs',
        'descripcion': 'Host y llaves de las integraciones con aseguradoras. '
                       'Sin valor aquí, el sistema usa el de credenciales.json.',
        'modulo': 'Configuración',
        'ruta': request.path,
    }
    addData(request, data)
    model, Formulario = ConfiguracionCredenciales, CredencialApiForm

    if request.method == 'POST':
        res_json = []
        action = request.POST['action']
        try:
            if action == 'add':
                form = Formulario(request.POST)
                if not form.is_valid():
                    raise FormError(form)
                form.save()
                invalidar_cache_credencial(form.instance.clave, form.instance.empresa)
                log('Registró la credencial {}'.format(form.instance.clave), request, 'add')
                messages.success(request, 'Credencial registrada.')
                res_json.append({'error': False, 'to': redirectAfterPostGet(request)})

            elif action == 'change':
                credencial = model.todos.get(pk=int(request.POST['pk']))
                form = Formulario(request.POST, instance=credencial)
                if not form.is_valid():
                    raise FormError(form)
                form.save()
                invalidar_cache_credencial(form.instance.clave, form.instance.empresa)
                log('Modificó la credencial {}'.format(form.instance.clave), request, 'change')
                messages.success(request, 'Credencial actualizada.')
                res_json.append({'error': False, 'to': redirectAfterPostGet(request)})

            elif action == 'probar':
                empresa_id = request.POST.get('empresa_id') or ''
                res_json.append(_probar_integracion(
                    request.POST.get('aseguradora') or 'VIDA_BUENA_AM',
                    int(empresa_id) if empresa_id.isdigit() else None))

            elif action == 'delete':
                credencial = model.todos.get(pk=int(request.POST['id']))
                clave, empresa = credencial.clave, credencial.empresa
                credencial.status = False
                credencial.save(request)
                invalidar_cache_credencial(clave, empresa)
                log('Eliminó la credencial {}'.format(clave), request, 'delete')
                messages.success(request, 'Credencial eliminada. Vuelve a usarse la de '
                                          'credenciales.json.')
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
                                 'data': get_template('seguridad/credenciales/form.html').render(data)})
        if action == 'change':
            # Un pk inexistente daba 500 en vez de un aviso.
            try:
                data['pk'] = pk = int(request.GET['pk'])
                instancia = model.todos.get(pk=pk)
            except (model.DoesNotExist, ValueError, KeyError):
                return JsonResponse({'result': False, 'message': 'Registro no encontrado.'},
                                    status=404)
            data['form'] = Formulario(instance=instancia)
            return JsonResponse({'result': True,
                                 'data': get_template('seguridad/credenciales/form.html').render(data)})

    filtros, url_vars = Q(status=True), ''
    criterio = request.GET.get('criterio', '').strip()
    if criterio:
        filtros &= (Q(clave__icontains=criterio) | Q(descripcion__icontains=criterio) |
                    Q(empresa__nombre__icontains=criterio))
        data['criterio'] = criterio
        url_vars += '&criterio=' + criterio

    data['url_vars'] = url_vars
    listado = model.todos.filter(filtros).select_related('empresa')
    paginador(request, listado, 20, data, url_vars)
    return render(request, 'seguridad/credenciales/listado.html', data)
