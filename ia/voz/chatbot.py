# -*- coding: utf-8 -*-
"""Voz con el cerebro del chatbot: el mismo chatbot de texto (su credencial,
memoria, RAG y reglas) contestando por la voz del asistente. Lo único que cambia
es la boca:

- modo gratis: la voz del navegador (sin costo de voz).
- modo Edge o Piper: un servidor PROPIO de voz lee cada frase (`servidores.py`,
  URL en IA del sistema), sin costo por uso.
- modo IA con un modelo TTS en la credencial de voz: Gemini lee cada frase.

Si la credencial de voz tiene un modelo Live, la voz usa Gemini Live (otro
motor, con su propio cerebro; ver `sesion.py`). Qué motor corre lo decide la
configuración (API Keys + Laboratorio de voz), nunca el código.
"""
import hashlib
import re
import time


from ia.red.http import solicitar_http

from ia.voz.constantes import NOMBRES_VOCES, TIMEOUT_HTTP
from ia.voz.gemini import credencial_de_voz, voz_configurada
from ia.voz.memoria import hay_conversacion_previa

MOTOR_LIVE = 'live'
MOTOR_CHATBOT = 'chatbot'
VOZ_NAVEGADOR = 'navegador'
VOZ_GEMINI = 'gemini'
MAX_CHARS_FRASE = 600
# Segundos de espera antes de cada reintento de Gemini TTS ante 429/500/503.
ESPERAS_REINTENTO_TTS = (1.2, 2.5)


def es_modelo_live(modelo):
    m = (modelo or '').lower()
    return 'live' in m or 'native-audio' in m


def motor_de_voz(conf, credencial_id=None, modo=None):
    """('live' | 'chatbot', voz: 'navegador' | 'gemini', credencial|None).
    `credencial_id` y `modo` los pasa el laboratorio para probar sin guardar.
    Sin credencial de voz válida con IA de voz: (None, None, None)."""
    modo = modo or conf.modo
    if modo == conf.MODO_GRATIS:
        return MOTOR_CHATBOT, VOZ_NAVEGADOR, None
    if modo in conf.MODOS_SERVIDOR:
        from ia.voz.servidores import url_servidor
        return (MOTOR_CHATBOT, modo, None) if url_servidor(modo) else (None, None, None)
    cred = credencial_de_voz(conf, credencial_id)
    if cred is None:
        return None, None, None
    if es_modelo_live(cred.modelo):
        return MOTOR_LIVE, VOZ_GEMINI, cred
    return MOTOR_CHATBOT, VOZ_GEMINI, cred


SEG_RESPUESTA_EN_CURSO = 300


def _clave_en_curso(perfil, conversacion):
    return '%s_%s' % (perfil.PREFIJO_EN_CURSO, conversacion.pk)


def guardar_respuesta_en_curso(perfil, conversacion, texto):
    """Lo que el chatbot lleva dicho de la respuesta que está generando: el
    navegador pide leer la primera frase antes de que el mensaje se guarde, y
    `voz_decir` solo lee lo que el asistente dijo."""
    from django.core.cache import caches
    caches['general'].set(_clave_en_curso(perfil, conversacion), texto, SEG_RESPUESTA_EN_CURSO)


def respuesta_en_curso(perfil, conversacion):
    from django.core.cache import caches
    return caches['general'].get(_clave_en_curso(perfil, conversacion)) or ''


def metadatos_voz(perfil, conversacion, conf, pantalla=None, motor=None, voz=None):
    """Metadatos de los logs de voz: conversación, motor, voz y pantalla. Sin
    `motor` se toma el de la configuración."""
    if motor is None and conf is not None:
        motor, voz, _cred = motor_de_voz(conf)
    return {perfil.CLAVE_CONVERSACION: conversacion.pk if conversacion is not None else None,
            'motor': motor or '', 'voz': voz or '', 'pantalla': pantalla or ''}


_A_SEGUNDA_PERSONA = ((r'\bmis\b', 'sus'), (r'\bmi\b', 'su'), (r'\bme\b', 'le'),
                      (r'\btengo\b', 'tiene'), (r'\bpuedo\b', 'puede'), (r'\belijo\b', 'elige'),
                      (r'\bdeclaro\b', 'declara'), (r'\bemito\b', 'emite'), (r'\bacepto\b', 'acepta'),
                      (r'\bagrego\b', 'agrega'), (r'\bquito\b', 'quita'), (r'\bcambio\b', 'cambia'))


def _tema_hablado(tema):
    """"¿Qué pasa con mis preexistencias?" → "qué pasa con sus preexistencias"."""
    texto = tema.strip().strip('¿?').strip()
    for patron, cambio in _A_SEGUNDA_PERSONA:
        texto = re.sub(patron, cambio, texto, flags=re.I)
    return texto[:1].lower() + texto[1:]


def _presentacion(nombre_bot, empresa):
    """"Soy Sofía, su asesora virtual de X" o, si el nombre es genérico
    ("Asistente de Cotización"), "Soy su asistente de cotización de X"."""
    if re.match(r'(?i)^(asistente|asesor)', nombre_bot or ''):
        return 'Soy su %s de %s' % (nombre_bot.lower(), empresa)
    return 'Soy %s, su asistente virtual de %s' % (nombre_bot, empresa)


def texto_saludo(perfil, conversacion, nombre_bot, empresa, temas, pantalla=None):
    """Saludo sin gastar IA: se presenta, dice qué hace en esta pantalla y ofrece
    temas reales del RAG, o retoma si ya venían conversando por chat o por voz."""
    nombre = perfil.primer_nombre(conversacion)
    hola = 'Hola%s' % (', ' + nombre if nombre else '')
    intro = perfil.intro_pantalla(pantalla)
    if hay_conversacion_previa(conversacion):
        return '%s, seguimos donde quedamos. %s¿En qué más le ayudo?' % (hola, (intro + '. ') if intro else '')
    opciones = [_tema_hablado(t) for t in temas[:3]]
    if len(opciones) >= 2:
        ejemplos = ', '.join(opciones[:-1]) + ' o ' + opciones[-1]
    else:
        ejemplos = opciones[0] if opciones else perfil.ejemplo_por_defecto()
    return ('%s. %s.%s Puede preguntarme, por ejemplo, %s. ¿Por cuál empezamos?' % (
        hola, _presentacion(nombre_bot, empresa), (' ' + intro + '.') if intro else '', ejemplos))


def _nombre_de_voz(conf, voz, ajustes=None):
    """Voz de Gemini (TTS) o nombre de la voz preferida del navegador."""
    ajustes = ajustes or {}
    if voz == VOZ_NAVEGADOR:
        return ajustes.get('voz_navegador') if 'voz_navegador' in ajustes else conf.voz_navegador
    if voz in conf.MODOS_SERVIDOR:
        return ajustes.get('voz_servidor') if 'voz_servidor' in ajustes else conf.voz_servidor
    return ajustes.get('voz') or conf.voz


NOMBRES_TIPO_VOZ = {VOZ_NAVEGADOR: 'Navegador del cliente', 'edge': 'Servidor Edge', 'piper': 'Servidor Piper',
                    VOZ_GEMINI: 'Gemini TTS'}
IDIOMA_ESCUCHA = 'es-EC'   # idioma del reconocimiento de voz del navegador (chatbot-voz.js)


def _idioma_de_voz(nombre):
    m = re.match(r'^([a-z]{2})[-_]([A-Z]{2})', nombre or '')
    return '%s-%s' % (m.group(1), m.group(2)) if m else 'es'


def ficha_sesion(config_tenant, conf, voz, nombre_voz, credencial=None):
    """Rótulo de la llamada que queda en su saludo (y se ve en Conversaciones):
    qué motor respondió, qué voz habló y en qué idioma. Cabe en el campo `modelo`
    del mensaje."""
    motor = 'Chatbot %s' % config_tenant.modelo_efectivo()
    if voz == VOZ_NAVEGADOR:
        detalle = nombre_voz or 'la mejor en español del equipo'
    elif voz == VOZ_GEMINI:
        detalle = '%s %s' % (credencial.modelo if credencial else '', nombre_voz or '')
    else:
        detalle = nombre_voz or 'voz por defecto'
    rotulo = 'motor=%s|voz=%s · %s|idioma=%s' % (
        motor, NOMBRES_TIPO_VOZ.get(voz, voz), detalle.strip(),
        _idioma_de_voz(nombre_voz) if voz in ('edge', 'piper') else IDIOMA_ESCUCHA)
    return rotulo[:100]


def leer_ficha(rotulo):
    """{'motor', 'voz', 'idioma'} desde el rótulo del saludo, o {} si no es una ficha."""
    if not rotulo or 'motor=' not in rotulo:
        return {}
    return dict(parte.split('=', 1) for parte in rotulo.split('|') if '=' in parte)


def abrir_sesion_chatbot(perfil, conversacion, config_tenant, conf, voz, credencial=None, ajustes=None,
                         pantalla=None):
    """Datos para que el navegador arranque la llamada con el cerebro del chatbot.
    El saludo queda guardado en la conversación como un mensaje de voz."""
    from ia.asesor import datos_asesor
    if config_tenant is None or not (config_tenant.activo and config_tenant.credenciales_completas()):
        raise ValueError('El chatbot de este entorno no tiene una credencial activa.')
    temas = perfil.temas_sugeridos(conversacion, pantalla=pantalla)
    nombre_bot = perfil.nombre_bot(config_tenant)
    saludo = texto_saludo(perfil, conversacion, nombre_bot, datos_asesor(conversacion.empresa)['empresa'], temas,
                          pantalla)
    mensaje = perfil.modelo_mensaje().objects.create(
        conversacion=conversacion, canal='voz', role='ai', contenido=saludo, proveedor='voz',
        modelo=ficha_sesion(config_tenant, conf, voz, _nombre_de_voz(conf, voz, ajustes), credencial))
    return {
        'motor': MOTOR_CHATBOT,
        'conversacion_id': conversacion.pk,
        'saludo_id': mensaje.pk,
        'saludo': saludo,
        'sugerencias': temas,
        'nombre_bot': nombre_bot,
        'modelo': config_tenant.modelo_efectivo(),
        'estilo_avatar': conf.estilo_avatar,
        'voz': {'tipo': voz, 'nombre': _nombre_de_voz(conf, voz, ajustes),
                'credencial_id': credencial.pk if credencial else None},
        'ajustes': ajustes_cliente(conf, ajustes),
    }


def ajustes_cliente(conf, ajustes=None):
    """Lo que el navegador usa para escuchar: silencio que cierra el turno,
    umbral del micrófono, corte al hablar encima e inactividad. El laboratorio
    manda los valores del formulario (guardados o no)."""
    ajustes = ajustes or {}

    def numero(clave, defecto, tipo=int):
        try:
            return tipo(ajustes.get(clave) if ajustes.get(clave) not in (None, '') else defecto)
        except (TypeError, ValueError):
            return defecto
    return {
        'silencio_ms': numero('silencio_ms', conf.silencio_ms),
        'umbral_mic': numero('umbral_mic', float(conf.umbral_mic), float),
        'corte_local': (ajustes.get('corte_local') == 'true') if 'corte_local' in ajustes else conf.corte_local,
        'inactividad_min': numero('inactividad_min', conf.inactividad_min),
        'idioma': (ajustes.get('idioma_escucha') if ajustes.get('idioma_escucha') in dict(conf.IDIOMA_ESCUCHA_CHOICES)
                   else conf.idioma_escucha),
    }


def decir(perfil, conversacion, conf, voz, credencial, nombre_voz, texto, pantalla=None):
    """Audio de una frase con la boca que corresponda: servidor propio (Edge o
    Piper) o el TTS de Gemini de la credencial de voz. Cada frase deja su fila de
    consumo (la del servidor propio, en $0) para verla en la traza."""
    if voz in conf.MODOS_SERVIDOR:
        from ia.voz.servidores import decir_con_servidor
        texto = (texto or '').strip()[:MAX_CHARS_FRASE]
        inicio = time.time()
        audio = decir_con_servidor(voz, nombre_voz, texto)
        registrar_frase_voz(perfil, conversacion, texto, proveedor=voz, modelo=nombre_voz or voz, pantalla=pantalla,
                            ms=int((time.time() - inicio) * 1000))
        return audio
    return decir_con_gemini(perfil, conversacion, credencial, nombre_voz, texto, pantalla=pantalla)


def registrar_frase_voz(perfil, conversacion, texto, proveedor, modelo, pantalla=None, tokens_entrada=0,
                        tokens_salida=0, credencial=None, ms=None):
    """Consumo de una frase leída en voz alta (modo `voz_tts`): Gemini TTS con su
    costo, o $0 si la leyó un servidor propio ('edge' | 'piper') o salió de la
    caché ('cache'). `ms`: lo que tardó la API en devolver el audio."""
    from ia.consumo.precios import ORIGEN_CHAT
    from ia.consumo.registro import registrar_consumo
    registrar_consumo(
        empresa=conversacion.empresa, conversacion=perfil.conversacion_del_consumo(conversacion), origen=ORIGEN_CHAT,
        tokens_entrada=tokens_entrada, tokens_salida=tokens_salida,
        modelo=modelo, proveedor=proveedor, credencial=credencial,
        metadatos=dict(perfil.ids(conversacion), modo='voz_tts', canal='voz', pantalla=pantalla or '',
                       frase=texto[:300], ms=ms))


def decir_con_gemini(perfil, conversacion, credencial, voz, texto, pantalla=None):
    """Audio WAV (base64) de una frase con el modelo TTS de la credencial de voz.
    Cacheado un día por frase y voz (el saludo y frases comunes se repiten).
    Registra el consumo de la voz aparte del chatbot."""
    from django.core.cache import caches
    from ia.red.urls import get_voz_gemini_api_url as get_gemini_api_url

    texto = (texto or '').strip()[:MAX_CHARS_FRASE]
    voz = voz if voz in NOMBRES_VOCES else voz_configurada()
    cache = caches['catalogos']
    clave = 'voz_frase_v2_%s' % hashlib.md5(('%s|%s|%s' % (credencial.modelo, voz, texto)).encode('utf-8')).hexdigest()
    guardado = cache.get(clave)
    if guardado:
        registrar_frase_voz(perfil, conversacion, texto, proveedor='cache', modelo=credencial.modelo, pantalla=pantalla, ms=0)
        return guardado
    inicio = time.time()
    cuerpo = {
        'contents': [{'parts': [{'text': texto}]}],
        'generationConfig': {'responseModalities': ['AUDIO'],
                             'speechConfig': {'voiceConfig': {'prebuiltVoiceConfig': {'voiceName': voz}}}},
    }
    # Varias frases seguidas chocan con el tope por ráfaga de Gemini TTS (429) y un segundo
    # después ya responde: se reintenta aquí, porque si falla el navegador dice la frase
    # con su propia voz (robótica) en medio de la respuesta.
    for espera in ESPERAS_REINTENTO_TTS + (None,):
        r = solicitar_http('POST', '%s/models/%s:generateContent' % (get_gemini_api_url(), credencial.modelo),
                          headers={'x-goog-api-key': credencial.api_key}, json=cuerpo, timeout=TIMEOUT_HTTP * 3)
        if espera is None or r.status_code not in (429, 500, 503):
            break
        time.sleep(espera)
    if r.status_code != 200:
        raise ValueError('La voz de IA no respondió (%s).' % r.status_code)
    datos = r.json()
    parte = datos['candidates'][0]['content']['parts'][0]['inlineData']
    uso = datos.get('usageMetadata') or {}
    registrar_frase_voz(perfil, conversacion, texto, proveedor='gemini', modelo=credencial.modelo, pantalla=pantalla,
                        tokens_entrada=uso.get('promptTokenCount') or 0,
                        tokens_salida=uso.get('candidatesTokenCount') or 0, credencial=credencial,
                        ms=int((time.time() - inicio) * 1000))
    # Gemini TTS devuelve PCM crudo ("audio/L16;codec=pcm;rate=24000"): el
    # navegador lo reproduce igual que el audio de Live.
    resultado = {'mime': parte.get('mimeType') or 'audio/L16;codec=pcm;rate=24000', 'audio': parte['data']}
    cache.set(clave, resultado, 60 * 60 * 24)
    return resultado
