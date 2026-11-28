# -*- coding: utf-8 -*-
"""Caso de uso: abrir una llamada de Gemini Live sobre la conversación de un agente.

Pide al perfil el prompt de voz y las herramientas, arma el setup de Gemini Live
y emite el token. Lo usan igual el laboratorio y el chat público; la única
diferencia es que el laboratorio puede pisar la configuración global con los
valores del formulario para probarlos antes de guardar.
"""
from ia.voz.constantes import (
    NOMBRES_VOCES, PREFIJO_MS_DEFAULT, SENSIBILIDADES_FIN, SENSIBILIDADES_INICIO, SILENCIO_MS_DEFAULT,
)
from ia.voz.gemini import credencial_de_voz, crear_token_efimero, modelos_live, voz_configurada
from ia.voz.memoria import hay_conversacion_previa


def armar_setup(modelo, prompt, voz=None, silencio_ms=SILENCIO_MS_DEFAULT,
                prefijo_ms=PREFIJO_MS_DEFAULT, sens_inicio=None, sens_fin=None, handle=None, tools=None):
    """Setup de Gemini Live. `sessionResumption` hace que Google mande un
    identificador para retomar la MISMA sesión si la conexión se corta (con
    `handle` se retoma); `contextWindowCompression` evita que una llamada
    larga se corte por tamaño de contexto."""
    deteccion = {'silenceDurationMs': int(silencio_ms), 'prefixPaddingMs': int(prefijo_ms)}
    if sens_inicio in SENSIBILIDADES_INICIO:
        deteccion['startOfSpeechSensitivity'] = sens_inicio
    if sens_fin in SENSIBILIDADES_FIN:
        deteccion['endOfSpeechSensitivity'] = sens_fin
    return {
        'model': 'models/%s' % modelo,
        'generationConfig': {
            'responseModalities': ['AUDIO'],
            'speechConfig': {'voiceConfig': {'prebuiltVoiceConfig': {
                'voiceName': voz if voz in NOMBRES_VOCES else voz_configurada()}}},
        },
        'systemInstruction': {'parts': [{'text': prompt}]},
        'tools': tools or [],
        'realtimeInputConfig': {'automaticActivityDetection': deteccion},
        'inputAudioTranscription': {},
        'outputAudioTranscription': {},
        'sessionResumption': {'handle': handle} if handle else {},
        'contextWindowCompression': {'slidingWindow': {}},
    }


def abrir_sesion_voz(perfil, conversacion, config_tenant, conf, ajustes=None, handle=None, rol='', pantalla=None):
    """Emite el token de una llamada de voz sobre `conversacion`.

    `conf` es la configuración global de voz; `ajustes` (solo el laboratorio) pisa
    sus valores para probar antes de guardar. `handle` (reconexión) retoma la
    sesión de Google anterior: no se vuelve a saludar. Devuelve el dict para el
    navegador o lanza ValueError con un mensaje para mostrar."""
    from ia.red.urls import get_voz_gemini_ws_url
    from ia.asesor import datos_asesor
    valores = conf.como_dict()
    valores.update({k: v for k, v in (ajustes or {}).items() if v not in (None, '')})

    cred = credencial_de_voz(conf, valores.get('credencial'))
    if cred is None:
        raise ValueError('No hay una credencial de IA de voz asignada. Créala en API Keys con uso '
                         '"Asistente de voz" y elígela en el Laboratorio de voz.')
    api_key = cred.api_key
    modelo = (cred.modelo or '').strip()
    if modelo not in modelos_live(api_key):
        raise ValueError('El modelo "%s" de la credencial %s no admite voz en vivo.' % (modelo, cred.nombre))

    def _entero(clave, defecto, minimo, maximo):
        try:
            return min(maximo, max(minimo, int(valores.get(clave))))
        except (TypeError, ValueError):
            return defecto

    nombre_bot = perfil.nombre_bot(config_tenant)
    prompt = perfil.prompt_voz(conversacion, nombre_bot, datos_asesor(conversacion.empresa), rol)
    setup = armar_setup(
        modelo, prompt, voz=valores['voz'],
        silencio_ms=_entero('silencio_ms', SILENCIO_MS_DEFAULT, 200, 3000),
        prefijo_ms=_entero('prefijo_ms', PREFIJO_MS_DEFAULT, 0, 1000),
        sens_inicio=valores.get('sens_inicio'), sens_fin=valores.get('sens_fin'),
        handle=(handle or '').strip()[:500] or None, tools=perfil.declaraciones_tools())
    token = crear_token_efimero(api_key, setup)
    temas = perfil.temas_sugeridos(conversacion, pantalla=pantalla)
    if handle:
        saludo = ''
    else:
        saludo = perfil.disparador_saludo(temas, continuar=hay_conversacion_previa(conversacion))
    return {
        'conversacion_id': conversacion.pk,
        'ws_url': get_voz_gemini_ws_url() + '?access_token=' + token,
        'modelo': modelo,
        'credencial_id': cred.pk,
        'saludo': saludo,
        'sugerencias': temas,
        'chars_prompt': len(prompt),
        'nombre_bot': nombre_bot,
        'estilo_avatar': valores.get('estilo_avatar') or 'asistente',
        'ajustes': {
            'silencio_ms': _entero('silencio_ms', SILENCIO_MS_DEFAULT, 200, 3000),
            'umbral_mic': float(valores.get('umbral_mic') or 0.02),
            'corte_local': str(valores.get('corte_local')).lower() in ('true', '1', 'on'),
            'inactividad_min': _entero('inactividad_min', 3, 1, 30),
        },
    }
