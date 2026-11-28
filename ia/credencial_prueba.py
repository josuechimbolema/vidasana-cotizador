# -*- coding: utf-8 -*-
"""API Key del chatbot elegida en un laboratorio de voz para probar.

El laboratorio (solo administradores de IA) la fija en el request con
`fijar_desde_post`; los motores de chat piden su configuración con
`config_ia(empresa, request)`. Sin credencial de prueba es la configuración del
entorno tal cual; con ella, una copia EN MEMORIA que nunca se guarda (si el
entorno no tiene IA configurada, una nueva sin guardar). Vive en el request, no
en un hilo, porque la respuesta del chat sale en streaming después de la vista.
"""
import copy

CAMPO_POST = 'credencial_chatbot'


def fijar_desde_post(request):
    """Lee la credencial de chatbot del formulario del laboratorio (vacío = la del entorno)."""
    from ia.models import CredencialIA, USO_CHATBOT
    pk = request.POST.get(CAMPO_POST) or ''
    request.credencial_ia_prueba = CredencialIA.objects.filter(
        pk=int(pk), status=True, activo=True, uso=USO_CHATBOT).first() if pk.isdigit() else None
    return request.credencial_ia_prueba


def config_ia(empresa, request=None):
    """ConfiguracionIAEmpresa de la empresa, o la copia con la credencial de prueba del laboratorio."""
    from ia.models import ConfiguracionIAEmpresa
    config = ConfiguracionIAEmpresa.todos.filter(empresa=empresa, status=True).first() if empresa else None
    cred = getattr(request, 'credencial_ia_prueba', None)
    if cred is None:
        return config
    if config is None:
        config = ConfiguracionIAEmpresa(empresa=empresa, nombre_bot='')
    config = config_con_credencial(config, cred)
    config.activo = True
    return config


def config_con_credencial(config, cred):
    """Copia de la configuración con otra credencial (laboratorio o respaldo del
    failover) que nunca se guarda: la fila del entorno queda como estaba."""
    config = copy.copy(config)
    config._state = copy.copy(config._state)
    config._state.fields_cache = dict(config._state.fields_cache)
    config.credencial = cred
    config.save = _no_guardar
    return config


def _no_guardar(*args, **kwargs):
    """La configuración de prueba no se guarda nunca."""
    return None


def credenciales_chatbot():
    from ia.models import CredencialIA, USO_CHATBOT
    return list(CredencialIA.objects.filter(status=True, activo=True, uso=USO_CHATBOT)
                .order_by('nombre'))
