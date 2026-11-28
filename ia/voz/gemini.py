# -*- coding: utf-8 -*-
"""Infraestructura: todo lo que habla con la API de Google Gemini.

- Qué credencial del pool usa la voz (la de uso "Asistente de voz" elegida).
- Qué modelos aceptan la Live API.
- Emisión del token efímero con el setup sellado (`bidiGenerateContentSetup`:
  el navegador manda solo el modelo y no puede cambiar prompt ni herramientas).
- Muestras de voz con texto a voz, para elegir la voz en el laboratorio.
"""
import datetime
import hashlib
import re


from ia.red.http import solicitar_http

from ia.voz.constantes import (
    MINUTOS_VIDA_TOKEN, NOMBRES_VOCES, TEXTO_MUESTRA_VOZ, TIMEOUT_HTTP,
)
from ia.red.urls import get_voz_gemini_api_url as get_gemini_api_url


def voz_configurada():
    """Voz de Gemini elegida en el Laboratorio de voz (configuración global);
    si ya no existe en el catálogo, la primera del catálogo."""
    from ia.voz.configuracion import config_voz
    voz = config_voz().voz
    return voz if voz in NOMBRES_VOCES else NOMBRES_VOCES[0]


def credencial_de_voz(conf, credencial_id=None):
    """Credencial de IA de voz: la elegida en la configuración global (o la que
    prueba el laboratorio), declarada en API Keys con uso "Asistente de voz".
    Sin respaldo implícito: si no hay una asignada y activa, devuelve None."""
    from ia.models import CredencialIA
    pk = credencial_id or (conf.credencial_id if conf is not None else None)
    if not pk:
        return None
    return (CredencialIA.objects
            .filter(pk=pk, status=True, activo=True, uso=CredencialIA.USO_VOZ)
            .exclude(api_key='').first())


def probar_credencial_voz(modelo, api_key):
    """Prueba una credencial de voz de verdad: Live emite un token; TTS dice
    "Hola". Devuelve {'ok', 'mensaje'} como la prueba de las de chat."""
    modelo = (modelo or '').strip()
    try:
        if 'tts' in modelo.lower():
            cuerpo = {'contents': [{'parts': [{'text': 'Hola.'}]}],
                      'generationConfig': {'responseModalities': ['AUDIO'], 'speechConfig': {
                          'voiceConfig': {'prebuiltVoiceConfig': {'voiceName': voz_configurada()}}}}}
            r = solicitar_http('POST', '%s/models/%s:generateContent' % (get_gemini_api_url(), modelo),
                              headers={'x-goog-api-key': api_key}, json=cuerpo, timeout=60)
            if r.status_code != 200:
                return {'ok': False, 'mensaje': 'Google respondió %s: %s' % (r.status_code, r.text[:200])}
            return {'ok': True, 'mensaje': 'La voz %s responde con audio.' % modelo}
        if modelo not in modelos_live(api_key):
            return {'ok': False, 'mensaje': 'El modelo %s no está disponible para voz en vivo con esta llave.' % modelo}
        crear_token_efimero(api_key, {'model': 'models/%s' % modelo,
                                      'generationConfig': {'responseModalities': ['AUDIO']}})
        return {'ok': True, 'mensaje': 'La voz en vivo %s emite sesión.' % modelo}
    except Exception as e:
        return {'ok': False, 'mensaje': str(e)[:300]}


def modelos_live(api_key):
    """Modelos que aceptan la Live API (bidiGenerateContent) con esta key.
    Cacheado 10 min por llave (dos llaves pueden ver modelos distintos): la
    lista cambia poco y se consulta en cada carga del lab."""
    from django.core.cache import caches
    cache = caches['catalogos_10_min']
    clave = 'voz_live_modelos_%s' % hashlib.sha256((api_key or '').encode('utf-8')).hexdigest()[:24]
    modelos = cache.get(clave)
    if modelos is not None:
        return modelos
    modelos = []
    try:
        r = solicitar_http('GET', '%s/models' % get_gemini_api_url(),
                         params={'pageSize': 1000}, headers={'x-goog-api-key': api_key},
                         timeout=TIMEOUT_HTTP)
        for m in r.json().get('models', []):
            if 'bidiGenerateContent' in (m.get('supportedGenerationMethods') or []):
                nombre = m['name'].replace('models/', '')
                # Transcripción, traducción y robótica no conversan.
                if re.search(r'transcribe|translate|robotics', nombre):
                    continue
                modelos.append(nombre)
    except Exception:
        modelos = []
    if modelos:
        cache.set(clave, modelos, 600)
    return modelos


def crear_token_efimero(api_key, setup):
    """Token de un solo uso, que vence en 30 min y debe abrir sesión en 1 min.
    Lleva el setup sellado. Devuelve el `name` del token o lanza ValueError."""
    ahora = datetime.datetime.utcnow()
    formato = '%Y-%m-%dT%H:%M:%SZ'
    cuerpo = {
        'uses': 1,
        'expireTime': (ahora + datetime.timedelta(minutes=MINUTOS_VIDA_TOKEN)).strftime(formato),
        'newSessionExpireTime': (ahora + datetime.timedelta(minutes=1)).strftime(formato),
        'bidiGenerateContentSetup': setup,
    }
    r = solicitar_http('POST', '%s/auth_tokens' % get_gemini_api_url(), headers={'x-goog-api-key': api_key},
                      json=cuerpo, timeout=TIMEOUT_HTTP)
    if r.status_code != 200:
        try:
            detalle = r.json().get('error', {}).get('message', '')
        except Exception:
            detalle = r.text[:300]
        raise ValueError('Gemini rechazó el token (%s): %s' % (r.status_code, detalle))
    return r.json()['name']


def muestra_voz(credencial, voz, texto=TEXTO_MUESTRA_VOZ):
    """Audio (base64) de la voz diciendo `texto` con el modelo de la credencial
    de voz (API Keys), nunca uno fijo en el código. Cacheado un mes por modelo,
    voz y texto: el texto a voz de Google tiene un tope bajo de pedidos por minuto."""
    from django.core.cache import caches
    if voz not in NOMBRES_VOCES:
        raise ValueError('Voz desconocida.')
    modelo = (credencial.modelo or '').strip()
    if 'tts' not in modelo.lower():
        raise ValueError('La credencial de voz usa el modelo %s, que no es de texto a voz: la muestra '
                         'necesita un modelo TTS (cámbialo en API Keys).' % (modelo or 'por defecto'))
    cache = caches['catalogos_mensual']
    clave = 'voz_muestra_v2_%s_%s_%s' % (modelo, voz, hashlib.md5(texto.encode('utf-8')).hexdigest())
    dato = cache.get(clave)
    if dato:
        return dato
    cuerpo = {
        'contents': [{'parts': [{'text': texto}]}],
        'generationConfig': {
            'responseModalities': ['AUDIO'],
            'speechConfig': {'voiceConfig': {'prebuiltVoiceConfig': {'voiceName': voz}}},
        },
    }
    r = solicitar_http('POST', '%s/models/%s:generateContent' % (get_gemini_api_url(), modelo),
                      headers={'x-goog-api-key': credencial.api_key}, json=cuerpo, timeout=60)
    if r.status_code == 429:
        raise ValueError('Google limita las muestras por minuto. Espera unos segundos y vuelve a probar.')
    if r.status_code != 200:
        raise ValueError('Google no generó la muestra (%s).' % r.status_code)
    parte = r.json()['candidates'][0]['content']['parts'][0]['inlineData']
    dato = {'mime': parte.get('mimeType') or 'audio/wav', 'audio': parte['data']}
    cache.set(clave, dato, 60 * 60 * 24 * 30)
    return dato
