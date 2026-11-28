# -*- coding: utf-8 -*-
"""Provider para Google Gemini.

Va por el endpoint OpenAI-compatible de Google (generativelanguage) usando
`langchain-openai`: el paquete nativo `langchain-google-genai` exige Python >= 3.9
en todas sus versiones y el servidor corre 3.8. Chat y embeddings funcionan igual
(incluidos los gemini-2.5) con la misma API key de Google AI Studio.
"""

from ia.red.sdk_http import cliente_sdk
from .base import BaseProvider, MAX_REINTENTOS_LLM, TIMEOUT_LLM_SEGUNDOS, stream_con_usage

def _conservar_firmas_de_pensamiento():
    """Gemini 3 exige que cada llamada a herramienta que se le devuelve lleve la
    firma de pensamiento que él mandó (`extra_content.google.thought_signature`);
    sin ella responde 400 ("Function call is missing a thought_signature").
    langchain-openai 0.1 guarda la llamada cruda en `additional_kwargs` pero al
    reenviarla la rearma sin ese campo: se le vuelve a pegar por id. Otros
    proveedores no mandan `extra_content`, así que para ellos no cambia nada."""
    try:
        from langchain_core.messages import AIMessage
        from langchain_openai.chat_models import base as lc_base
    except ImportError:
        # Sin el stack de IA (p. ej. el intérprete de mod_wsgi) el resto del
        # sistema tiene que levantar igual: no hay nada que parchear.
        return
    original = lc_base._convert_message_to_dict
    if getattr(original, '_conserva_firmas', False):
        return

    def convertir(message):
        dato = original(message)
        if isinstance(message, AIMessage) and dato.get('tool_calls'):
            extras = {tc.get('id'): tc['extra_content']
                      for tc in (message.additional_kwargs.get('tool_calls') or [])
                      if isinstance(tc, dict) and tc.get('extra_content')}
            if extras:
                for tc in dato['tool_calls']:
                    if tc.get('id') in extras:
                        tc['extra_content'] = extras[tc['id']]
        return dato
    convertir._conserva_firmas = True
    lc_base._convert_message_to_dict = convertir


_conservar_firmas_de_pensamiento()

# Tokens de salida extra cuando se pide razonamiento bajo: el "thinking" comparte
# el tope con la respuesta y sin reserva podía comérsela.
RESERVA_RAZONAMIENTO_BAJO = 2048
# Reserva cuando SÍ razona (el chat): solo se paga lo que el modelo use.
RESERVA_THINKING = 1024


# Solo si la credencial de embeddings (API Keys) no trae modelo: es el de los índices
# construidos antes de centralizar (ver ia/embeddings.py).
MODELO_EMBEDDINGS_FABRICA = 'gemini-embedding-001'
LOTE_EMBEDDINGS = 100   # máximo de textos por petición que acepta Gemini

class GeminiProvider(BaseProvider):
    name = 'gemini'

    # IDs viejos que Google ya retiró (404) → alias -latest equivalente. Así los
    # empresas con el modelo viejo guardado siguen funcionando sin reconfigurar.
    MODELOS_RETIRADOS = {
        'gemini-2.5-flash': 'gemini-flash-latest',
        'gemini-2.5-flash-lite': 'gemini-flash-lite-latest',
        'gemini-2.5-pro': 'gemini-pro-latest',
        'gemini-1.5-flash': 'gemini-flash-lite-latest',
        'gemini-1.5-pro': 'gemini-pro-latest',
    }

    def default_model(self):
        return 'gemini-flash-latest'

    def get_llm(self, apikey, model_name, max_output_tokens, temperature=0.2,
                base_url=None, razonamiento=True):
        from langchain_openai import ChatOpenAI
        from ia.red.urls import get_gemini_base_url
        model_name = self.MODELOS_RETIRADOS.get((model_name or '').strip(), model_name)
        kwargs = dict(
            model=model_name,
            api_key=apikey,
            base_url=get_gemini_base_url(),
            max_tokens=max_output_tokens,
            temperature=temperature,
            timeout=TIMEOUT_LLM_SEGUNDOS,
            max_retries=MAX_REINTENTOS_LLM,
        )
        # Tareas estructuradas (extracción de PDFs, resumen de memoria, juez del
        # banco de pruebas) piden `razonamiento=False`: se baja el "thinking" con
        # reasoning_effort='low', el único control que aceptan todos los alias
        # (medido el 2026-09-27 contra el endpoint OpenAI-compatible):
        #   - thinking_budget=0 → 400 en gemini-flash-lite-latest y en los "pro"
        #     ("only works in thinking mode");
        #   - reasoning_effort='none'/'minimal' → 400 en flash y pro.
        # Como Google cambia el modelo detrás de cada alias -latest, no se usan
        # reglas por modelo. En Gemini el razonamiento comparte el tope de salida,
        # así que se suma una reserva: solo se paga lo que se usa.
        #
        # langchain-openai 0.3 declara `reasoning_effort` como campo propio: va
        # explícito, no en model_kwargs (ahí lanza ValueError al construir).
        if not razonamiento:
            kwargs['max_tokens'] = (max_output_tokens or 0) + RESERVA_RAZONAMIENTO_BAJO
        else:
            # Gemini 2.5+ cobra el "thinking" como salida Y lo descuenta del MISMO
            # `max_tokens` que la respuesta. Con el tope pelado (800 por defecto) el
            # razonamiento se comía el presupuesto y al cliente le llegaba la respuesta
            # cortada a media frase (medido acá: 2.502 de entrada, 32 de salida). El
            # tope del bróker significa "largo de la RESPUESTA": la reserva va encima.
            kwargs['max_tokens'] = (max_output_tokens or 0) + RESERVA_THINKING
            kwargs['reasoning_effort'] = 'low'
        kwargs['http_client'] = cliente_sdk('gemini')
        return ChatOpenAI(**kwargs)

    def get_embeddings(self, apikey, base_url=None, modelo=None):
        from langchain_openai import OpenAIEmbeddings
        from ia.red.urls import get_gemini_base_url
        # check_embedding_ctx_length=False: manda el texto crudo (el pre-tokenizado
        # con tiktoken solo lo entiende OpenAI real). Cambiar de modelo de embeddings
        # invalida los FAISS ya construidos (dimensiones distintas).
        return OpenAIEmbeddings(
            http_client=cliente_sdk('gemini'),
            model=modelo or MODELO_EMBEDDINGS_FABRICA,
            api_key=apikey,
            base_url=(base_url or '').strip() or get_gemini_base_url(),
            timeout=TIMEOUT_LLM_SEGUNDOS,
            max_retries=MAX_REINTENTOS_LLM,
            check_embedding_ctx_length=False,
            # Gemini acepta como máximo 100 textos por petición de embeddings; el SDK
            # manda 1000 por defecto. Un PDF de más de 100 fragmentos fallaba entero y
            # el RAG quedaba solo con el índice de texto (sin búsqueda semántica).
            chunk_size=LOTE_EMBEDDINGS,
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
