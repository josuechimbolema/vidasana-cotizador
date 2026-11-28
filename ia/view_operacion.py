# -*- coding: utf-8 -*-
"""Operación IA: lo que necesita la mano de un administrador para que el motor siga sano.

- Conocimiento editorial: las propuestas pregunta/respuesta/fuente (las crea un 👍 de
  un cliente o el administrador) y su aprobación. Solo lo aprobado entra al RAG
  general que usan todos los brókers; aprobar o retirar encola su reconstrucción.
- Cola de trabajos: el estado de `TrabajoIA`, los workers y el reintento de un fallido.
- Tarifas: el precio vigente por modelo con su fecha y fuente (`TarifaIA`).
"""
import sys
from datetime import date

from django import forms
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone

from core.custom_models import FormError
from core.funciones import addData, log, paginador, secure_module, solo_administrador
from core.funciones_adicionales import salva_logs
from ia.models import ConocimientoEditorialIA, ESTADO_EDITORIAL_CHOICES, ESTADO_TRABAJO_CHOICES, TarifaIA, TrabajoIA

SECCIONES = (
    ('editorial', 'Conocimiento editorial', 'fa-book-medical'),
    ('trabajos', 'Cola de trabajos', 'fa-list-check'),
    ('tarifas', 'Tarifas', 'fa-coins'),
)
PROVEEDORES_TARIFA = ('gemini', 'openai', 'claude', 'ollama', 'deepseek', 'huawei')


class EditorialIAForm(forms.ModelForm):
    class Meta:
        model = ConocimientoEditorialIA
        fields = ('pregunta', 'respuesta', 'fuente')
        widgets = {k: forms.Textarea(attrs={'rows': 3, 'class': 'form-control'})
                   for k in ('pregunta', 'respuesta', 'fuente')}


class TarifaIAForm(forms.ModelForm):
    class Meta:
        model = TarifaIA
        fields = ('proveedor', 'modelo', 'region', 'vigente_desde', 'entrada', 'salida',
                  'cache_lectura', 'cache_escritura_5m', 'cache_escritura_1h', 'fuente')
        widgets = {'vigente_desde': forms.DateInput(attrs={'type': 'date'})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            campo.widget.attrs.setdefault('class', 'form-control')

    def clean(self):
        datos = super().clean()
        proveedor = (datos.get('proveedor') or '').strip().lower()
        proveedor = {'anthropic': 'claude', 'google': 'gemini', 'open ai': 'openai'}.get(proveedor, proveedor)
        if proveedor not in PROVEEDORES_TARIFA:
            self.add_error('proveedor', 'Use %s.' % ', '.join(PROVEEDORES_TARIFA))
        datos['proveedor'] = proveedor
        datos['region'] = (datos.get('region') or 'global').strip().lower()
        datos['modelo'] = (datos.get('modelo') or '').strip()
        for campo in ('entrada', 'salida', 'cache_lectura', 'cache_escritura_5m', 'cache_escritura_1h'):
            if datos.get(campo) is not None and datos[campo] < 0:
                self.add_error(campo, 'La tarifa no puede ser negativa.')
        return datos


@login_required
@secure_module
@solo_administrador
def operacionIAView(request):
    data = {
        'titulo': 'Operación IA',
        'descripcion': 'Conocimiento que se aprueba para todos los brókers, la cola de trabajos '
                       'del motor y las tarifas vigentes.',
        'modulo': 'Asistente IA',
        'ruta': request.path,
        'fecha': str(date.today()),
    }
    addData(request, data)

    if request.method == 'POST':
        res_json = []
        action = (request.POST.get('action') or '').strip()
        try:
            with transaction.atomic():
                if action == 'add_editorial':
                    form = EditorialIAForm(request.POST)
                    if not form.is_valid():
                        raise FormError(form)
                    propuesta = form.save(commit=False)
                    propuesta.ramo = 'am'
                    propuesta.save(request)
                    log('Propuso conocimiento editorial #%s' % propuesta.pk, request, 'add')
                    res_json.append({'error': False, 'reload': True})

                elif action in ('aprobar', 'rechazar', 'retirar'):
                    propuesta = ConocimientoEditorialIA.objects.select_for_update().get(
                        pk=int(request.POST.get('pk') or 0), status=True)
                    if action == 'retirar' and propuesta.estado != 'aprobado':
                        raise ValueError('Solo se puede retirar contenido aprobado.')
                    if action != 'retirar' and propuesta.estado != 'pendiente':
                        raise ValueError('Esta propuesta ya fue revisada. Registre una nueva para corregirla.')
                    motivo = (request.POST.get('motivo') or '').strip()
                    if not motivo:
                        raise ValueError('Indique el motivo y la fuente que verificó.')
                    propuesta.estado = 'aprobado' if action == 'aprobar' else 'rechazado'
                    propuesta.revisado_por = request.user
                    propuesta.revisado_en = timezone.now()
                    propuesta.motivo = motivo[:2000]
                    propuesta.revision += 1
                    propuesta.save(request)
                    if action in ('aprobar', 'retirar'):
                        from ia.am.rag import RAG_AM
                        from ia.models import RagAseguradora
                        from ia.operacion.cola import despachar
                        general = RagAseguradora.get_general()
                        if general is None:
                            general = RagAseguradora(es_general=True)
                            general.save(request)
                        despachar(RAG_AM.TAREA, general.pk, {'id': general.pk})
                    log('%s el conocimiento editorial #%s' % (
                        {'aprobar': 'Aprobó', 'rechazar': 'Rechazó', 'retirar': 'Retiró'}[action], propuesta.pk),
                        request, 'change')
                    res_json.append({'error': False, 'reload': True})

                elif action == 'reintentar':
                    actualizado = TrabajoIA.objects.filter(
                        pk=int(request.POST.get('pk') or 0), status=True, estado='fallido').update(
                        estado='pendiente', intentos=0, disponible=timezone.now(), terminado=None, error='')
                    if not actualizado:
                        raise ValueError('Solo se pueden reintentar trabajos fallidos.')
                    log('Reintentó el trabajo IA #%s' % request.POST.get('pk'), request, 'change')
                    res_json.append({'error': False, 'reload': True})

                elif action == 'add_tarifa':
                    form = TarifaIAForm(request.POST)
                    if not form.is_valid():
                        raise FormError(form)
                    tarifa = form.save(commit=False)
                    tarifa.save(request)
                    log('Registró la tarifa IA %s' % tarifa, request, 'add')
                    res_json.append({'error': False, 'reload': True})

                else:
                    raise ValueError('Acción no reconocida.')
        except ConocimientoEditorialIA.DoesNotExist:
            res_json.append({'error': True, 'message': 'La propuesta ya no existe.'})
        except ValueError as ex:
            res_json.append({'error': True, 'message': str(ex)})
        except FormError as ex:
            res_json.append(ex.dict_error)
        except Exception as ex:
            salva_logs(request, __file__, request.method, action, type(ex).__name__,
                       'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
            res_json.append({'error': True, 'message': 'Intente nuevamente'})
        return JsonResponse(res_json, safe=False)

    seccion = request.GET.get('seccion') or 'editorial'
    if seccion not in dict((s[0], s) for s in SECCIONES):
        seccion = 'editorial'
    estado = (request.GET.get('estado') or '').strip()
    data['secciones'] = SECCIONES
    data['seccion'] = seccion
    data['estado'] = estado
    url_vars = '&seccion=%s' % seccion

    if seccion == 'editorial':
        listado = ConocimientoEditorialIA.objects.filter(status=True).select_related('revisado_por')
        if estado in dict(ESTADO_EDITORIAL_CHOICES):
            listado = listado.filter(estado=estado)
            url_vars += '&estado=' + estado
        data['estados'] = ESTADO_EDITORIAL_CHOICES
        data['pendientes'] = ConocimientoEditorialIA.objects.filter(status=True, estado='pendiente').count()
        data['form'] = EditorialIAForm()
    elif seccion == 'trabajos':
        from ia.operacion.operacion import salud_cola
        listado = TrabajoIA.objects.filter(status=True).select_related('empresa')
        if estado in dict(ESTADO_TRABAJO_CHOICES):
            listado = listado.filter(estado=estado)
            url_vars += '&estado=' + estado
        data['estados'] = ESTADO_TRABAJO_CHOICES
        data['salud'] = salud_cola()
    else:
        listado = TarifaIA.objects.filter(status=True)
        data['form'] = TarifaIAForm(initial={'region': 'global', 'vigente_desde': date.today()})

    data['url_vars'] = url_vars
    paginador(request, listado, 20, data, url_vars)
    return render(request, 'ia/operacion/listado.html', data)
