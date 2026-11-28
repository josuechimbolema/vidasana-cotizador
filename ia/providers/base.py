# -*- coding: utf-8 -*-
"""Interfaz abstracta para providers de LLM del asistente de cotizaciones.

Cada provider concreto (Gemini, OpenAI, Claude, DeepSeek, Ollama) implementa
esta clase y se registra en `ia/providers/__init__.py`. El resto del
código consume providers solo a través de esta interfaz.
"""

from abc import ABC, abstractmethod

# Presupuesto de red de CADA llamada LLM. Sin esto los SDK usan defaults
# peligrosos para un backend WSGI síncrono (OpenAI 600s + reintentos, Gemini sin
# límite): un proveedor degradado deja el worker colgado minutos.
TIMEOUT_LLM_SEGUNDOS = 60
MAX_REINTENTOS_LLM = 0


def stream_con_usage(llm, mensajes):
    """Streaming pidiendo el usage real (`stream_options.include_usage`).

    Los endpoints OpenAI-compatibles NO mandan tokens en streaming si no se pide:
    el consumo quedaba estimado, los topes del entorno y el descuento del caché de
    prompt también. Si el SDK no conoce el flag (TypeError) o el endpoint rechaza
    `stream_options` antes del primer chunk, se cae al streaming normal."""
    emitido = False
    try:
        for chunk in llm.stream(mensajes, stream_usage=True):
            emitido = True
            yield chunk
    except TypeError:
        if emitido:
            raise
        for chunk in llm.stream(mensajes):
            yield chunk
    except Exception as e:
        if emitido or 'stream_options' not in str(e).lower():
            raise
        for chunk in llm.stream(mensajes):
            yield chunk


class BaseProvider(ABC):
    """Interfaz que cada proveedor de LLM debe implementar."""

    name = ''  # identificador interno: 'gemini', 'openai', 'claude', etc.

    @abstractmethod
    def default_model(self):
        """Modelo por defecto cuando no se especifica uno."""
        ...

    @abstractmethod
    def get_llm(self, apikey, model_name, max_output_tokens, temperature=0.2,
                base_url=None, razonamiento=True):
        """Devuelve una instancia LangChain del LLM de chat.

        `base_url` solo lo usan los proveedores self-hosted/regionales
        (Ollama = URL del servidor, Huawei MaaS = endpoint regional);
        el resto lo ignora.

        `razonamiento`: cuando es False se pide apagar el "thinking"/razonamiento
        facturado del modelo (esos tokens se cobran como salida y no aportan en
        tareas estructuradas como la extracción de JSON). Solo lo aplican los
        proveedores cuyo modelo lo soporta (hoy Gemini 2.5 flash); el resto lo
        ignora sin efecto. Default True = comportamiento de siempre."""
        ...

    @abstractmethod
    def get_embeddings(self, apikey, base_url=None, modelo=None):
        """Devuelve una instancia LangChain de embeddings para FAISS.

        `modelo`: el de la credencial de embeddings (API Keys, ia/embeddings.py);
        vacío = el de fábrica del proveedor (con el que se hicieron los índices viejos).

        `base_url` solo lo usan los proveedores self-hosted/gateway (Ollama,
        Huawei); el resto lo ignora. Es opcional para no romper llamadas
        antiguas, pero pasarlo importa: para Ollama el endpoint es parte de la
        credencial."""
        ...

    def mensaje_sistema(self, reglas, contexto, cierre=''):
        """Arma el mensaje de sistema del turno.

        `reglas` es el prefijo estable (idéntico turno a turno) y `contexto` la
        parte que cambia. Por defecto se concatenan: los proveedores con caché
        AUTOMÁTICA por prefijo (OpenAI y compatibles) ya se benefician con solo
        mantener las reglas al inicio. Los que exigen marcar el corte a mano
        (Anthropic) sobreescriben este método."""
        partes = [reglas, contexto]
        if cierre:
            partes.append(cierre)
        return ('system', '\n\n'.join(p for p in partes if p))

    def tokens_cacheados(self, ai_message):
        """Tokens de entrada servidos desde caché del proveedor (0 si no reporta).

        Se registran para poder MEDIR si el caché está funcionando: sin este
        número no hay forma de saber si el prefijo estable se está reutilizando
        o si algún cambio lo rompió."""
        usage = getattr(ai_message, 'usage_metadata', None) or {}
        detalle = usage.get('input_token_details') or {}
        return detalle.get('cache_read', 0) or 0

    def cache_escrito(self, ai_message):
        usage = (getattr(ai_message, 'response_metadata', {}) or {}).get('usage', {}) or {}
        detalle = usage.get('cache_creation') or {}
        total = usage.get('cache_creation_input_tokens') or 0
        hora = detalle.get('ephemeral_1h_input_tokens') or 0
        corto = detalle.get('ephemeral_5m_input_tokens') or max(0, total-hora)
        return {'tokens_cache_escritura_5m': corto, 'tokens_cache_escritura_1h': hora}

    def stream(self, llm, mensajes):
        """Itera los trozos de respuesta del LLM (AIMessageChunk).

        Se separa de `get_llm` porque algunos proveedores necesitan pedir el
        conteo de tokens explícitamente al hacer streaming (ver OpenAI)."""
        for chunk in llm.stream(mensajes):
            yield chunk

    def extract_tokens(self, ai_message):
        """Extrae (tokens_entrada, tokens_salida) de un AIMessage.

        El formato estándar `usage_metadata` lo reportan todos los providers
        LangChain modernos; cada provider concreto puede sobreescribir para
        agregar su fallback propio.
        """
        usage_std = getattr(ai_message, 'usage_metadata', None) or {}
        return (
            usage_std.get('input_tokens', 0) or 0,
            usage_std.get('output_tokens', 0) or 0,
        )
