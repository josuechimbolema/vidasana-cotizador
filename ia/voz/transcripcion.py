# -*- coding: utf-8 -*-
"""Transcripción de la voz del cliente (Opera, Brave, Firefox: su reconocimiento
de voz no devuelve texto; Chrome, Edge y Safari transcriben solos y gratis).

Tres modos por agente (`ConfiguracionVoz.transcripcion`, Laboratorio de voz):
- navegador: Whisper dentro del navegador del cliente — $0, nada pasa por aquí.
- propio:    servicio externo Whisper por URL (IA del sistema → voz_whisper_url; stt-whisper,
             POST /stt con file, language, prompt y vad → {"text": ...}) — $0.
- servidor:  Gemini en el servidor — con IA, se cobra por frase.
Cada frase que pasa por el servidor queda en el consumo (modo `voz_stt`), aunque
cueste $0, para que la traza de la conversación diga cómo se escuchó.

Para los navegadores cuyo reconocimiento de voz no devuelve texto (Opera, Brave,
Firefox). Antes lo hacía Whisper `base` dentro del navegador: lento en el
celular y con alucinaciones ante ruido. El navegador sigue detectando cuándo
habla el cliente y manda solo esa frase como WAV.

Usa la API Key de voz si es de Gemini; si no, la primera activa de Gemini del
pool (chatbot o PDFs). Sin ninguna, el navegador vuelve a Whisper local.
"""
import audioop
import base64
import io
import time
import wave

from ia.voz.constantes import (
    MARCA_SIN_VOZ, MAX_SEGUNDOS_AUDIO_TRANSCRIPCION, MIN_SEGUNDOS_AUDIO_TRANSCRIPCION, MODELO_TRANSCRIPCION,
    PROMPT_TRANSCRIPCION, RMS_MINIMO_TRANSCRIPCION, TIMEOUT_HTTP,
)


class AudioInvalido(ValueError):
    """El audio que mandó el navegador no se puede transcribir: no es WAV PCM
    mono de 16 bits, o dura menos de MIN_ o más de MAX_SEGUNDOS_AUDIO_TRANSCRIPCION.
    La vista responde 400 con el mensaje, sin llamar a Gemini ni cobrar nada."""


def modo_transcripcion(conf):
    """'navegador' | 'propio' | 'servidor' (con IA). Sin configuración: con IA,
    como antes de poder elegir (lo usa solo `transcripcion_de_respaldo`)."""
    return getattr(conf, 'transcripcion', None) or 'servidor'


def url_whisper():
    from ia.red.urls import get_voz_whisper_url
    return get_voz_whisper_url()


def escucha(conf, credencial_id=None):
    """(dónde transcribe el navegador: 'servidor' | 'navegador', motor: 'gemini' |
    'whisper' | None). Si el modo elegido no está disponible (sin llave Gemini o
    sin URL del servidor propio), el navegador transcribe solo: nunca se cobra
    algo que no se eligió."""
    modo = modo_transcripcion(conf)
    if modo == 'servidor' and credencial_transcripcion(conf, credencial_id) is not None:
        return 'servidor', 'gemini'
    if modo == 'propio' and url_whisper():
        return 'servidor', 'whisper'
    return 'navegador', None


def credencial_transcripcion(conf, credencial_id=None):
    """CredencialIA de Gemini para transcribir, o None (también si el agente eligió
    una escucha gratis). `credencial_id`: la de voz que prueba el laboratorio."""
    if conf is not None and modo_transcripcion(conf) != 'servidor':
        return None
    from ia.constantes.proveedores import PROVEEDOR_GEMINI
    from ia.models import CredencialIA
    from ia.voz.gemini import credencial_de_voz
    cred = credencial_de_voz(conf, credencial_id)
    if cred is not None and cred.proveedor == PROVEEDOR_GEMINI:
        return cred
    return (CredencialIA.objects.filter(status=True, activo=True, proveedor=PROVEEDOR_GEMINI,
                                        uso__in=(CredencialIA.USO_CHATBOT, CredencialIA.USO_PDF))
            .exclude(api_key='').order_by('id').first())


def _versionado(perfil, campo):
    """Valor de la versión activa del agente (ia/versiones.py) o None si el
    agente no tiene versiones o falla la lectura."""
    try:
        from ia import versiones
        if perfil.CODIGO not in versiones.AGENTES_VERSIONADOS:
            return None
        return versiones.valor(perfil.CODIGO, 'parametros', campo)
    except Exception:
        return None


def modelo_transcripcion(perfil):
    return _versionado(perfil, 'modelo_transcripcion') or MODELO_TRANSCRIPCION


def vocabulario(perfil, conversacion):
    """Palabras del agente (términos del ramo, planes y aseguradoras de la
    cotización del cliente) que el transcriptor debe escribir bien. Los términos
    fijos salen de la versión activa si el agente la tiene; lo que el perfil
    suma de la conversación (planes, aseguradoras) se mantiene."""
    try:
        terminos = list(perfil.vocabulario(conversacion))
    except Exception:
        terminos = list(perfil.VOCABULARIO)
    base = _versionado(perfil, 'vocabulario')
    if isinstance(base, (list, tuple)):
        fijos = set(str(t).lower() for t in perfil.VOCABULARIO)
        terminos = [str(t) for t in base] + [t for t in terminos if str(t).lower() not in fijos]
    vistos, res = set(), []
    for t in terminos:
        if t.lower() not in vistos:
            vistos.add(t.lower())
            res.append(t)
    return ', '.join(res)[:800]


def medir_wav(datos):
    """(segundos, volumen RMS 0–1) de un WAV PCM mono de 16 bits; AudioInvalido si
    no lo es o si la duración no está en rango."""
    try:
        w = wave.open(io.BytesIO(datos))
        canales, ancho, tasa, cuadros = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        pcm = w.readframes(cuadros)
        w.close()
    except (wave.Error, EOFError):
        raise AudioInvalido('El audio no es un WAV válido.')
    if canales != 1 or ancho != 2 or not 8000 <= tasa <= 48000:
        raise AudioInvalido('El audio debe ser WAV mono de 16 bits.')
    segundos = cuadros / float(tasa)
    if segundos < MIN_SEGUNDOS_AUDIO_TRANSCRIPCION or segundos > MAX_SEGUNDOS_AUDIO_TRANSCRIPCION + 1:
        raise AudioInvalido('La frase grabada es demasiado corta o demasiado larga.')
    return segundos, audioop.rms(pcm, 2) / 32768.0


def transcribir_wav(perfil, datos, conversacion, conf, pantalla=None, credencial_id=None):
    """{'texto', 'ms', 'segundos'}. Registra el consumo como gasto de voz (`voz_stt`)."""
    from ia.consumo.precios import ORIGEN_CHAT
    from ia.red.urls import get_voz_gemini_api_url as get_gemini_api_url
    from ia.red.http import solicitar_http
    from ia.consumo.registro import registrar_consumo
    segundos, volumen = medir_wav(datos)
    if volumen < RMS_MINIMO_TRANSCRIPCION:
        # Silencio: Gemini tiende a inventar una palabra ("No"). Ni se llama ni se cobra.
        return {'texto': '', 'ms': 0, 'segundos': round(segundos, 2), 'sin_voz': True}
    donde, motor = escucha(conf, credencial_id)
    if motor == 'whisper':
        return _transcribir_con_whisper(perfil, datos, conversacion, segundos, pantalla)
    if motor != 'gemini':
        raise RuntimeError('Este agente transcribe en el navegador (escucha gratis): el servidor no transcribe.')
    cred = credencial_transcripcion(conf, credencial_id)
    inicio = time.time()
    modelo = modelo_transcripcion(perfil)
    r = solicitar_http(
        'POST', '%s/models/%s:generateContent' % (get_gemini_api_url(), modelo),
        headers={'x-goog-api-key': cred.api_key}, timeout=(5, TIMEOUT_HTTP), json={
            'systemInstruction': {'parts': [{'text': PROMPT_TRANSCRIPCION + (
                ' Palabras que pueden aparecer (escríbelas así solo si se oyen): %s.' % vocabulario(perfil, conversacion))}]},
            'contents': [{'parts': [{'inlineData': {'mimeType': 'audio/wav',
                                                    'data': base64.b64encode(datos).decode('ascii')}}]}],
            'generationConfig': {'temperature': 0, 'maxOutputTokens': 400},
        })
    ms = int((time.time() - inicio) * 1000)
    if r.status_code != 200:
        raise RuntimeError('Google no transcribió el audio (HTTP %s).' % r.status_code)
    cuerpo = r.json()
    partes = ((cuerpo.get('candidates') or [{}])[0].get('content') or {}).get('parts') or []
    texto = ' '.join((p.get('text') or '') for p in partes).strip().strip('"“”').strip()
    if MARCA_SIN_VOZ in texto.upper():
        texto = ''
    uso = cuerpo.get('usageMetadata') or {}
    registrar_consumo(
        empresa=conversacion.empresa, conversacion=perfil.conversacion_del_consumo(conversacion), origen=ORIGEN_CHAT,
        tokens_entrada=uso.get('promptTokenCount') or 0,
        tokens_salida=(uso.get('candidatesTokenCount') or 0) + (uso.get('thoughtsTokenCount') or 0),
        modelo=modelo, proveedor='gemini', credencial=cred,
        metadatos=dict(perfil.ids(conversacion), modo='voz_stt', canal='voz', pantalla=pantalla or '', ms=ms,
                       audio_s=round(segundos, 1), chars=len(texto), escucha='gemini'))
    return {'texto': texto, 'ms': ms, 'segundos': round(segundos, 2), 'escucha': 'gemini'}


def _transcribir_con_whisper(perfil, datos, conversacion, segundos, pantalla=None):
    """Whisper en el servidor propio ($0). Deja su fila de consumo en $0 para la traza."""
    from ia.consumo.precios import ORIGEN_CHAT
    from ia.red.http import solicitar_http
    from ia.consumo.registro import registrar_consumo
    inicio = time.time()
    # Servicio stt-whisper (faster-whisper small) junto a Edge y Piper: POST /stt.
    r = solicitar_http('POST', url_whisper() + '/stt', timeout=(5, TIMEOUT_HTTP),
                       files={'file': ('frase.wav', datos, 'audio/wav')},
                       data={'language': 'es', 'prompt': vocabulario(perfil, conversacion), 'vad': 'true'})
    ms = int((time.time() - inicio) * 1000)
    if r.status_code != 200:
        raise RuntimeError('El servidor Whisper no transcribió el audio (HTTP %s).' % r.status_code)
    cuerpo = r.json()
    texto = (cuerpo.get('text') or cuerpo.get('texto') or '').strip()
    modelo = 'whisper-%s' % (cuerpo.get('modelo') or cuerpo.get('model') or 'small')
    registrar_consumo(
        empresa=conversacion.empresa, conversacion=perfil.conversacion_del_consumo(conversacion), origen=ORIGEN_CHAT, tokens_entrada=0, tokens_salida=0,
        modelo=modelo, proveedor='propio', credencial=None,
        metadatos=dict(perfil.ids(conversacion), modo='voz_stt', canal='voz', pantalla=pantalla or '', ms=ms,
                       audio_s=round(segundos, 1), chars=len(texto), escucha='whisper', costo_cero=True))
    return {'texto': texto, 'ms': ms, 'segundos': round(segundos, 2), 'escucha': 'whisper'}
