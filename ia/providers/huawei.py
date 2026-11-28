# -*- coding: utf-8 -*-
"""Provider para Huawei Cloud MaaS (ModelArts Studio).

Expone modelos del catálogo Huawei (DeepSeek-V3/R1, Qwen, GLM, etc.) por una API
compatible con OpenAI, autenticada con Bearer. La base URL depende de la región:
se resuelve en get_huawei_maas_base_url() (Configuración del Sistema tab
"Configuración IA" → credenciales.json → default).
"""

from ia.red.sdk_http import cliente_sdk
from .base import BaseProvider, MAX_REINTENTOS_LLM, TIMEOUT_LLM_SEGUNDOS, stream_con_usage


# Hasta este tope de salida no se razona: las respuestas del chat no lo necesitan.
UMBRAL_SIN_RAZONAMIENTO = 4000


class HuaweiProvider(BaseProvider):
    name = 'huawei'

    def default_model(self):
        return 'DeepSeek-V3'

    def _base_url(self):
        from ia.red.urls import get_huawei_maas_base_url
        return get_huawei_maas_base_url()

    def get_llm(self, apikey, model_name, max_output_tokens, temperature=0.2,
                base_url=None, razonamiento=True):
        from langchain_openai import ChatOpenAI
        kwargs = dict(
            http_client=cliente_sdk('huawei'),
            model=model_name,
            api_key=apikey,
            # Prioridad: endpoint regional de la empresa → default de constantes
            base_url=(base_url or '').rstrip('/') or self._base_url(),
            max_tokens=max_output_tokens,
            temperature=temperature,
            timeout=TIMEOUT_LLM_SEGUNDOS,
            max_retries=MAX_REINTENTOS_LLM,
        )
        extra = self._sin_razonamiento(model_name, max_output_tokens, razonamiento)
        if extra:
            try:
                return ChatOpenAI(extra_body=extra, **kwargs)
            except (TypeError, ValueError):
                pass  # SDK sin `extra_body`: el modelo razona como antes
        return ChatOpenAI(**kwargs)

    @staticmethod
    def _sin_razonamiento(model_name, max_output_tokens, razonamiento):
        """Cuerpo extra que apaga el razonamiento de DeepSeek V4/V4.1 en el MaaS.

        Portado de backmanagercne (providers/llm/huawei.py, bd392dd): con tope corto
        esos modelos gastan TODO `max_tokens` en `reasoning_content` y devuelven
        content vacío; en un día pico el razonamiento fue el 28 % del gasto. El MaaS
        cambió de forma sin aviso: V4.1 respeta `thinking.type=disabled` o
        `chat_template_kwargs`, según la semana, y se le mandan las dos. A V3 (sin
        razonamiento) y a R1 (solo razona) no se les manda nada."""
        nombre = (model_name or '').lower()
        if 'v4' not in nombre:
            return None
        if razonamiento and not (max_output_tokens and max_output_tokens <= UMBRAL_SIN_RAZONAMIENTO):
            return None
        extra = {'thinking': {'type': 'disabled'}}
        if 'v4.1' in nombre:
            extra['chat_template_kwargs'] = {'thinking': False}
        return extra

    def get_embeddings(self, apikey, base_url=None, modelo=None):
        raise NotImplementedError(
            'Huawei MaaS no expone embeddings compatibles aquí. Configura el RAG con '
            'Gemini, OpenAI u Ollama; el chat de la empresa sí puede usar Huawei.'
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
