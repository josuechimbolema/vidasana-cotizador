# -*- coding: utf-8 -*-
"""URLs de servicios externos del módulo IA (Tika, Huawei MaaS, DeepSeek,
Gemini, Ollama).

Aquí NO hay URLs quemadas. El valor EFECTIVO se resuelve por prioridad:
  1. Campo en Configuración del Sistema (tab "Configuración IA", seguridad.Configuracion).
  2. Clave en credenciales.json (solo Tika y Huawei, compat histórica).
  3. El `default=` del campo en el modelo seguridad.Configuracion
     (única fuente de verdad de los defaults del sistema).
Usar SIEMPRE los get_*() — no leer los campos del modelo directo.
"""


def _leer_credencial(clave, default=''):
    """Lee una clave de credenciales.json (mismo archivo que carga settings).
    Nunca lanza: si el archivo/clave no existe devuelve el default."""
    import json
    import os
    try:
        from django.conf import settings
        with open(os.path.join(settings.BASE_DIR, 'credenciales.json')) as f:
            return json.load(f).get(clave, default) or default
    except Exception:
        return default


def _url_configuracion(campo):
    """Lee un campo URL del registro Configuracion (seguridad). '' si no hay
    registro/valor. Nunca lanza (la tabla puede no existir durante migraciones)."""
    try:
        from seguridad.models import Configuracion
        confi = Configuracion.objects.only('id', campo).first()
        return ((getattr(confi, campo, '') or '').strip()) if confi else ''
    except Exception:
        return ''


def _default_modelo(campo):
    """Default declarado en el campo del modelo Configuracion (no toca la BD).
    Nunca lanza."""
    try:
        from seguridad.models import Configuracion
        return (Configuracion._meta.get_field(campo).default or '').strip()
    except Exception:
        return ''


def _resolver_url_ia(campo_config, clave_credencial=''):
    url = _url_configuracion(campo_config)
    if not url and clave_credencial:
        url = (_leer_credencial(clave_credencial) or '').strip()
    return (url or _default_modelo(campo_config)).rstrip('/')


def get_tika_url():
    """URL del servidor Apache Tika (extracción de texto de PDFs)."""
    return _resolver_url_ia('ia_tika_url', 'TIKA_URL')


def get_huawei_maas_base_url():
    """Base URL de Huawei Cloud MaaS (depende de la región/deployment)."""
    return _resolver_url_ia('ia_huawei_maas_url', 'HUAWEI_MAAS_BASE_URL')


def get_deepseek_base_url():
    """Base URL de la API DeepSeek (OpenAI-compatible)."""
    return _resolver_url_ia('ia_deepseek_url')


def get_gemini_base_url():
    """Base URL del endpoint OpenAI-compatible de Google Gemini."""
    return _resolver_url_ia('ia_gemini_url')


def get_ollama_url_default():
    """URL default del servidor Ollama cuando la empresa no configura la suya."""
    return _resolver_url_ia('ia_ollama_url')


def get_voz_edge_url():
    """Servidor edge-tts propio. '' = el modo no se ofrece."""
    return _resolver_url_ia('ia_voz_edge_url')


def get_voz_piper_url():
    """Servidor Piper propio. '' = el modo no se ofrece."""
    return _resolver_url_ia('ia_voz_piper_url')


def get_voz_whisper_url():
    """Servicio stt-whisper externo. '' = la escucha por Whisper no se ofrece."""
    return _resolver_url_ia('ia_voz_whisper_url')


def get_voz_gemini_api_url():
    """API nativa de Gemini para la voz (TTS, modelos Live, tokens efímeros)."""
    return _resolver_url_ia('ia_voz_gemini_api_url')


def get_voz_gemini_ws_url():
    """WebSocket de Gemini Live al que se conecta el navegador."""
    return _resolver_url_ia('ia_voz_gemini_ws_url')


def _valor_configuracion(campo):
    """Lee un campo cualquiera del registro Configuracion (seguridad), como str.
    '' si no hay registro/valor. Nunca lanza."""
    try:
        from seguridad.models import Configuracion
        confi = Configuracion.objects.only('id', campo).first()
        valor = getattr(confi, campo, None) if confi else None
        return '' if valor is None else str(valor).strip()
    except Exception:
        return ''


def get_config_extraccion():
    """Config del motor que estructura los PDFs de importación (pólizas/cotizaciones).

    Devuelve (proveedor_id:int, modelo:str, api_key:str, base_url:str|None).
    Resolución igual que el resto de la IA: campo en Configuración del Sistema
    (tab "Configuración IA") → default del modelo; la API key además cae a
    credenciales.json (clave IA_EXTRACCION_API_KEY). El base_url solo aplica a
    proveedores self-hosted/regionales (Ollama); el resto lo resuelven solos.
    """
    from ia.constantes.proveedores import PROVEEDOR_GEMINI, PROVEEDOR_OLLAMA

    proveedor_raw = _valor_configuracion('ia_extraccion_proveedor') or _default_modelo('ia_extraccion_proveedor')
    try:
        proveedor = int(proveedor_raw)
    except (TypeError, ValueError):
        proveedor = PROVEEDOR_GEMINI

    modelo = _valor_configuracion('ia_extraccion_modelo') or _default_modelo('ia_extraccion_modelo')

    api_key = _valor_configuracion('ia_extraccion_api_key')
    if not api_key:
        api_key = (_leer_credencial('IA_EXTRACCION_API_KEY') or '').strip()

    base_url = get_ollama_url_default() if proveedor == PROVEEDOR_OLLAMA else None
    return proveedor, modelo, api_key, base_url
