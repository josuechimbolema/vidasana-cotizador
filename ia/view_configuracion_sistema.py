# -*- coding: utf-8 -*-
"""Configuración del motor de IA a nivel SISTEMA.

Vivía como una pestaña de Seguridad → Configuración del Sistema, mezclada con la
identidad gráfica y los respaldos. No pertenece ahí: son los endpoints del motor
de IA, y quien los toca trabaja en Asistente IA, no en la marca del sitio.

Qué NO se configura acá, para no confundir:
  - Las llaves de los proveedores → «ApiKeys IA» (`CredencialIA`).
  - Qué bróker tiene asistente, y si usa una llave propia → «Asistente por empresa».
Acá van las URLs de los servicios, la tarifa de Ollama y qué llave del pool es la
global del chatbot y cuál la de embeddings: son del sistema entero, no de un bróker.
"""
import sys
from datetime import date

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import render

from core.custom_models import FormError
from core.funciones import addData, log, secure_module, solo_administrador
from core.funciones_adicionales import salva_logs
from ia.models import CredencialIA
from seguridad.models import Configuracion

# Los mismos campos que tenía la pestaña. Se declaran acá para que agregar un
# proveedor nuevo sea tocar una sola lista.
CAMPOS_IA = [
    'ia_tika_url', 'ia_gemini_url', 'ia_deepseek_url', 'ia_huawei_maas_url',
    'ia_ollama_url', 'ia_ollama_precio_entrada', 'ia_ollama_precio_salida',
    'ia_voz_edge_url', 'ia_voz_piper_url', 'ia_voz_whisper_url',
    'ia_voz_gemini_api_url', 'ia_voz_gemini_ws_url', 'ia_lado_boton_chat_am',
]

SECCIONES_IA = (
    ('Servidores', 'fa-server', ('ia_tika_url', 'ia_gemini_url', 'ia_ollama_url',
                                 'ia_deepseek_url', 'ia_huawei_maas_url')),
    ('Tarifa de Ollama (USD por 1M tokens)', 'fa-coins',
     ('ia_ollama_precio_entrada', 'ia_ollama_precio_salida')),
    ('Servicios de voz (texto a voz: Edge, Piper · voz a texto: Whisper)', 'fa-microphone',
     ('ia_voz_edge_url', 'ia_voz_piper_url', 'ia_voz_whisper_url',
      'ia_voz_gemini_api_url', 'ia_voz_gemini_ws_url')),
    ('Botón del chat', 'fa-comment-dots', ('ia_lado_boton_chat_am',)),
)


class ConfiguracionIASistemaForm(forms.ModelForm):
    class Meta:
        model = Configuracion
        fields = CAMPOS_IA

    def __init__(self, *args, **kwargs):
        kwargs.pop('request', None)
        super().__init__(*args, **kwargs)
        for nombre, campo in self.fields.items():
            campo.required = False
            clases = set((campo.widget.attrs.get('class') or '').split())
            clases.add('form-control')
            campo.widget.attrs['class'] = ' '.join(sorted(clases))
            campo.widget.attrs['col'] = '6'


@login_required
@secure_module
@solo_administrador
def configuracionIASistemaView(request):
    confi = Configuracion.objects.first()
    if confi is None:
        confi = Configuracion()
        confi.save()

    data = {
        'titulo': 'IA del sistema',
        'descripcion': 'Endpoints de los servicios de IA y la tarifa de Ollama. '
                       'Las llaves de cada proveedor se cargan en ApiKeys IA.',
        'modulo': 'Asistente IA',
        'ruta': request.path,
        'fecha': str(date.today()),
    }
    addData(request, data)

    if request.method == 'POST':
        res_json = []
        action = (request.POST.get('action') or '').strip()
        if action == 'version_guardar_seccion':
            # Parámetros del asistente: guardar publica una versión nueva del agente.
            from ia.versiones_vista import guardar_parametros_agente
            return guardar_parametros_agente(request)
        try:
            with transaction.atomic():
                if action == 'change':
                    form = ConfiguracionIASistemaForm(request.POST, instance=confi)
                    if not form.is_valid():
                        raise FormError(form)
                    form.save()
                    _guardar_credencial_embeddings(request)
                    _guardar_credencial_chatbot(request)
                    log('Modificó la configuración de IA del sistema', request, 'change')
                    messages.success(request, 'Configuración guardada.')
                    res_json.append({'error': False})
                else:
                    res_json.append({'error': True, 'message': 'Acción no reconocida.'})
        except ValueError as ex:
            res_json.append({'error': True, 'message': str(ex)})
        except FormError as ex:
            res_json.append(ex.dict_error)
        except Exception as ex:
            salva_logs(request, __file__, request.method, action, type(ex).__name__,
                       'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
            res_json.append({'error': True, 'message': 'Intente nuevamente'})
        return JsonResponse(res_json, safe=False)

    data['pk'] = confi.pk
    data['form'] = form = ConfiguracionIASistemaForm(instance=confi)
    data['secciones'] = [(titulo, icono, [form[c] for c in campos])
                         for titulo, icono, campos in SECCIONES_IA]
    from ia.models import USO_CREDENCIAL_CHOICES
    llaves = CredencialIA.objects.filter(status=True).order_by('nombre')
    data['llaves_por_uso'] = [(etiqueta, [k for k in llaves if k.uso == valor])
                              for valor, etiqueta in USO_CREDENCIAL_CHOICES]
    from ia.versiones_vista import parametros_de_agentes
    data['agentes_parametros'] = parametros_de_agentes(request)
    # La llave con la que se vectorizan los RAG. Se elige acá y no en cada RAG porque
    # es una decisión del sistema: la misma sirve para todas las bases.
    from ia.constantes.proveedores import PROVEEDORES_CON_EMBEDDINGS
    from ia.models import USO_EMBEDDINGS
    data['credenciales_embeddings'] = CredencialIA.objects.filter(
        status=True, activo=True, proveedor__in=PROVEEDORES_CON_EMBEDDINGS, uso=USO_EMBEDDINGS,
    ).exclude(api_key='').order_by('nombre')
    elegida = CredencialIA.objects.filter(
        status=True, predeterminada_embeddings=True).first()
    data['credencial_embeddings_id'] = elegida.pk if elegida else ''
    from ia.models import USO_CHATBOT
    data['credenciales_chatbot'] = [k for k in CredencialIA.objects.filter(
        status=True, activo=True, uso=USO_CHATBOT).order_by('nombre') if k.credenciales_completas()]
    marcada = CredencialIA.objects.filter(status=True, predeterminada_chatbot=True).first()
    data['credencial_chatbot_id'] = marcada.pk if marcada else ''
    data['chatbot_global'] = CredencialIA.chatbot_global()
    return render(request, 'ia/configuracion_sistema/form.html', data)


def _guardar_credencial_embeddings(request):
    """Marca UNA sola ApiKey como la de embeddings; el resto se desmarca.

    Se valida que el proveedor tenga embeddings: marcar una que no los tenga es
    exactamente el error que esto viene a evitar — Ollama Cloud proxea chat y
    responde 404 en /v1/embeddings, y la construcción del RAG moría ahí.
    """
    from ia.constantes.proveedores import PROVEEDORES_CON_EMBEDDINGS
    from ia.models import CredencialIA

    valor = (request.POST.get('credencial_embeddings') or '').strip()
    CredencialIA.objects.filter(predeterminada_embeddings=True).update(
        predeterminada_embeddings=False)
    if not valor.isdigit():
        return
    k = CredencialIA.objects.filter(pk=int(valor), status=True, activo=True).first()
    if k is None:
        raise ValueError('Esa ApiKey ya no existe o está desactivada.')
    if k.proveedor not in PROVEEDORES_CON_EMBEDDINGS:
        raise ValueError('«%s» es de un proveedor sin embeddings: no puede vectorizar '
                         'las bases de conocimiento.' % k.nombre)
    if not (k.api_key or '').strip():
        raise ValueError('«%s» no tiene API Key cargada.' % k.nombre)
    k.predeterminada_embeddings = True
    k.save(update_fields=['predeterminada_embeddings'])


def _guardar_credencial_chatbot(request):
    """Marca UNA sola ApiKey como la global del chatbot; el resto se desmarca. Vacío =
    el sistema toma la primera de chatbot activa y completa."""
    from ia.models import CredencialIA, USO_CHATBOT

    valor = (request.POST.get('credencial_chatbot') or '').strip()
    CredencialIA.objects.filter(predeterminada_chatbot=True).update(predeterminada_chatbot=False)
    if not valor.isdigit():
        return
    k = CredencialIA.objects.filter(pk=int(valor), status=True, activo=True, uso=USO_CHATBOT).first()
    if k is None:
        raise ValueError('Esa ApiKey de chatbot ya no existe o está desactivada.')
    if not k.credenciales_completas():
        raise ValueError('«%s» está incompleta: cárguele la API Key antes de usarla.' % k.nombre)
    k.predeterminada_chatbot = True
    k.save(update_fields=['predeterminada_chatbot'])
