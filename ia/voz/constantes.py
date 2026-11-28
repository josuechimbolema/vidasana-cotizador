# -*- coding: utf-8 -*-
"""Constantes del motor de voz: voces de Gemini, valores por defecto de la
detección de voz, topes del endpoint público y transcripción. Los endpoints de
Gemini viven en Parámetros IA (`ia.red.urls`) y la voz elegida
en la configuración global de voz, nunca aquí. Lo propio de un ramo (vocabulario,
textos) lo aporta el perfil de cada agente."""

# Voces prediseñadas de Gemini (las mismas en Live y en texto a voz), con el
# estilo que Google les asigna. El texto a voz tiene un tope bajo por minuto:
# las muestras se generan de a una y se guardan un mes en caché.
VOCES_GEMINI = (
    ('Kore', 'firme'), ('Aoede', 'fresca'), ('Leda', 'juvenil'), ('Zephyr', 'luminosa'),
    ('Sulafat', 'cálida'), ('Achernar', 'suave'), ('Vindemiatrix', 'amable'),
    ('Despina', 'fluida'), ('Callirrhoe', 'relajada'), ('Autonoe', 'luminosa'),
    ('Erinome', 'clara'), ('Laomedeia', 'animada'), ('Pulcherrima', 'directa'),
    ('Gacrux', 'madura'), ('Achird', 'cercana'), ('Puck', 'alegre'), ('Charon', 'informativa'),
    ('Orus', 'firme'), ('Fenrir', 'entusiasta'), ('Iapetus', 'clara'), ('Umbriel', 'relajada'),
    ('Algieba', 'fluida'), ('Enceladus', 'susurrada'), ('Algenib', 'grave'),
    ('Rasalgethi', 'informativa'), ('Alnilam', 'firme'), ('Schedar', 'pareja'),
    ('Zubenelgenubi', 'casual'), ('Sadachbia', 'vivaz'), ('Sadaltager', 'experta'),
)
NOMBRES_VOCES = tuple(v for v, _ in VOCES_GEMINI)
TEXTO_MUESTRA_VOZ = 'Hola, soy su asistente virtual. ¿En qué le ayudo?'

SILENCIO_MS_DEFAULT = 700
PREFIJO_MS_DEFAULT = 200
SENSIBILIDADES_INICIO = ('START_SENSITIVITY_HIGH', 'START_SENSITIVITY_LOW')
SENSIBILIDADES_FIN = ('END_SENSITIVITY_HIGH', 'END_SENSITIVITY_LOW')

MINUTOS_VIDA_TOKEN = 30
TIMEOUT_HTTP = 20

# Frases que dice el propio navegador (chatbot-voz.js) sin pasar por el chat:
# `voz_decir` las acepta aunque no estén en la conversación. Mismo texto exacto.
FRASES_FIJAS_NAVEGADOR = (
    'Se me cortó la conexión y no alcancé a responder. ¿Me repites la pregunta?',
    'No pude responder, ¿me repites?',
)
# `voz_decir` solo lee lo que el asistente dijo en sus últimas respuestas.
MENSAJES_IA_PARA_DECIR = 6
# Topes por sesión del navegador (ventana de una hora).
MAX_FRASES_VOZ_POR_HORA = 400
MAX_ERRORES_SIN_LLAMADA_POR_HORA = 30
# Llamadas abiertas (Live, reconexiones incluidas, y chatbot): cada una emite un
# token de Gemini o un saludo pagado, y el servidor no ve el gasto de Live.
MAX_SESIONES_VOZ_POR_HORA = 30
# Turnos y herramientas de Live que reporta el navegador.
MAX_TURNOS_LIVE_POR_HORA = 300
# El mismo tope también por IP y por entorno, multiplicado: sin cookie cada
# pedido es una sesión nueva. La IP admite varias personas tras una misma red.
FACTOR_TOPE_IP = 3
FACTOR_TOPE_ENTORNO = 25
# Tokens que el navegador declara por turno de Gemini Live: lo que pase de aquí
# es un dato inválido y se recorta (un turno real queda muy por debajo).
MAX_TOKENS_ENTRADA_TURNO_LIVE = 250000
MAX_TOKENS_SALIDA_TURNO_LIVE = 16000

# Transcripción en el servidor (Opera, Brave, Firefox: su reconocimiento de voz
# no devuelve texto). Gemini Flash-Lite con audio: ~1 s por frase de 10 s y
# español correcto, frente a varios segundos de Whisper en el celular.
MODELO_TRANSCRIPCION = 'gemini-flash-lite-latest'
MAX_TRANSCRIPCIONES_POR_HORA = 300
MAX_SEGUNDOS_AUDIO_TRANSCRIPCION = 30
MIN_SEGUNDOS_AUDIO_TRANSCRIPCION = 0.3
MAX_BYTES_AUDIO_TRANSCRIPCION = 1200 * 1024   # 30 s de WAV mono 16 kHz de 16 bits ≈ 960 KB
PROMPT_TRANSCRIPCION = (
    'Transcribe literalmente lo que dice la persona, en español. Devuelve solo el texto, sin comillas '
    'ni comentarios. Si no hay voz humana clara (silencio, ruido, zumbido, música o una televisión de '
    'fondo), responde exactamente [SIN VOZ]. No inventes palabras que no se oyen.')
MARCA_SIN_VOZ = 'SIN VOZ'
# Volumen RMS (0–1) por debajo del cual la frase es silencio: no se llama a Google.
# Medido el 2026-09-27: con silencio puro Gemini respondía "No".
RMS_MINIMO_TRANSCRIPCION = 0.004


# ---------------------------------------------------------------------------
# Voz con el cerebro del chatbot (modo gratis o con voz de IA): la misma
# respuesta del chat, dicha en voz alta. Se agrega al cierre del prompt del chat.
# ---------------------------------------------------------------------------
PROMPT_CIERRE_VOZ_CHATBOT = """MODO VOZ (tiene prioridad sobre cualquier indicación de largo o formato): esta respuesta se va a
DECIR en voz alta, no a leer. Máximo dos o tres frases cortas (unas 40 palabras), en tono cálido y
conversacional, tratando de usted (nunca de tú), en español de Ecuador. Sin viñetas, sin negritas, sin símbolos,
sin separadores ni enlaces. Los montos en palabras ("cincuenta y dos dólares con cuarenta y
un centavos"). Un plan a la vez; si comparan, un dato clave por plan. Si hay más detalle,
ofrécelo: "¿quiere que le cuente más?"."""

# Tope de tokens de la respuesta hablada (de fábrica; cada agente lo versiona).
TOPE_SALIDA_VOZ = 400
