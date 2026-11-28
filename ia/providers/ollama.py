# -*- coding: utf-8 -*-
"""Provider para Ollama (Cloud oficial o servidor propio).

Soporta DOS modos según cómo esté expuesto el servidor:
- NATIVO: URL directa del Ollama (ej: http://192.168.1.10:11434) — sin API key.
- OPENAI-COMPATIBLE: Ollama detrás de un proxy con autenticación (URL termina
  en /v1 y/o hay API key), ej: http://200.63.107.228:8010/v1 + key Bearer.
  Se detecta solo: si la URL trae /v1 o hay una key que no es URL.
"""

from ia.red.sdk_http import cliente_sdk
from .base import BaseProvider, MAX_REINTENTOS_LLM, TIMEOUT_LLM_SEGUNDOS


# Solo si la credencial de embeddings (API Keys) no trae modelo: es el de los índices
# construidos antes de centralizar (ver ia/embeddings.py).
MODELO_EMBEDDINGS_FABRICA = 'nomic-embed-text'

class OllamaProvider(BaseProvider):
    name = 'ollama'

    def default_model(self):
        return 'llama3.1'

    @staticmethod
    def _resolver_url(apikey, base_url):
        from ia.red.urls import get_ollama_url_default
        url = (base_url or '').strip()
        if not url and (apikey or '').strip().startswith('http'):
            url = apikey.strip()
        return (url or get_ollama_url_default()).rstrip('/')

    @staticmethod
    def _es_modo_openai(url, apikey):
        """True si hay que hablarle al endpoint OpenAI-compatible (/v1/...) en
        vez de a la API nativa de Ollama (/api/...).

        Es el MISMO criterio para chat y para embeddings: si se usan criterios
        distintos, el chat funciona y la construcción del RAG revienta con
        `404 path "/api/embeddings" not found` — el proxy solo expone /v1."""
        key = (apikey or '').strip()
        return url.endswith('/v1') or bool(key and not key.startswith('http'))

    def get_llm(self, apikey, model_name, max_output_tokens, temperature=0.2,
                base_url=None, razonamiento=True):  # razonamiento: sin efecto aquí
        url = self._resolver_url(apikey, base_url)
        key = (apikey or '').strip()
        # Modo OpenAI-compatible: URL con /v1 o key real (no-URL) configurada
        if self._es_modo_openai(url, apikey):
            from langchain_openai import ChatOpenAI
            return ChatOpenAI(
                http_client=cliente_sdk('ollama'),
                model=model_name,
                api_key=key or 'ollama',  # el endpoint compat exige un valor
                base_url=url if url.endswith('/v1') else url + '/v1',
                max_tokens=max_output_tokens,
                temperature=temperature,
                timeout=TIMEOUT_LLM_SEGUNDOS,
                max_retries=MAX_REINTENTOS_LLM,
                # Sin esto el streaming no trae usage y el consumo del chat iba siempre estimado.
                stream_usage=True,
            )
        # Modo nativo Ollama
        from langchain_community.chat_models import ChatOllama
        return ChatOllama(
            model=model_name,
            base_url=url,
            num_predict=max_output_tokens,
            temperature=temperature,
            timeout=TIMEOUT_LLM_SEGUNDOS,
        )

    def get_embeddings(self, apikey, base_url=None, model_name=None, modelo=None):
        """Embeddings por el mismo canal que el chat.

        Antes esto SIEMPRE usaba la API nativa (`/api/embeddings`), aunque el
        servidor estuviera detrás de un proxy que solo habla OpenAI: construir
        un RAG fallaba con `404 path "/api/embeddings" not found` mientras el
        chat andaba bien."""
        url = self._resolver_url(apikey, base_url)
        key = (apikey or '').strip()
        modelo = (modelo or model_name or '').strip() or MODELO_EMBEDDINGS_FABRICA

        if self._es_modo_openai(url, apikey):
            from langchain_openai import OpenAIEmbeddings
            return OpenAIEmbeddings(
                http_client=cliente_sdk('ollama'),
                model=modelo,
                api_key=key or 'ollama',   # el endpoint compat exige un valor
                base_url=url if url.endswith('/v1') else url + '/v1',
                # El proxy no expone el tokenizador de OpenAI: sin esto langchain
                # intenta contar tokens con tiktoken y manda ids en vez de texto.
                check_embedding_ctx_length=False,
                timeout=TIMEOUT_LLM_SEGUNDOS,
                max_retries=MAX_REINTENTOS_LLM,
            )

        from langchain_community.embeddings import OllamaEmbeddings
        return OllamaEmbeddings(model=modelo, base_url=url)

    def extract_tokens(self, ai_message):
        """Los demás providers reportan usage_metadata; Ollama depende del modo:
        - OpenAI-compatible (ChatOpenAI): token_usage en response_metadata.
        - Nativo (ChatOllama): campos crudos del server (prompt_eval_count /
          eval_count). Sin este fallback el consumo quedaba en 0 tokens y el
        reporte marcaba costo $0 aunque fuera Ollama Cloud."""
        entrada, salida = super().extract_tokens(ai_message)
        if entrada or salida:
            return entrada, salida
        meta = getattr(ai_message, 'response_metadata', {}) or {}
        usage = meta.get('token_usage', {}) or {}
        if usage:
            return (
                usage.get('prompt_tokens', 0) or 0,
                usage.get('completion_tokens', 0) or 0,
            )
        # ChatOllama nativo: a veces en response_metadata, a veces en generation_info
        gen = getattr(ai_message, 'generation_info', {}) or {}
        return (
            meta.get('prompt_eval_count', 0) or gen.get('prompt_eval_count', 0) or 0,
            meta.get('eval_count', 0) or gen.get('eval_count', 0) or 0,
        )
