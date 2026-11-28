# -*- coding: utf-8 -*-
"""Provider para DeepSeek — API compatible con OpenAI (base_url propia)."""

from ia.red.sdk_http import cliente_sdk
from .base import BaseProvider, MAX_REINTENTOS_LLM, TIMEOUT_LLM_SEGUNDOS, stream_con_usage


class DeepSeekProvider(BaseProvider):
    name = 'deepseek'

    # Nombres que DeepSeek retiró → el vigente equivalente (api-docs.deepseek.com/updates):
    # deepseek-chat/deepseek-reasoner se apagaron el 2026-07-24 y desde el 2026-09-10
    # el Flash vigente (V4.1) se pide como `deepseek-flash`. Cubre las credenciales y el
    # catálogo con el nombre viejo guardado, sin reconfigurar nada.
    MODELOS_RETIRADOS = {
        'deepseek-chat': 'deepseek-flash',
        'deepseek-reasoner': 'deepseek-v4-pro',
        'deepseek-v4-flash': 'deepseek-flash',
    }

    def default_model(self):
        return 'deepseek-flash'

    def get_llm(self, apikey, model_name, max_output_tokens, temperature=0.2,
                base_url=None, razonamiento=True):  # razonamiento: sin efecto aquí
        from langchain_openai import ChatOpenAI
        from ia.red.urls import get_deepseek_base_url
        model_name = self.MODELOS_RETIRADOS.get((model_name or '').strip(), model_name)
        return ChatOpenAI(
            http_client=cliente_sdk('deepseek'),
            model=model_name,
            api_key=apikey,
            base_url=get_deepseek_base_url(),
            max_tokens=max_output_tokens,
            temperature=temperature,
            timeout=TIMEOUT_LLM_SEGUNDOS,
            max_retries=MAX_REINTENTOS_LLM,
        )

    def get_embeddings(self, apikey, base_url=None, modelo=None):
        raise NotImplementedError(
            'DeepSeek no ofrece API de embeddings. Configura el RAG de la aseguradora '
            'con Gemini u OpenAI; el chat de la empresa sí puede usar DeepSeek.'
        )

    def stream(self, llm, mensajes):
        # Sin `stream_usage` el consumo del chat iba siempre estimado.
        return stream_con_usage(llm, mensajes)

    def extract_tokens(self, ai_message):
        entrada, salida = super().extract_tokens(ai_message)
        if entrada or salida:
            return entrada, salida
        meta = getattr(ai_message, 'response_metadata', {}) or {}
        usage = meta.get('token_usage', {}) or {}
        return (
            usage.get('prompt_tokens', 0) or 0,
            usage.get('completion_tokens', 0) or 0,
        )
