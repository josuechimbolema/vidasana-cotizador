# -*- coding: utf-8 -*-
"""Precios USD de los modelos LLM y cálculo de costo del consumo de tokens.

Precios USD por 1 MILLÓN de tokens, separados (entrada, salida) — así el
reporte de consumo refleja el costo real del proveedor.

FUENTE VIVA: la tabla `ia.ModeloLLM` (pantalla Catálogo LLM). Este dict quedó
como SEMILLA y respaldo — se siembra con `scripts/seed_catalogo_llm.py` y solo
responde para los modelos que la tabla no tenga cargados. Un precio que cambió
se corrige en la pantalla, no acá.
"""
from datetime import date
from decimal import Decimal

PRECIOS_USD_POR_1M = {
    # modelo: (entrada, salida)
    'gemini-flash-latest':       (Decimal('0.30'), Decimal('2.50')),
    'gemini-flash-lite-latest':  (Decimal('0.10'), Decimal('0.40')),
    'gemini-pro-latest':         (Decimal('1.25'), Decimal('10.00')),
    # IDs viejos por si alguna empresa los tiene guardados (tarifa equivalente)
    'gemini-2.5-flash':          (Decimal('0.30'), Decimal('2.50')),
    'gemini-2.5-flash-lite':     (Decimal('0.10'), Decimal('0.40')),
    'gemini-2.5-pro':            (Decimal('1.25'), Decimal('10.00')),
    'gpt-4o-mini':               (Decimal('0.15'), Decimal('0.60')),
    'gpt-4o':                    (Decimal('2.50'), Decimal('10.00')),
    'gpt-4.1':                   (Decimal('2.00'), Decimal('8.00')),
    'gpt-4.1-mini':              (Decimal('0.40'), Decimal('1.60')),
    'gpt-4.1-nano':              (Decimal('0.10'), Decimal('0.40')),
    'claude-haiku-4-5-20251001': (Decimal('1.00'), Decimal('5.00')),
    'claude-sonnet-4-6':         (Decimal('3.00'), Decimal('15.00')),
    'claude-opus-4-7':           (Decimal('5.00'), Decimal('25.00')),
    # DeepSeek: tarifa de hora pico (oct/2026); fuera de pico cobra la mitad.
    'deepseek-flash':            (Decimal('0.30'), Decimal('1.20')),
    'deepseek-v4-pro':           (Decimal('1.32'), Decimal('3.96')),
    'deepseek-chat':             (Decimal('0.27'), Decimal('1.10')),   # retirado, histórico
    'DeepSeek-V3':               (Decimal('0.27'), Decimal('1.10')),
    'DeepSeek-R1':               (Decimal('0.55'), Decimal('2.19')),
    'Qwen3-32B':                 (Decimal('0.30'), Decimal('0.60')),
    'GLM-4-32B':                 (Decimal('0.30'), Decimal('0.60')),
    # Voz: texto a voz de Gemini (entrada texto, salida audio). Lista oficial sep/2026.
    'gemini-3.8-flash-lite-tts': (Decimal('0.50'), Decimal('6.00')),
    'gemini-3.8-flash-tts':      (Decimal('0.50'), Decimal('9.00')),
    'gemini-3.8-flash':          (Decimal('0.75'), Decimal('3.75')),
    # Modelos de EMBEDDINGS (solo entrada; la salida no aplica → 0). Se listan
    # aquí para que costo_usd() tarife bien la construcción de RAG y el
    # aprendizaje por feedback: antes caían al DEFAULT de chat ($0.50/1M) y el
    # costo de vectorizar salía inflado 3-25×. Verificar contra la lista oficial.
    'gemini-embedding-001':      (Decimal('0.15'), Decimal('0')),
    'text-embedding-004':        (Decimal('0.15'), Decimal('0')),
    'text-embedding-3-small':    (Decimal('0.02'), Decimal('0')),
    'text-embedding-3-large':    (Decimal('0.13'), Decimal('0')),
    'text-embedding-ada-002':    (Decimal('0.10'), Decimal('0')),
    # Fallback genérico cuando no se pudo capturar el modelo real de embeddings.
    'embeddings':                (Decimal('0.10'), Decimal('0')),
    # Ollama NO va por esta tabla: se tarifa con costo_usd_ollama() (imputado).
}
PRECIOS_USD_POR_1M_DEFAULT = (Decimal('0.50'), Decimal('2.00'))
_MILLON = Decimal(1000000)


# ---------------------------------------------------------------------------
# Override de precios desde BD (sin deploy). Clave PRECIOS_IA_JSON en
# /seguridad/configuracion/ (tab Credenciales API) con un JSON
# {"modelo": [usd_entrada_1m, usd_salida_1m], ...}. Las filas de BD PISAN al
# dict de código; lo no listado sigue con el precio hardcodeado. Cache 60 s.
# Resuelve la nota "verificar contra la lista oficial periódicamente": ahora
# se corrige un precio desde la pantalla, sin tocar código.
# ---------------------------------------------------------------------------
_precios_bd_cache = {'hasta': 0.0, 'valor': {}}


def _precios_bd():
    import json
    import time as _time
    ahora = _time.time()
    if ahora < _precios_bd_cache['hasta']:
        return _precios_bd_cache['valor']
    valor = {}
    try:
        from seguridad.funciones_credenciales_api import get_credencial
        crudo = get_credencial('PRECIOS_IA_JSON')
        if crudo:
            for k, v in (json.loads(crudo) or {}).items():
                valor[str(k).strip()] = (Decimal(str(v[0])), Decimal(str(v[1])))
    except Exception:
        valor = {}
    _precios_bd_cache['valor'] = valor
    _precios_bd_cache['hasta'] = ahora + 60
    return valor


def _precios_catalogo():
    """Tarifas del catálogo administrable (tabla `ia.ModeloLLM`). Manda sobre todo lo
    demás: es la pantalla donde se corrige un precio sin deploy. Nunca lanza."""
    try:
        from ia.funciones.catalogo_llm import precios_bd
        return precios_bd()
    except Exception:
        return {}


def costo_usd(modelo, tokens_entrada, tokens_salida=0):
    """Costo estimado en USD con precio real separado entrada/salida.

    Orden de resolución de la tarifa: catálogo LLM (tabla) → PRECIOS_IA_JSON →
    dict de este archivo → default.

    Compat: si se llama con un solo total (llamadas viejas), se tarifa todo
    como entrada — estimación conservadora."""
    clave = (modelo or '').strip()
    precios = PRECIOS_USD_POR_1M.get(clave, PRECIOS_USD_POR_1M_DEFAULT)
    # Promoción publicada por Google hasta fin de 2026; el catálogo y los overrides
    # explícitos conservan prioridad.
    if clave in MODELOS_PROMO_GEMINI and date.today() >= date(2027, 1, 1):
        precios = tuple(p * 2 for p in precios)
    entrada_1m, salida_1m = _precios_catalogo().get(clave, _precios_bd().get(clave, precios))
    costo = (Decimal(tokens_entrada or 0) / _MILLON) * entrada_1m
    costo += (Decimal(tokens_salida or 0) / _MILLON) * salida_1m
    return costo.quantize(Decimal('0.000001'))


MODELOS_PROMO_GEMINI = ('gemini-3.8-flash', 'gemini-3.8-flash-tts', 'gemini-3.8-flash-lite-tts')

MODELOS_LIVE_TARIFADOS = ('gemini-3.8-live', 'gemini-3.8-live-extended-thinking',
                          'gemini-3.1-flash-live-preview')


def costo_usd_live(modelo, tokens_entrada, tokens_salida, detalle):
    """Tarifa multimodal Google estándar; respeta los totales ya limitados.

    El uso Live proviene del navegador y sigue siendo referencial. Si falta
    desglose, se estima el remanente como audio, sin presentarlo como factura.
    Fuente: ai.google.dev/gemini-api/docs/pricing, verificada 2026-09-25.
    """
    if modelo not in MODELOS_LIVE_TARIFADOS:
        return costo_usd(modelo, tokens_entrada, tokens_salida)
    detalle = detalle if isinstance(detalle, dict) else {}
    costo = Decimal('0')
    for sentido, total, tarifas in (
            ('entrada', tokens_entrada, {'TEXT': '0.75', 'IMAGE': '1', 'VIDEO': '1', 'AUDIO': '3'}),
            ('salida', tokens_salida, {'TEXT': '4.5', 'AUDIO': '12'})):
        restante = max(0, int(total or 0))
        for modalidad, tarifa in tarifas.items():
            try:
                cantidad = min(restante, max(0, int(detalle.get(sentido + '_' + modalidad) or 0)))
            except (TypeError, ValueError, OverflowError):
                cantidad = 0
            costo += Decimal(cantidad) * Decimal(tarifa) / _MILLON
            restante -= cantidad
        costo += Decimal(restante) * Decimal(tarifas['AUDIO']) / _MILLON
    return costo.quantize(Decimal('0.000001'))


# ---------------------------------------------------------------------------
# Descuento por tokens servidos desde el CACHÉ del proveedor
# ---------------------------------------------------------------------------
# El prefijo estable del prompt (reordenado por volatilidad) hace que el
# proveedor sirva parte de la entrada desde su caché a tarifa reducida. Hasta
# ahora medíamos `tokens_cacheados` pero tarifábamos la entrada COMPLETA: el
# Centro de IA sobreestimaba el gasto y no reflejaba el ahorro del caché.
# Factores según la lista pública de cada proveedor (cached input / input):
#   Gemini implicit caching 0.25× · OpenAI 0.5× · Anthropic cache-read 0.1× ·
#   DeepSeek cache-hit ~0.25×. Default 0.5 (conservador) para el resto.
FACTOR_CACHE_POR_PROVEEDOR = {
    'gemini':    Decimal('0.25'),
    'openai':    Decimal('0.5'),
    'claude':    Decimal('0.1'),
    'anthropic': Decimal('0.1'),
    'deepseek':  Decimal('0.25'),
}
FACTOR_CACHE_DEFAULT = Decimal('0.5')


def tokens_entrada_facturables(tokens_entrada, tokens_cacheados, proveedor='', modelo=''):
    """Entrada EQUIVALENTE a tarifa plena: los tokens cacheados se cuentan al
    factor del proveedor. Si el dato de cacheados es inconsistente (mayor que
    la entrada, negativo, no numérico) se factura completo — conservador."""
    try:
        entrada = int(tokens_entrada or 0)
        cacheados = int(tokens_cacheados or 0)
    except (TypeError, ValueError):
        return tokens_entrada or 0
    if cacheados <= 0 or cacheados > entrada:
        return entrada
    factor = FACTOR_CACHE_POR_PROVEEDOR.get(
        (proveedor or '').strip().lower(), FACTOR_CACHE_DEFAULT)
    # GPT-4.1 (incluye mini/nano y snapshots): caché al 25 % de la entrada.
    if proveedor == 'openai' and (modelo or '').startswith('gpt-4.1'):
        factor = Decimal('0.25')
    return entrada - cacheados + int(Decimal(cacheados) * factor)


# ---------------------------------------------------------------------------
# Ollama — costo por token
# ---------------------------------------------------------------------------
# Ollama Cloud cobra por token con tarifa por modelo, descontada de los créditos
# del plan (Pro: $20/mes incluye $60 en créditos; ver ollama.com/pricing).
# gemma4, verificado el 2026-09-24: $0,14 entrada / $0,40 salida por 1M tokens.
# Orden de resolución:
#   1. Catálogo LLM y tag específico en PRECIOS_USD_POR_1M_OLLAMA.
#   2. Precios de «IA del sistema» (Asistente IA).
#   3. PRECIOS_USD_POR_1M_DEFAULT.
# Antes se imputaba $33,33 por 1M (suscripción repartida entre tokens
# estimados): unas 200 veces la tarifa real, inflaba todos los reportes.
# Un servidor Ollama propio no cobra por token: ahí conviene poner 0 o el costo
# del servidor repartido.
PRECIOS_USD_POR_1M_OLLAMA = {
    # 'gpt-oss:120b':   (Decimal('0.00'), Decimal('0.00')),
    # 'qwen3-coder:480b': (Decimal('0.00'), Decimal('0.00')),
}


def _precios_ollama_configurados():
    """(entrada, salida) imputados desde Configuración del Sistema; None si no
    hay registro/valores. Nunca lanza."""
    try:
        from seguridad.models import Configuracion
        confi = Configuracion.objects.only(
            'id', 'ia_ollama_precio_entrada', 'ia_ollama_precio_salida').first()
        if confi and (confi.ia_ollama_precio_entrada is not None
                      or confi.ia_ollama_precio_salida is not None):
            return (Decimal(confi.ia_ollama_precio_entrada or 0),
                    Decimal(confi.ia_ollama_precio_salida or 0))
    except Exception:
        pass
    return None


def costo_usd_ollama(modelo, tokens_entrada, tokens_salida=0):
    """Costo imputado de cualquier uso de Ollama (Cloud o servidor propio):
    catálogo LLM → tag específico de este archivo → precios de Configuración del
    Sistema → DEFAULT.

    El catálogo va primero porque ahí es donde se carga la referencia de costo de
    un tag de Ollama Cloud (la suscripción no factura por token, pero necesitamos
    un número para calcular el margen)."""
    clave = (modelo or '').strip()
    precios = _precios_catalogo().get(clave) or PRECIOS_USD_POR_1M_OLLAMA.get(clave)
    if precios is None:
        precios = _precios_ollama_configurados() or PRECIOS_USD_POR_1M_DEFAULT
    entrada_1m, salida_1m = precios
    costo = (Decimal(tokens_entrada or 0) / _MILLON) * entrada_1m
    costo += (Decimal(tokens_salida or 0) / _MILLON) * salida_1m
    return costo.quantize(Decimal('0.000001'))


# ---------------------------------------------------------------------------
# Orígenes de consumo de tokens (para clasificar el gasto en los reportes)
# ---------------------------------------------------------------------------
ORIGEN_CHAT = 'chat'
ORIGEN_EMBEDDING = 'embedding'
ORIGEN_FEEDBACK_RAG = 'feedback_rag'
ORIGEN_EXTRACCION = 'extraccion_pdf'
ORIGEN_RESUMEN = 'resumen'
# Prueba de conocimiento desde el panel de RAGs. Va con origen propio para que el
# gasto de las pruebas del administrador no se confunda con el de los clientes.
ORIGEN_PRUEBA_RAG = 'prueba_rag'
ORIGEN_CONSUMO_CHOICES = (
    (ORIGEN_CHAT, 'Chat de cotización'),
    (ORIGEN_EMBEDDING, 'Construcción de RAG'),
    (ORIGEN_FEEDBACK_RAG, 'Aprendizaje por feedback'),
    (ORIGEN_EXTRACCION, 'Extracción de datos de PDF (importación)'),
    (ORIGEN_RESUMEN, 'Resumen de historial de conversación'),
    (ORIGEN_PRUEBA_RAG, 'Prueba de conocimiento (panel)'),
)

# ---------------------------------------------------------------------------
# Gasto de VOZ: regla ÚNICA para Consumo IA y Conversaciones IA
# ---------------------------------------------------------------------------
# Es voz lo que cobra la voz misma: Gemini Live (`voz_live*`), el texto a voz
# que lee las respuestas (`voz_tts`) y el resumen de memoria de la voz
# (`voz_resumen`), todos con `metadatos.modo` que empieza con este prefijo. El
# chatbot que contesta una pregunta hablada es gasto del MOTOR (modo del turno).
PREFIJO_MODO_VOZ = 'voz_'


def q_gasto_de_voz(campo_modo='_modo'):
    """Q sobre la anotación con `metadatos.modo` (KeyTextTransform)."""
    from django.db.models import Q
    return Q(**{'%s__startswith' % campo_modo: PREFIJO_MODO_VOZ})
