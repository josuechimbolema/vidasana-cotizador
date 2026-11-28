# -*- coding: utf-8 -*-
"""Mantenimiento del catálogo de modelos LLM: tarifas y disponibilidad, sin deploy.

La tabla `ia.ModeloLLM` manda sobre los dicts de `ia/constantes/`. Acá se corrige un
precio que el proveedor cambió, se da de alta un modelo nuevo o se saca del selector
uno que el proveedor retiró — y el cálculo de consumo lo toma al instante.
"""
import sys
from collections import Counter, OrderedDict

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import render
from django.template.loader import get_template

from core.custom_models import FormError
from core.funciones import (addData, log, redirectAfterPostGet, secure_module,
                            solo_administrador)
from core.funciones_adicionales import salva_logs

from .constantes.proveedores import DOCS_PRECIOS_PROVEEDOR, PROVEEDOR_IA_CHOICES
from .forms import ModeloLLMForm
from .funciones.catalogo_llm import invalidar_cache_catalogo
from .models import CredencialIA, ModeloLLM

MOSTRAR_CHOICES = (
    ('', 'Todos'),
    ('selector', 'Solo los del selector'),
    ('embeddings', 'Solo embeddings'),
    ('sin_tarifa', 'Sin tarifa cargada'),
)


@login_required
@secure_module
@solo_administrador
def catalogoLLMView(request):
    data = {
        'titulo': 'Catálogo LLM',
        'descripcion': 'Modelos y tarifas por 1M de tokens, editables al instante.',
        'modulo': 'Asistente IA',
        'ruta': request.path,
    }
    addData(request, data)
    model, Formulario = ModeloLLM, ModeloLLMForm

    if request.method == 'POST':
        res_json = []
        action = request.POST['action']
        try:
            if action == 'add':
                form = Formulario(request.POST)
                if not form.is_valid():
                    raise FormError(form)
                form.save()
                invalidar_cache_catalogo()
                log('Registró el modelo LLM {}'.format(form.instance.clave), request, 'add')
                messages.success(request, 'Modelo agregado al catálogo. La tarifa ya está viva.')
                res_json.append({'error': False, 'to': redirectAfterPostGet(request)})

            elif action == 'change':
                modelo = model.objects.get(pk=int(request.POST['pk']), status=True)
                form = Formulario(request.POST, instance=modelo)
                if not form.is_valid():
                    raise FormError(form)
                form.save()
                invalidar_cache_catalogo()
                log('Modificó el modelo LLM {}'.format(form.instance.clave), request, 'change')
                messages.success(request, 'Modelo actualizado. La tarifa nueva ya está viva.')
                res_json.append({'error': False, 'to': redirectAfterPostGet(request)})

            elif action == 'selector':
                modelo = model.objects.get(pk=int(request.POST['id']), status=True)
                modelo.en_selector = not modelo.en_selector
                modelo.save(request)
                invalidar_cache_catalogo()
                estado = 'visible en' if modelo.en_selector else 'oculto del'
                log('Dejó {} el selector el modelo {}'.format(estado, modelo.clave),
                    request, 'change')
                messages.success(request, '«{}» ahora está {} selector.'.format(
                    modelo.clave, estado))
                res_json.append({'error': False})

            elif action == 'delete':
                modelo = model.objects.get(pk=int(request.POST['id']), status=True)
                en_uso = CredencialIA.objects.filter(status=True, modelo=modelo.clave).count()
                if en_uso:
                    raise ValueError('Lo usan {} ApiKey(s): cambiales el modelo primero.'.format(en_uso))
                clave = modelo.clave
                modelo.status = False
                modelo.en_selector = False
                modelo.save(request)
                invalidar_cache_catalogo()
                log('Dio de baja el modelo LLM {}'.format(clave), request, 'delete')
                messages.success(request, 'Modelo dado de baja. Si el código trae su tarifa '
                                          'semilla, esa vuelve a responder.')
                res_json.append({'error': False})

        except model.DoesNotExist:
            res_json.append({'error': True, 'message': 'El modelo no existe.'})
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
                                 'data': get_template('ia/catalogo_llm/form.html').render(data)})
        if action == 'change':
            # Un pk inexistente daba 500 en vez de un aviso.
            try:
                data['pk'] = pk = int(request.GET['pk'])
                instancia = model.objects.get(pk=pk, status=True)
            except (model.DoesNotExist, ValueError, KeyError):
                return JsonResponse({'result': False, 'message': 'Registro no encontrado.'},
                                    status=404)
            data['form'] = Formulario(instance=instancia)
            return JsonResponse({'result': True,
                                 'data': get_template('ia/catalogo_llm/form.html').render(data)})

    filtros, url_vars = Q(status=True), ''
    criterio = request.GET.get('criterio', '').strip()
    if criterio:
        filtros &= (Q(clave__icontains=criterio) | Q(etiqueta__icontains=criterio) |
                    Q(notas__icontains=criterio))
        data['criterio'] = criterio
        url_vars += '&criterio=' + criterio

    proveedor = request.GET.get('proveedor', '').strip()
    if proveedor.isdigit():
        filtros &= Q(proveedor=int(proveedor))
        data['proveedor'] = int(proveedor)
        url_vars += '&proveedor=' + proveedor

    mostrar = request.GET.get('mostrar', '').strip()
    if mostrar == 'selector':
        filtros &= Q(en_selector=True)
    elif mostrar == 'embeddings':
        filtros &= Q(es_embedding=True)
    elif mostrar == 'sin_tarifa':
        filtros &= Q(precio_entrada__isnull=True)
    if mostrar:
        data['mostrar'] = mostrar
        url_vars += '&mostrar=' + mostrar

    listado = list(model.objects.filter(filtros).order_by('orden', 'clave'))

    # Cuántas ApiKeys apuntan a cada modelo: sacar del selector algo que se está usando
    # deja a esa credencial con un modelo que ya no se ofrece.
    usos = Counter(CredencialIA.objects.filter(status=True).exclude(modelo='')
                   .values_list('modelo', flat=True))
    for fila in listado:
        fila.keys_uso = usos.get(fila.clave, 0)

    # Agrupado por proveedor, con el link a la documentación oficial de precios de cada
    # uno: el precio se copia de la fuente, no de memoria.
    nombres = dict(PROVEEDOR_IA_CHOICES)
    grupos = OrderedDict()
    for fila in listado:
        clave_grupo = (nombres.get(fila.proveedor, 'Sin proveedor'), fila.proveedor)
        grupos.setdefault(clave_grupo, []).append(fila)
    data['grupos_catalogo'] = [
        {
            'nombre': nombre,
            'proveedor_id': pid,
            'url_precios': (DOCS_PRECIOS_PROVEEDOR.get(pid) or ('', '', ''))[1],
            'verificado': (DOCS_PRECIOS_PROVEEDOR.get(pid) or ('', '', ''))[2],
            'filas': filas,
        }
        for (nombre, pid), filas in sorted(
            grupos.items(), key=lambda kv: (kv[0][0] == 'Sin proveedor', kv[0][0]))
    ]

    base = model.objects.filter(status=True)
    data['resumen'] = {
        'total': base.count(),
        'en_selector': base.filter(en_selector=True).count(),
        'embeddings': base.filter(es_embedding=True).count(),
        'sin_tarifa': base.filter(precio_entrada__isnull=True).count(),
    }
    data['proveedores'] = PROVEEDOR_IA_CHOICES
    data['mostrar_choices'] = MOSTRAR_CHOICES
    data['listado'] = listado
    data['url_vars'] = url_vars
    return render(request, 'ia/catalogo_llm/listado.html', data)
