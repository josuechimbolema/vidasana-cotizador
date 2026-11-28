# -*- coding: utf-8 -*-
"""Proveedores LLM y catálogo de modelos disponibles del asistente IA.

Ids alineados al registry de ia/providers/.
"""

PROVEEDOR_GEMINI = 2
PROVEEDOR_OPENAI = 3
PROVEEDOR_CLAUDE = 4
PROVEEDOR_OLLAMA = 5
PROVEEDOR_DEEPSEEK = 6
PROVEEDOR_HUAWEI = 7

PROVEEDOR_IA_CHOICES = (
    (PROVEEDOR_GEMINI, 'GEMINI'),
    (PROVEEDOR_OPENAI, 'OPEN AI'),
    (PROVEEDOR_CLAUDE, 'CLAUDE'),
    (PROVEEDOR_OLLAMA, 'OLLAMA'),
    (PROVEEDOR_DEEPSEEK, 'DEEPSEEK'),
    (PROVEEDOR_HUAWEI, 'HUAWEI MAAS'),
)

# Proveedores que ofrecen API de embeddings (necesarios para construir RAGs).
# Claude y DeepSeek son solo-chat: el RAG debe construirse con otro proveedor.
PROVEEDORES_CON_EMBEDDINGS = (PROVEEDOR_GEMINI, PROVEEDOR_OPENAI, PROVEEDOR_OLLAMA)

PROVEEDOR_EMBEDDINGS_CHOICES = tuple(
    (pid, nombre) for pid, nombre in PROVEEDOR_IA_CHOICES if pid in PROVEEDORES_CON_EMBEDDINGS
)

# Resultado de probar una ApiKey contra su proveedor. Importa distinguirlos porque
# la reacción es distinta: `auth` y `quota` apagan la llave (no va a andar sola),
# `modelo` y `contenido` NO — la credencial está bien, falla el modelo elegido o el
# proveedor filtró ese texto en particular.
ESTADO_PRUEBA_OK = 'ok'
ESTADO_PRUEBA_AUTH = 'auth'
ESTADO_PRUEBA_QUOTA = 'quota'
ESTADO_PRUEBA_MODELO = 'modelo'
ESTADO_PRUEBA_CONTENIDO = 'contenido'
ESTADO_PRUEBA_ERROR = 'error'

ESTADO_PRUEBA_CHOICES = (
    (ESTADO_PRUEBA_OK, 'Responde'),
    (ESTADO_PRUEBA_AUTH, 'Llave inválida'),
    (ESTADO_PRUEBA_QUOTA, 'Sin cupo'),
    (ESTADO_PRUEBA_MODELO, 'Modelo no disponible'),
    (ESTADO_PRUEBA_CONTENIDO, 'Filtro de contenido'),
    (ESTADO_PRUEBA_ERROR, 'Error'),
)

# Los que apagan la llave: no se arregla solo reintentando.
ESTADOS_PRUEBA_APAGAN = (ESTADO_PRUEBA_AUTH, ESTADO_PRUEBA_QUOTA, ESTADO_PRUEBA_ERROR)

# Documentación oficial de precios por proveedor. La pantalla de Catálogo LLM linkea
# acá para que el precio se copie de la fuente y no de memoria. `verificado` es la
# última vez que se contrastó la tarifa cargada contra esa página.
DOCS_PRECIOS_PROVEEDOR = {
    PROVEEDOR_GEMINI:   ('Google Gemini', 'https://ai.google.dev/gemini-api/docs/pricing', '2026-09-02'),
    PROVEEDOR_OPENAI:   ('OpenAI', 'https://platform.openai.com/docs/pricing', '2026-09-02'),
    PROVEEDOR_CLAUDE:   ('Anthropic (Claude)', 'https://platform.claude.com/docs/en/about-claude/pricing', '2026-09-02'),
    PROVEEDOR_OLLAMA:   ('Ollama Cloud (suscripción, no cobra por token)', 'https://ollama.com/pricing', '2026-09-02'),
    PROVEEDOR_DEEPSEEK: ('DeepSeek', 'https://api-docs.deepseek.com/quick_start/pricing', '2026-09-02'),
    PROVEEDOR_HUAWEI:   ('Huawei MaaS — el precio se mira EN LA CONSOLA, no en la lista de DeepSeek',
                         'https://console.huaweicloud.com/modelarts/', '2026-09-02'),
}

# Modelos disponibles por proveedor. Vacío = default del provider.
#
# SEMILLA Y RESPALDO: la fuente viva es la tabla `ia.ModeloLLM` (pantalla Catálogo LLM).
# Esta tupla se usa para sembrarla (`scripts/seed_catalogo_llm.py`) y como respaldo si la
# tabla está vacía o la BD no responde. Alta o baja de modelos: hacerla en la pantalla.
MODELOS_IA_DISPONIBLES = (
    # Gemini: usar SIEMPRE los alias -latest (Google retira los IDs fijos, ej.
    # gemini-2.5-flash murió con 404 en jul/2026; el alias nunca se rompe).
    ('gemini-flash-latest',       '[Gemini] Flash (última versión) — rápido y económico (default)'),
    ('gemini-flash-lite-latest',  '[Gemini] Flash Lite (última versión) — el más barato'),
    ('gemini-pro-latest',         '[Gemini] Pro (última versión) — máxima calidad'),
    ('gpt-4o-mini',               '[OpenAI] GPT-4o Mini — rápido y económico (default)'),
    ('gpt-4o',                    '[OpenAI] GPT-4o — alta calidad'),
    ('gpt-4.1',                   '[OpenAI] GPT-4.1 — máxima calidad'),
    ('gpt-4.1-mini',              '[OpenAI] GPT-4.1 Mini — balanceado'),
    ('gpt-4.1-nano',              '[OpenAI] GPT-4.1 Nano — el más barato'),
    ('claude-haiku-4-5-20251001', '[Claude] Haiku 4.5 — rápido y económico (default)'),
    ('claude-sonnet-5',           '[Claude] Sonnet 5 — balanceado'),
    ('claude-opus-5',             '[Claude] Opus 5 — máxima calidad'),
    ('claude-sonnet-4-6',         '[Claude] Sonnet 4.6 — generación anterior'),
    ('claude-opus-4-7',           '[Claude] Opus 4.7 — generación anterior'),
    ('deepseek-chat',             '[DeepSeek] V3 (deepseek-chat) — muy económico (default)'),
    ('deepseek-reasoner',         '[DeepSeek] Reasoner — razonamiento'),
    ('DeepSeek-V3',               '[Huawei MaaS] DeepSeek V3 — general (default)'),
    ('DeepSeek-R1',               '[Huawei MaaS] DeepSeek R1 — razonamiento'),
    ('Qwen3-32B',                 '[Huawei MaaS] Qwen3 32B'),
    ('GLM-4-32B',                 '[Huawei MaaS] GLM-4 32B'),
    ('llama3.1',                  '[Ollama] Llama 3.1 — Cloud / servidor propio'),
    ('llama3.2',                  '[Ollama] Llama 3.2 — liviano'),
    ('gemma3:12b',                '[Ollama] Gemma 3 12B'),
    ('gpt-oss:120b',              '[Ollama] GPT-OSS 120B'),
    ('mistral',                   '[Ollama] Mistral'),
)

# Modelos de EMBEDDINGS (vectorizan la base de conocimiento). No se ofrecen como
# modelo de chat: van en su propio selector y se tarifan solo por entrada.
MODELOS_EMBEDDINGS_DISPONIBLES = (
    ('gemini-embedding-001',   '[Gemini] Embedding 001 (default)'),
    ('text-embedding-004',     '[Gemini] Text Embedding 004'),
    ('text-embedding-3-small', '[OpenAI] Text Embedding 3 Small — el más barato'),
    ('text-embedding-3-large', '[OpenAI] Text Embedding 3 Large — máxima calidad'),
    ('text-embedding-ada-002', '[OpenAI] Ada 002 — heredado'),
    ('nomic-embed-text',       '[Ollama] Nomic Embed Text'),
)

# Prefijo de etiqueta → id de proveedor, para agrupar MODELOS_IA_DISPONIBLES por
# proveedor (select de modelo dependiente del proveedor en la config de la empresa).
_PREFIJO_LABEL_A_PROVEEDOR = (
    ('[Gemini]', PROVEEDOR_GEMINI),
    ('[OpenAI]', PROVEEDOR_OPENAI),
    ('[Claude]', PROVEEDOR_CLAUDE),
    ('[DeepSeek]', PROVEEDOR_DEEPSEEK),
    ('[Huawei MaaS]', PROVEEDOR_HUAWEI),
    ('[Ollama]', PROVEEDOR_OLLAMA),
)

# Proveedores cuyo catálogo de modelos es abierto (el usuario puede escribir un tag
# propio además de elegir de la lista). Ollama expone cualquier modelo descargado.
PROVEEDORES_MODELO_LIBRE = (PROVEEDOR_OLLAMA,)


def modelos_por_proveedor():
    """{id_proveedor: [(modelo_id, etiqueta), ...]} a partir de MODELOS_IA_DISPONIBLES.
    Sirve para poblar el select de modelo según el proveedor elegido (evita que el
    usuario escriba un modelo inválido que después falla contra la API)."""
    from collections import OrderedDict
    res = OrderedDict()
    for mid, label in MODELOS_IA_DISPONIBLES:
        for prefijo, pid in _PREFIJO_LABEL_A_PROVEEDOR:
            if label.startswith(prefijo):
                res.setdefault(pid, []).append((mid, label))
                break
    return res

# Modelo económico para tareas internas que no necesitan el modelo del chat
# (resumen del historial): el del chat puede ser un "pro" y esas tareas no lo
# necesitan. Solo se usa con la API oficial (sin endpoint propio, donde el modelo
# podría no existir) y, si falla, se reintenta con el modelo de la credencial.
# Interruptor: IA_MODELO_ECONOMICO_TAREAS (default '1').
MODELO_ECONOMICO_POR_PROVEEDOR = {
    PROVEEDOR_GEMINI: 'gemini-flash-lite-latest',
    PROVEEDOR_OPENAI: 'gpt-4.1-nano',
    PROVEEDOR_CLAUDE: 'claude-haiku-4-5-20251001',
    PROVEEDOR_DEEPSEEK: 'deepseek-flash',
}


def modelo_economico(proveedor, base_url=''):
    """Modelo económico para tareas internas, o None si no aplica."""
    if (base_url or '').strip():
        return None
    try:
        from ia.operacion.flags import flag_activo
        if not flag_activo('IA_MODELO_ECONOMICO_TAREAS', '1'):
            return None
    except Exception:
        pass
    try:
        return MODELO_ECONOMICO_POR_PROVEEDOR.get(int(proveedor))
    except (TypeError, ValueError):
        return None
