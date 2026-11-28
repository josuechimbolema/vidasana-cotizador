# -*- coding: utf-8 -*-
"""Versiones de ALMA (agente 'asistencia_medica'): qué se versiona y cómo se lee.
El núcleo (borrador, publicar, activar, caché) está en `ia/versiones.py`.

Secciones editables (los `defecto` son los valores de fábrica, los que antes
estaban fijos en el código):
- textos: saludos y mensajes de servicio que ve el cliente en el chat (y en la voz).
- prompt: instrucciones que el bróker AGREGA al prompt (van en el cierre; las
  reglas de seguridad siguen en el código).
- parametros: temperatura, historial, largo de la pregunta, tope de la respuesta
  hablada y la transcripción (modelo y vocabulario).

El nombre del asistente es por empresa (`ConfiguracionIAEmpresa.nombre_bot`) y NO
se versiona: en los textos se escribe {nombre}.
"""
from ia.am import prompts as _p
from ia.am.voz.perfil import TEXTO_MUESTRA_VOZ, VOCABULARIO_TRANSCRIPCION
from ia.versiones import LectorVersion
from ia.versiones_chat import TEXTOS_VOZ, secciones_chat
from ia.versiones_chat import mensajes_por_causa as _mensajes_por_causa
from ia.voz.constantes import TOPE_SALIDA_VOZ

AGENTE = 'asistencia_medica'

SECCIONES = secciones_chat(
    muestra_lab='Hola, soy {nombre}. Le ayudo a elegir su plan de asistencia médica.',
    muestra_voz_ia=TEXTO_MUESTRA_VOZ, prompts=_p, max_historial=_p.MAX_HISTORIAL_MENSAJES,
    tope_salida_voz=TOPE_SALIDA_VOZ, vocabulario=VOCABULARIO_TRANSCRIPCION,
    ayuda_vocabulario='Una palabra o frase por línea. Se suman los planes y aseguradoras de la cotización.')

SECCIONES_PROPIAS = ('voz',)

_LECTOR = LectorVersion(AGENTE)

valor = _LECTOR.valor
texto = _LECTOR.texto
parametro = _LECTOR.parametro
bloque_instrucciones = _LECTOR.bloque_instrucciones
numero_activo = _LECTOR.numero_activo


def mensajes_por_causa():
    return _mensajes_por_causa(_LECTOR)


def textos_voz():
    """Textos de la ventana de voz del cotizador."""
    return _LECTOR.textos(*TEXTOS_VOZ)


def conf_del_borrador(request=None):
    """ConfiguracionVoz en memoria con la voz del BORRADOR (lo que muestra el
    formulario del laboratorio). Vacío en voz_servidor/voz_navegador/credencial
    también se muestra vacío (con_valores lo trataría como "usar el global")."""
    import copy
    from ia import versiones
    from ia.models import ConfiguracionVoz
    conf = ConfiguracionVoz.get_solo()
    voz = (versiones.datos_borrador(AGENTE, request).get('voz') or {})
    copia = conf.con_valores(voz)
    for campo in ('voz_servidor', 'voz_navegador'):
        if voz.get(campo) == '':
            setattr(copia, campo, '')
    if 'credencial' in voz and voz['credencial'] in (None, ''):
        copia.credencial_id = None
        copia._state = copy.copy(conf._state)
        copia._state.fields_cache = {}
    return copia


def capturar():
    """Lo que hoy está guardado (para la v1): la voz global."""
    from ia.models import ConfiguracionVoz
    return {'voz': ConfiguracionVoz.get_solo().como_dict()}


_CAMPOS_VOZ = ('activo_cotizador', 'estilo_avatar', 'rotulo_en_vivo', 'modo', 'credencial', 'voz',
               'voz_navegador', 'voz_servidor', 'silencio_ms', 'prefijo_ms', 'sens_inicio', 'sens_fin',
               'umbral_mic', 'corte_local', 'inactividad_min', 'transcripcion', 'idioma_escucha')


def aplicar(datos):
    """Escribe la voz de la versión en la fila global ConfiguracionVoz (los mismos
    campos que guarda el laboratorio). `agentes` no se toca."""
    from decimal import Decimal, InvalidOperation
    from ia.models import ConfiguracionVoz
    voz = (datos or {}).get('voz') or {}
    if not voz:
        return
    conf = ConfiguracionVoz.get_solo()
    for campo in _CAMPOS_VOZ:
        if campo not in voz:
            continue
        v = voz[campo]
        if campo == 'credencial':
            conf.credencial = _credencial(v)
        elif campo == 'umbral_mic':
            try:
                conf.umbral_mic = Decimal(str(v)).quantize(Decimal('0.001'))
            except (InvalidOperation, TypeError, ValueError):
                continue
        elif campo in ('activo_cotizador', 'corte_local'):
            setattr(conf, campo, v if isinstance(v, bool) else str(v).lower() in ('true', '1', 'si', 'sí'))
        elif campo in ('silencio_ms', 'prefijo_ms', 'inactividad_min'):
            try:
                setattr(conf, campo, int(v))
            except (TypeError, ValueError):
                continue
        else:
            setattr(conf, campo, '' if v is None else v)
    conf.guardar(request=None)


def _credencial(pk):
    if pk in (None, ''):
        return None
    from ia.models import CredencialIA
    from ia.voz.gemini import credencial_de_voz
    try:
        pk = int(pk)
    except (TypeError, ValueError):
        return None
    return credencial_de_voz(None, pk) or CredencialIA.objects.filter(pk=pk).first()
