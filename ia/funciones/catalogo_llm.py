# -*- coding: utf-8 -*-
"""Catálogo de modelos LLM resuelto BD-first: la tabla manda, el código respalda.

Quién consulta qué:

* `ia.consumo.precios.costo_usd` — tarifa vigente de cada modelo (funciones de
  consumo). Antes el precio vivía solo en un dict de código y corregirlo exigía deploy.
* El formulario de ApiKeys — qué modelos se ofrecen y agrupados por qué proveedor.

Resolución de un precio, de mayor a menor prioridad:

    1. Fila activa de `ia.ModeloLLM` con tarifa cargada (pantalla Catálogo LLM).
    2. `PRECIOS_IA_JSON` en Credenciales de API (override de emergencia, heredado).
    3. `PRECIOS_USD_POR_1M` de `ia/consumo/precios.py` (semilla).
    4. `PRECIOS_USD_POR_1M_DEFAULT`.

Todo se cachea 60 segundos en memoria del proceso; guardar una fila del catálogo
invalida de inmediato (`ModeloLLM.save`). Ninguna función de acá lanza: si la BD no
responde (migración pendiente, comando suelto), se devuelve lo del código.
"""
import time

_CACHE_TTL_SEG = 60.0
_CACHE = {'hasta': 0.0, 'precios': {}, 'chat': None, 'embeddings': None, 'por_proveedor': {}}


def invalidar_cache_catalogo():
    _CACHE['hasta'] = 0.0


def _leer_bd():
    if _CACHE['hasta'] > time.time():
        return
    try:
        from ia.models import ModeloLLM
        filas = list(ModeloLLM.objects.filter(status=True).order_by('orden', 'clave'))
    except Exception:
        filas = []
    precios, chat, embeddings, por_proveedor = {}, [], [], {}
    for f in filas:
        if f.precio_entrada is not None and f.precio_salida is not None:
            precios[f.clave] = (f.precio_entrada, f.precio_salida)
        if not f.en_selector:
            continue
        par = (f.clave, f.etiqueta or f.clave)
        if f.es_embedding:
            embeddings.append(par)
        else:
            chat.append(par)
            if f.proveedor:
                por_proveedor.setdefault(f.proveedor, []).append(par)
    _CACHE.update({
        'hasta': time.time() + _CACHE_TTL_SEG,
        'precios': precios,
        'chat': chat or None,
        'embeddings': embeddings or None,
        'por_proveedor': por_proveedor,
    })


def precios_bd():
    """{clave: (usd_entrada_1m, usd_salida_1m)} de las filas con tarifa cargada."""
    _leer_bd()
    return _CACHE['precios']


def precio_cache_bd(clave):
    """Tarifa de caché publicada para ese modelo, o None si el proveedor no la publica."""
    try:
        from ia.models import ModeloLLM
        fila = ModeloLLM.objects.filter(status=True, clave=(clave or '').strip()).first()
        return fila.precio_cache if fila else None
    except Exception:
        return None


def modelos_chat():
    """Opciones del selector de modelos de chat: las filas del catálogo; si no hay
    ninguna marcada, la tupla de `constantes/proveedores.py`."""
    _leer_bd()
    if _CACHE['chat'] is not None:
        return tuple(_CACHE['chat'])
    from ia.constantes.proveedores import MODELOS_IA_DISPONIBLES
    return MODELOS_IA_DISPONIBLES


def modelos_embeddings():
    _leer_bd()
    if _CACHE['embeddings'] is not None:
        return tuple(_CACHE['embeddings'])
    from ia.constantes.proveedores import MODELOS_EMBEDDINGS_DISPONIBLES
    return MODELOS_EMBEDDINGS_DISPONIBLES


def modelos_por_proveedor():
    """{id_proveedor: [(clave, etiqueta), ...]} de los modelos de chat visibles.

    Sale de la columna `proveedor` de la tabla — no de parsear el prefijo de la
    etiqueta. Si la tabla no tiene nada, cae al agrupador por prefijo del código."""
    _leer_bd()
    if _CACHE['por_proveedor']:
        return dict(_CACHE['por_proveedor'])
    from ia.constantes.proveedores import modelos_por_proveedor as _por_prefijo
    return _por_prefijo()


def modelos_por_proveedor_json():
    """El mapa anterior con las claves en texto, listo para incrustar en el template
    (el `<select>` compara contra `select.value`, que siempre es string)."""
    return {str(pid): [list(par) for par in pares]
            for pid, pares in modelos_por_proveedor().items()}
