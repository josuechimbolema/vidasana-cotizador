# -*- coding: utf-8 -*-
"""Clasificación de los errores que devuelven los proveedores LLM.

El cliente final no debe leer un traceback ni un JSON de OpenAI/Ollama, pero
tampoco merece el mismo "no puedo responder" cuando la causa es pasajera (el
proveedor está saturado, se agotó la cuota de la semana) que cuando es un
problema de configuración que solo el broker puede arreglar. Aquí se traduce el
error crudo a una CAUSA, y cada asistente decide qué decirle al cliente.

La causa también se guarda en el log (`LogIA`) para que el diagnóstico
no dependa de leer el mensaje del proveedor a ojo.
"""
import re

# Causas posibles. El orden importa: se evalúan de la más específica a la más
# genérica, porque los proveedores mezclan códigos y textos en el mismo string.
CAUSA_CUOTA = 'cuota'          # 429, límite semanal/mensual de la cuenta agotado
CAUSA_CREDENCIAL = 'credencial'  # 401/403, API key inválida o sin permisos
CAUSA_MODELO = 'modelo'        # 404/410, el modelo ya no existe o fue retirado
CAUSA_CONEXION = 'conexion'    # DNS caído, timeout, el endpoint no responde
CAUSA_CONTENIDO = 'contenido'  # el filtro de contenido del proveedor bloqueó el turno
CAUSA_TECNICA = 'tecnica'      # cualquier otra cosa

# Causas de error ante las que se reintenta con la credencial de respaldo. Si fue
# timeout, cambiar de llave no arregla nada. El modelo retirado sí: el respaldo es
# SIEMPRE de otro proveedor (ver credencial_respaldo), con su propio modelo.
CAUSAS_FAILOVER = (CAUSA_CUOTA, CAUSA_CREDENCIAL, CAUSA_CONTENIDO, CAUSA_MODELO)

# Señales del filtro de contenido. Se exportan: la prueba de ApiKeys las usa para
# distinguir un bloqueo del proveedor de una llave rota.
SENALES_CONTENIDO = ('content_filter', 'content filter', 'content management policy',
                     'content_policy', 'responsibleaipolicyviolation', 'prohibited_content',
                     'blocked due to safety', 'safety settings', 'data_inspection_failed',
                     'inappropriate content', 'sensitive information')

# (causa, señales). Se busca en el texto del error en minúsculas.
_SENALES = (
    # PRIMERO el filtro de contenido: llega como 400 (a veces con 'quota' o
    # 'invalid' en el mismo JSON) y no es culpa de la key. Confundirlo con
    # credencial/cuota es lo que en backcotizador apagaba la llave para todos
    # los brókers por UNA pregunta. La key está sana: se reintenta con otro
    # proveedor y al cliente se le pide reformular.
    (CAUSA_CONTENIDO, SENALES_CONTENIDO),
    # 402 = DeepSeek sin saldo ("Insufficient Balance").
    (CAUSA_CUOTA, ('429', '402', 'rate limit', 'rate_limit', 'too many requests', 'quota',
                   'usage limit', 'insufficient_quota', 'insufficient balance', 'billing',
                   'upgrade for higher limits')),
    # Gemini responde 400 "API key not valid" / API_KEY_INVALID con la key vencida.
    (CAUSA_CREDENCIAL, ('401', '403', 'unauthorized', 'invalid api key', 'incorrect api key',
                        'invalid_api_key', 'api key not valid', 'api_key_invalid', 'api key expired',
                        'permission denied', 'authentication')),
    (CAUSA_MODELO, ('404', '410', 'was retired', 'no longer available', 'model not found',
                    'does not exist', 'not found')),
    (CAUSA_CONEXION, ('timeout', 'timed out', 'connection error', 'connection refused',
                      'max retries exceeded', 'name or service not known', 'temporarily unavailable',
                      '502', '503', '504')),
)


def _contiene(texto, senal):
    """Los códigos HTTP se buscan como número suelto: '401' no debe salir de un id
    o un conteo de tokens que lo lleve dentro (ej. 'request 14012')."""
    if senal.isdigit():
        return re.search(r'(?<!\d)%s(?!\d)' % senal, texto) is not None
    return senal in texto


def clasificar_error_proveedor(error):
    """Devuelve la causa (CAUSA_*) a partir de la excepción o texto del proveedor.

    Nunca lanza: ante cualquier duda devuelve CAUSA_TECNICA, que es el mensaje
    más conservador que puede ver el cliente."""
    try:
        texto = str(error).lower()
    except Exception:
        return CAUSA_TECNICA
    for causa, senales in _SENALES:
        for senal in senales:
            if _contiene(texto, senal):
                return causa
    return CAUSA_TECNICA


# Señales de límite de RITMO (req/min): pasa en segundos y se reintenta en el
# mismo proveedor. Se distingue del cupo agotado (semana/mes, billing), que no
# se arregla esperando y va al failover de credencial.
_SENALES_RITMO = ('429', 'rate limit', 'rate_limit', 'too many requests', 'ratelimit')
_SENALES_CUPO = ('insufficient_quota', 'quota', 'billing', 'usage limit',
                 'upgrade for higher limits', 'weekly', 'monthly', 'credit')


def es_limite_de_ritmo(error):
    """True si el error es un 429 de ritmo reintentable (no cupo agotado)."""
    try:
        texto = str(error).lower()
    except Exception:
        return False
    if not any(_contiene(texto, s) for s in _SENALES_RITMO):
        return False
    return not any(s in texto for s in _SENALES_CUPO)


def adjuntar_uso(error, entrada, salida):
    """Anota en la excepción los tokens ya cobrados antes de fallar (vueltas de
    herramientas, intentos descartados) para que quien la atrape los registre.
    Se suman si ya traía uso de una capa interior. Nunca lanza."""
    if not (entrada or salida):
        return error
    try:
        previo_in, previo_out = uso_adjunto(error)
        error.uso_cobrado = (previo_in + (entrada or 0), previo_out + (salida or 0))
    except Exception:
        pass
    return error


def uso_adjunto(error):
    """(tokens_entrada, tokens_salida) cobrados antes de la excepción; (0, 0) si no hay."""
    return getattr(error, 'uso_cobrado', None) or (0, 0)


def mensaje_para_cliente(error, mensajes, por_defecto):
    """Traduce el error a la frase que verá el cliente.

    `mensajes` es el dict CAUSA_* → texto de cada asistente (vehículo y
    asistencia médica hablan de cosas distintas), `por_defecto` el texto de
    respaldo si esa causa no está mapeada."""
    return mensajes.get(clasificar_error_proveedor(error), por_defecto)
