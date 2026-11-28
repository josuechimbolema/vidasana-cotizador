# -*- coding: utf-8 -*-
"""Provider para OpenAI (GPT)."""

from ia.red.sdk_http import cliente_sdk
from .base import BaseProvider, MAX_REINTENTOS_LLM, TIMEOUT_LLM_SEGUNDOS, stream_con_usage


# Solo si la credencial de embeddings (API Keys) no trae modelo: es el de los índices
# construidos antes de centralizar (ver ia/embeddings.py).
MODELO_EMBEDDINGS_FABRICA = 'text-embedding-3-small'

class OpenAIProvider(BaseProvider):
    name = 'openai'

    def default_model(self):
        return 'gpt-4o-mini'

    def get_llm(self, apikey, model_name, max_output_tokens, temperature=0.2,
                base_url=None, razonamiento=True):  # razonamiento: sin efecto aquí
        # Import diferido — el paquete no se carga si nunca se usa OpenAI
        from langchain_openai import ChatOpenAI
        # Endpoint externo opcional: si se configura una base_url se usa (proxy /
        # gateway compatible con OpenAI); si no, la API oficial de OpenAI.
        endpoint = (base_url or '').strip() or None
        return ChatOpenAI(
            http_client=cliente_sdk('openai'),
            model=model_name,
            api_key=apikey,
            base_url=endpoint,
            max_tokens=max_output_tokens,
            temperature=temperature,
            timeout=TIMEOUT_LLM_SEGUNDOS,
            max_retries=MAX_REINTENTOS_LLM,
        )

    def get_embeddings(self, apikey, base_url=None, modelo=None):
        from langchain_openai import OpenAIEmbeddings
        return OpenAIEmbeddings(
            http_client=cliente_sdk('openai'),
            model=modelo or MODELO_EMBEDDINGS_FABRICA,
            api_key=apikey,
            timeout=TIMEOUT_LLM_SEGUNDOS,
            max_retries=MAX_REINTENTOS_LLM,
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
