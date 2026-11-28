# -*- coding: utf-8 -*-
"""Laboratorio de voz de ALMA: el editor de su voz y el banco de pruebas para medirla
(latencia hasta el primer audio, herramientas, tokens y respeto de las reglas).

Todo lo que se edita aquí (voz, textos, instrucciones, parámetros) va al BORRADOR
de la versión del agente (`ia/versiones.py`); "Publicar" crea la versión siguiente y
recién ahí `ia.am.versionado.aplicar` escribe la voz en la fila global
`ConfiguracionVoz` que leen los clientes. Cada bróker la enciende con
`ConfiguracionIAEmpresa.voz_habilitada`.

El motor sale del formulario (modo + credencial), igual que en el cotizador:
- `chatbot`: el MISMO cerebro del chat contesta en modo voz; el navegador escucha y
  habla con su voz gratis, un servidor propio (Edge/Piper) o el TTS de la credencial.
- `live`: si la credencial de voz es un modelo Live, Gemini Live con su propio
  cerebro, conexión directa navegador ↔ Google con un token efímero.

Las conversaciones del laboratorio quedan con etapa `voz` para no mezclarse con las
de clientes.
"""
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import render

from core.funciones import secure_module, solo_administrador
from ia.models import ConfiguracionVoz, ConversacionIA
from ia.voz import laboratorio as lab_voz
from ia.voz.avatares import AGENTE_AM

COTIZACIONES_DE_PRUEBA = 10


def _config_tenant(request):
    from ia.credencial_prueba import config_ia
    return config_ia(request.empresa, request)


def _servicio_bloqueado(request):
    from ia.disponibilidad import servicio_bloqueado
    return servicio_bloqueado(request, exigir_activo=False)


def _perfil_am():
    from ia.am.voz.perfil import PERFIL_AM
    return PERFIL_AM


def _conversacion_lab(request):
    try:
        pk = int(request.POST.get('conversacion_id') or 0)
    except (TypeError, ValueError):
        return None
    return (ConversacionIA.todos.select_related('empresa', 'cotizacion')
            .filter(pk=pk, empresa=request.empresa, etapa='voz', status=True,
                    session_key=request.session.session_key or '').first())


def _cotizaciones_recientes(empresa):
    from cotizador_am.models import CotizacionAM
    lista = []
    qs = (CotizacionAM.todos.filter(empresa=empresa, status=True, planes_cotizados__status=True)
          .distinct().order_by('-pk')[:COTIZACIONES_DE_PRUEBA])
    for cot in qs:
        titular = getattr(cot, 'titular', None)
        nombre = ('%s %s' % (getattr(titular, 'nombres', '') or '',
                             getattr(titular, 'apellidos', '') or '')).strip() if titular else ''
        lista.append({'id': cot.pk, 'texto': '#%s · %s · %s' % (
            cot.pk, nombre.title() or 'Sin nombre', cot.get_tipo_grupo_display())})
    return lista


def _resolver_conversacion_lab(request):
    """Al abrir la llamada (sin handle) crea la conversación del laboratorio sobre la
    cotización elegida (etapa 'voz'); el resto de acciones y la reconexión de Live
    siguen en la misma."""
    from cotizador_am.models import CotizacionAM
    if request.POST.get('action') == 'sesion' and not (request.POST.get('handle') or '').strip():
        try:
            cotizacion = CotizacionAM.todos.get(
                pk=int(request.POST.get('cotizacion_id') or 0), empresa=request.empresa, status=True)
        except (CotizacionAM.DoesNotExist, ValueError, TypeError):
            return None, JsonResponse({'error': True, 'message': 'Elige una cotización.'})
        if not request.session.session_key:
            request.session.save()
        from ia.am.versionado import numero_activo
        conversacion = ConversacionIA(
            empresa=request.empresa, cotizacion=cotizacion, origen='sistema',
            session_key=request.session.session_key or '', etapa='voz', version_agente=numero_activo())
        conversacion.save(request)
        return conversacion, None
    conversacion = _conversacion_lab(request)
    if conversacion is None:
        return None, JsonResponse({'error': True, 'message': 'La llamada de prueba no existe.'}, status=404)
    return conversacion, None


def _vista_voz_lab(conf_prueba):
    """La misma VistaVoz de los clientes de ALMA, con la voz del formulario."""
    from ia.am.voz.vista import _preguntar_por_voz
    from ia.voz.vista import VistaVoz
    return VistaVoz(_perfil_am(), resolver_conversacion=_resolver_conversacion_lab, config_tenant=_config_tenant,
                    servicio_bloqueado=_servicio_bloqueado, preguntar=_preguntar_por_voz,
                    mensaje_inactivo='La empresa no tiene la IA configurada o llegó a su tope de consumo.',
                    prefijo='cotamlab', origen_log='voz_am', pantalla=lambda request: 'laboratorio',
                    nombre_chat='Laboratorio de voz · ALMA', conf_prueba=conf_prueba)


def _guardar_config(request):
    """Voz de ALMA al BORRADOR de la versión. La fila global se escribe al publicar."""
    from ia import versiones
    from ia.am.versionado import AGENTE, conf_del_borrador
    from ia.voz.laboratorio import validar_escucha, validar_voz
    conf = conf_del_borrador(request)
    valores, error = validar_voz(request.POST, conf)
    if error:
        return JsonResponse({'error': True, 'message': error})
    valores.update(validar_escucha(request.POST, conf, AGENTE_AM))
    valores['credencial'] = valores['credencial'] or ''
    valores['umbral_mic'] = str(valores['umbral_mic'])
    versiones.guardar_en_borrador(AGENTE, 'voz', valores, request)
    return JsonResponse({'error': False, 'message': 'Guardado en el borrador. Publica para que lo oigan los clientes.',
                         'config': valores})


def _frase_muestra(config, sin_nombre):
    from ia.am.versionado import texto
    return texto('muestra_lab', nombre=(config.nombre_bot if config else '') or sin_nombre)


@transaction.non_atomic_requests
@login_required
@secure_module
@solo_administrador
def laboratorioVozView(request):
    from ia.am.versionado import AGENTE, conf_del_borrador, texto
    if request.method == 'POST':
        return lab_voz.despachar(
            request, AGENTE, conf_base=lambda: conf_del_borrador(request), crear_vista=_vista_voz_lab,
            guardar_voz=_guardar_config, frase_lab=lambda: _frase_muestra(_config_tenant(request), 'ALMA'),
            frase_ia=lambda: texto('muestra_voz_ia'))

    config = _config_tenant(request)
    data = lab_voz.contexto_pagina(
        request, AGENTE, config, conf_del_borrador(request), ConfiguracionVoz.get_solo(), _perfil_am(),
        _frase_muestra(config, 'ALMA'),
        {'titulo': 'Configuración global',
         'ayuda': 'Se guarda en el borrador; al publicar aplica a todos los brókers que tienen encendida '
                  'la voz en «Asistente por empresa».',
         'donde_hablar': 'en el chat del cotizador', 'rotulo_ejemplo': 'ALMA · EN VIVO',
         'url_traza': '/ia/admin/conversaciones/?etapa=voz',
         'ejemplos': '"¿cuánto cuesta el plan más barato?", "¿mi plan tiene deducible?", '
                     '"¿qué farmacias puedo usar?"',
         'con_cotizacion': True, 'como_quien': 'como un cliente',
         'donde_publica': 'en todos los brókers con la voz encendida',
         'cabecera': lab_voz.cabecera('', 'Asistente de voz · asistencia médica', '/cotizar/',
                                      'Abrir el cotizador', 'fa-heart-pulse')})
    data.update({'titulo': 'Laboratorio de voz', 'cotizaciones': _cotizaciones_recientes(request.empresa)})
    return render(request, 'ia/voz/laboratorio.html', data)
