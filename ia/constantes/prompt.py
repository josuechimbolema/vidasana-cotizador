# -*- coding: utf-8 -*-
"""Topes de tuning y mensajes fijos del asistente IA.

Son los parametros compartidos por todos los motores: ventana de historial, techos
de contexto, umbrales del retrieval hibrido y los mensajes que ve el cliente cuando
el servicio falla. El prompt del dominio vive en `ia/am/prompts.py`.
"""

# ---------------------------------------------------------------------------
# Límites del chat público
# ---------------------------------------------------------------------------
MAX_CHARS_PREGUNTA = 1000          # tope de caracteres por mensaje del cliente
MAX_MENSAJES_POR_CONVERSACION = 60  # tope de mensajes por conversación (anti-abuso)
MAX_HISTORIAL_MENSAJES = 8          # últimos mensajes que viajan al prompt
# Recorte asimétrico del historial: la pregunta del cliente casi entera (es
# corta y marca la intención); las respuestas viejas del asistente, cortas
# (solo sirven de hilo). Antes todo iba parejo a 600.
MAX_CHARS_HISTORIAL_HUMANO = 600
MAX_CHARS_HISTORIAL_IA = 250
MAX_CHARS_HISTORIAL_IA_RECIENTE = 700  # la última respuesta sí se conserva larga
MAX_CONTEXT_CHARS_RAG = 4000        # techo de caracteres del contexto RAG
MAX_CONTEXT_CHARS_COTIZACION = 14000  # techo del contexto dinámico (planes + coberturas/deducibles del catálogo)
FAISS_K = 4                         # fragmentos por RAG consultado

# ---------------------------------------------------------------------------
# Retrieval — fusión RRF y umbrales de relevancia
# ---------------------------------------------------------------------------
# La búsqueda es híbrida: FAISS (semántica) + BM25 (palabras exactas). Antes se
# concatenaban; ahora se fusionan por Reciprocal Rank Fusion, que premia al
# fragmento que aparece bien rankeado en AMBAS listas.
RRF_K = 60                          # constante de amortiguación estándar de RRF

# Umbral de relevancia semántica (0..1) para descartar fragmentos flojos.
# 0 = desactivado (siempre entran los top-k, comportamiento anterior a jul/2026).
# 0.35 es conservador: saca la basura evidente sin vaciar el contexto.
# Si el filtro dejaría menos de RRF_MIN_TRAS_UMBRAL fragmentos, se ignora —
# vale más un contexto flojo que ningún contexto.
SCORE_MIN_SEMANTICO = 0.35
RRF_MIN_TRAS_UMBRAL = 2

# Un fragmento BM25 con puntaje menor a este % del mejor es ruido léxico.
BM25_RATIO_MIN = 0.25

# ---------------------------------------------------------------------------
# Prompt de sistema — reglas duras del negocio
# ---------------------------------------------------------------------------
# El prompt está partido en dos a propósito:
#   PROMPT_SISTEMA_REGLAS  — IDÉNTICO en todos los turnos de un mismo entorno.
#                            Al ir SIEMPRE al inicio, los proveedores pueden
#                            cachear ese prefijo y cobrarlo a fracción de precio.
#   PROMPT_SISTEMA_CIERRE  — la instrucción final, después del contexto.
# El contexto (lo único que cambia cada turno) va en el medio. Si algo variable
# se cuela ANTES de las reglas, el prefijo deja de repetirse y se pierde el
BOT_NOMBRE_DEFAULT = 'ALMA'

MENSAJE_BIENVENIDA = (
    '¡Hola! 👋 Soy tu asistente para esta cotización. Puedo explicarte los planes, '
    'coberturas y deducibles que te ofrecieron, y responder dudas sobre tu vehículo '
    'cotizado. ¿Qué te gustaría saber?'
)

# Mensajes de "no pude responder". Se separan por causa porque no es lo mismo un
# tropiezo de un minuto que algo que solo el broker puede destrabar: decirle
# siempre "intenta en unos minutos" al cliente lo deja reintentando de balde.
# Ninguno expone detalles técnicos; el diagnóstico va al log, no al chat.
MENSAJE_FUERA_DE_SERVICIO = (
    'Uy, tuve un problema y no pude preparar tu respuesta. 😕 Inténtalo de nuevo en un '
    'momento y, si sigue igual, un asesor puede revisar tu cotización contigo.'
)

MENSAJE_SATURADO = (
    'Ahora mismo tengo muchas consultas y no alcanzo a responderte. ⏳ Vuelve a intentarlo '
    'en unos minutos; si prefieres no esperar, un asesor te ayuda de inmediato con tu cotización.'
)

MENSAJE_SIN_CONEXION = (
    'No estoy logrando conectarme para armar tu respuesta. 🔌 Inténtalo de nuevo en unos '
    'minutos, o escríbele a un asesor y resuelve tus dudas al momento.'
)

MENSAJE_LIMITE_ALCANZADO = (
    'Por hoy llegué al máximo de consultas que puedo atender. 🙏 Un asesor puede resolverte '
    'ahora mismo cualquier duda sobre los planes de tu cotización.'
)

MENSAJE_SERVICIO_INACTIVO = (
    'El asistente está temporalmente inactivo. '
    'Un asesor puede ayudarte con todas tus dudas sobre esta cotización.'
)

# Causa del proveedor → qué ve el cliente. Las causas que solo el broker puede
# arreglar (credencial vencida, modelo retirado) caen al mensaje genérico: al
# cliente no le sirve saberlo, y el asesor sí queda ofrecido.
MENSAJES_POR_CAUSA = {
    'cuota': MENSAJE_SATURADO,
    'conexion': MENSAJE_SIN_CONEXION,
}
