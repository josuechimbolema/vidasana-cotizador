# -*- coding: utf-8 -*-
"""Secciones versionadas de un chat público de cotización (Cotimédica, vehículos).

Los dos chats editan lo mismo: textos al cliente (saludos, mensajes de servicio,
retomar la voz), instrucciones extra del prompt y parámetros del motor. Aquí se
arman esos campos una sola vez; cada agente solo da sus valores de fábrica (los
que antes estaban fijos en su código) en `secciones_chat(...)`.

La voz por agente (sección propia 'voz', formulario del laboratorio) se escribe
con `ConfiguracionVoz.guardar_agente()` desde el `aplicar()` de cada agente.
"""
from ia.voz.constantes import MODELO_TRANSCRIPCION

AYUDA_NOMBRE = '{nombre} se reemplaza por el nombre del asistente del entorno.'
MENSAJE_MAX_MENSAJES = ('Llegó al máximo de mensajes de esta conversación. '
                        'Un asesor puede seguir ayudándole.')
TEXTOS_VOZ = ('voz_continuar_titulo', 'voz_continuar_pregunta', 'voz_continuar_si', 'voz_continuar_no')


def secciones_chat(muestra_lab, muestra_voz_ia, prompts, max_historial, tope_salida_voz, vocabulario,
                   ayuda_vocabulario):
    """SECCIONES de un chat. `prompts` es el módulo de prompts del agente (sus
    MENSAJE_*, RESPUESTA_*, MAX_*)."""
    return (
        {'clave': 'textos', 'titulo': 'Textos al cliente', 'campos': (
            {'clave': 'muestra_lab', 'etiqueta': 'Frase de muestra de las voces (laboratorio)', 'tipo': 'texto',
             'defecto': muestra_lab, 'ayuda': AYUDA_NOMBRE},
            {'clave': 'muestra_voz_ia', 'etiqueta': 'Frase de muestra de las voces de IA', 'tipo': 'texto',
             'defecto': muestra_voz_ia},
            {'clave': 'mensaje_bienvenida', 'etiqueta': 'Bienvenida del chat (si no hay saludo de la pantalla)',
             'tipo': 'texto_largo', 'defecto': prompts.MENSAJE_BIENVENIDA},
            {'clave': 'respuesta_saludo', 'etiqueta': 'Respuesta a un saludo ("hola")', 'tipo': 'texto_largo',
             'defecto': prompts.RESPUESTA_SALUDO},
            {'clave': 'respuesta_ack', 'etiqueta': 'Respuesta a un agradecimiento ("gracias", "ok")',
             'tipo': 'texto_largo', 'defecto': prompts.RESPUESTA_ACK},
            {'clave': 'mensaje_fuera_de_servicio', 'etiqueta': 'Error al preparar la respuesta',
             'tipo': 'texto_largo', 'defecto': prompts.MENSAJE_FUERA_DE_SERVICIO},
            {'clave': 'mensaje_saturado', 'etiqueta': 'Proveedor saturado (cuota)', 'tipo': 'texto_largo',
             'defecto': prompts.MENSAJE_SATURADO},
            {'clave': 'mensaje_sin_conexion', 'etiqueta': 'Sin conexión con el proveedor', 'tipo': 'texto_largo',
             'defecto': prompts.MENSAJE_SIN_CONEXION},
            {'clave': 'mensaje_contenido_bloqueado', 'etiqueta': 'Pregunta bloqueada por el filtro de contenido',
             'tipo': 'texto_largo', 'defecto': prompts.MENSAJE_CONTENIDO_BLOQUEADO},
            {'clave': 'mensaje_limite_alcanzado', 'etiqueta': 'Tope de consumo del entorno alcanzado',
             'tipo': 'texto_largo', 'defecto': prompts.MENSAJE_LIMITE_ALCANZADO},
            {'clave': 'mensaje_servicio_inactivo', 'etiqueta': 'Asistente inactivo', 'tipo': 'texto_largo',
             'defecto': prompts.MENSAJE_SERVICIO_INACTIVO},
            {'clave': 'mensaje_max_mensajes', 'etiqueta': 'Máximo de mensajes de la conversación',
             'tipo': 'texto_largo', 'defecto': MENSAJE_MAX_MENSAJES},
            {'clave': 'voz_continuar_titulo', 'etiqueta': 'Voz: título al retomar una conversación',
             'tipo': 'texto', 'defecto': 'Ya venimos conversando'},
            {'clave': 'voz_continuar_pregunta', 'etiqueta': 'Voz: pregunta al retomar', 'tipo': 'texto',
             'defecto': '¿Seguimos donde quedamos o empezamos de cero?'},
            {'clave': 'voz_continuar_si', 'etiqueta': 'Voz: botón continuar', 'tipo': 'texto',
             'defecto': 'Continuar donde quedamos', 'max_largo': 40},
            {'clave': 'voz_continuar_no', 'etiqueta': 'Voz: botón empezar de cero', 'tipo': 'texto',
             'defecto': 'Empezar de cero', 'max_largo': 40},
        )},
        {'clave': 'prompt', 'titulo': 'Instrucciones del asistente', 'campos': (
            {'clave': 'instrucciones', 'etiqueta': 'Instrucciones adicionales', 'tipo': 'texto_largo',
             'defecto': '', 'max_largo': 4000,
             'ayuda': 'Se agregan al final del prompt del chat y de la voz. No reemplazan las reglas de '
                      'seguridad del asistente (alcance, datos solo del contexto), que siguen en el código.'},
        )},
        # Se edita en IA Administrador → Parámetros IA (un solo lugar para todos los parámetros).
        {'clave': 'parametros', 'titulo': 'Parámetros', 'en_parametros_ia': True, 'campos': (
            {'clave': 'temperatura', 'etiqueta': 'Temperatura del chatbot', 'tipo': 'decimal', 'defecto': 0.2,
             'min': 0, 'max': 1, 'ayuda': 'Más baja = respuestas más fieles y repetibles.'},
            {'clave': 'max_historial_mensajes', 'etiqueta': 'Mensajes del historial que lee el chatbot',
             'tipo': 'numero', 'defecto': max_historial, 'min': 2, 'max': 30},
            {'clave': 'max_mensajes_conversacion', 'etiqueta': 'Máximo de mensajes por conversación',
             'tipo': 'numero', 'defecto': prompts.MAX_MENSAJES_POR_CONVERSACION, 'min': 10, 'max': 500,
             'ayuda': 'Al llegar, el chat (y la voz) piden empezar una conversación nueva.'},
            {'clave': 'max_chars_pregunta', 'etiqueta': 'Largo máximo de una pregunta (caracteres)',
             'tipo': 'numero', 'defecto': prompts.MAX_CHARS_PREGUNTA, 'min': 100, 'max': 4000},
            {'clave': 'tope_salida_voz', 'etiqueta': 'Tope de tokens de la respuesta hablada', 'tipo': 'numero',
             'defecto': tope_salida_voz, 'min': 100, 'max': 1500},
            {'clave': 'modelo_transcripcion', 'etiqueta': 'Modelo de transcripción (Gemini)', 'tipo': 'texto',
             'defecto': MODELO_TRANSCRIPCION, 'max_largo': 80,
             'ayuda': 'Transcribe la voz del cliente en Opera, Brave y Firefox.'},
            {'clave': 'vocabulario', 'etiqueta': 'Vocabulario de la transcripción', 'tipo': 'lista',
             'defecto': list(vocabulario), 'ayuda': ayuda_vocabulario},
        )},
    )


def mensajes_por_causa(lector):
    """Causa del error del proveedor → texto al cliente de la versión activa."""
    return {'cuota': lector.texto('mensaje_saturado'), 'conexion': lector.texto('mensaje_sin_conexion'),
            'contenido': lector.texto('mensaje_contenido_bloqueado')}
