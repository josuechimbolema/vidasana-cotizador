# -*- coding: utf-8 -*-
"""Provider para Anthropic Claude."""

from .base import BaseProvider, MAX_REINTENTOS_LLM, TIMEOUT_LLM_SEGUNDOS


class ClaudeProvider(BaseProvider):
    name = 'claude'

    def default_model(self):
        return 'claude-haiku-4-5-20251001'

    def get_llm(self, apikey, model_name, max_output_tokens, temperature=0.2,
                base_url=None, razonamiento=True):  # razonamiento: sin efecto aquí
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(
            model=model_name,
            anthropic_api_key=apikey,
            max_tokens=max_output_tokens,
            temperature=temperature,
            default_request_timeout=TIMEOUT_LLM_SEGUNDOS,
            max_retries=MAX_REINTENTOS_LLM,
        )

    def get_embeddings(self, apikey, base_url=None, modelo=None):
        # Anthropic NO ofrece API de embeddings. Los RAGs deben construirse con
        # un proveedor de embeddings (Gemini/OpenAI/Ollama) — el chat puede ser Claude.
        raise NotImplementedError(
            'Claude no ofrece API de embeddings. Configura el RAG de la aseguradora '
            'con Gemini u OpenAI; el chat de la empresa sí puede usar Claude.'
        )

    def mensaje_sistema(self, reglas, contexto, cierre=''):
        """Sistema en dos bloques, con punto de caché tras las reglas.

        Anthropic NO cachea solo: hay que marcar dónde termina el prefijo
        reutilizable con `cache_control`. Las reglas (idénticas en cada turno de
        un entorno) se cobran a fracción a partir del segundo turno; el contexto
        de la cotización, que cambia, va en un bloque aparte sin marcar.

        El bloque cacheado debe superar el mínimo de tokens del proveedor para
        que el caché se active; si no llega, Anthropic simplemente lo ignora y
        cobra normal — nunca falla por esto."""
        from langchain_core.messages import SystemMessage
        texto_variable = '\n\n'.join(p for p in (contexto, cierre) if p)
        return SystemMessage(content=[
            {'type': 'text', 'text': reglas, 'cache_control': {'type': 'ephemeral'}},
            {'type': 'text', 'text': texto_variable},
        ])

    def tokens_cacheados(self, ai_message):
        cacheados = super().tokens_cacheados(ai_message)
        if cacheados:
            return cacheados
        usage = (getattr(ai_message, 'response_metadata', {}) or {}).get('usage', {}) or {}
        return usage.get('cache_read_input_tokens', 0) or 0

    def extract_tokens(self, ai_message):
        # Anthropic informa aparte lo leído y lo escrito en caché: la entrada real es
        # la suma de las tres, o el costo y los topes quedaban cortos.
        usage = (getattr(ai_message, 'response_metadata', {}) or {}).get('usage', {}) or {}
        if 'input_tokens' in usage:
            return (sum(usage.get(k) or 0 for k in ('input_tokens', 'cache_read_input_tokens',
                                                   'cache_creation_input_tokens')),
                    usage.get('output_tokens') or super().extract_tokens(ai_message)[1])
        return super().extract_tokens(ai_message)
