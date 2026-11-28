# -*- coding: utf-8 -*-
"""Registro del consumo de IA (una fila por llamada) de todos los agentes."""
import logging

from ia.consumo.precios import costo_usd, costo_usd_ollama

logger = logging.getLogger(__name__)


def registrar_consumo(empresa, origen, tokens_entrada, tokens_salida, modelo,
                      proveedor, conversacion=None, metadatos=None, credencial=None,
                      base_url='', estricto=False):
    """Registro de consumo por empresa. Nunca lanza — perder un registro no debe
    romper el turno del cliente. `credencial` (API Key del pool) permite el reporte
    de cuánto le pagamos a cada proveedor por llave."""
    try:
        proveedor = str(proveedor or '').strip().lower()
        proveedor = {'2': 'gemini', '3': 'openai', '4': 'claude', '5': 'ollama',
                     '6': 'deepseek', '7': 'huawei', 'anthropic': 'claude', 'open ai': 'openai'}.get(proveedor, proveedor)
        total = (tokens_entrada or 0) + (tokens_salida or 0)
        facturables = None
        if proveedor == 'cache':
            from decimal import Decimal
            costo = Decimal('0')
        elif str((metadatos or {}).get('modo') or '').startswith('voz_live'):
            from ia.consumo.precios import costo_usd_live
            costo = costo_usd_live(modelo, tokens_entrada, tokens_salida,
                                   (metadatos or {}).get('tokens_detalle'))
        elif proveedor == 'ollama':
            # Ollama Cloud cobra por token según el modelo: se usa la tarifa de
            # Parámetros IA (IA Administrador).
            costo = costo_usd_ollama(modelo, tokens_entrada or 0, tokens_salida or 0)
        else:
            # Los tokens servidos por el caché del proveedor se tarifan al
            # factor reducido (Gemini 0.25×, OpenAI 0.5×, Claude 0.1×…): antes
            # se medían pero se cobraba la entrada completa y el Centro de IA
            # sobreestimaba el gasto real.
            from ia.consumo.precios import tokens_entrada_facturables
            cacheados = (metadatos or {}).get('tokens_cacheados') or 0
            facturables = tokens_entrada_facturables(
                tokens_entrada or 0, cacheados, proveedor, modelo=modelo)
            costo = costo_usd(modelo, facturables, tokens_salida or 0)
        # Trazas sin NUL (Postgres) ni secretos/PII (keys, correos, teléfonos).
        from ia.motor.sanitizar import sin_nulos, sin_secretos
        detalle = sin_secretos(sin_nulos(dict(metadatos or {})))
        from ia.operacion.trazabilidad import datos_traza_actual
        detalle = dict(datos_traza_actual(), **detalle)
        detalle['costo_usd'] = str(costo)
        from ia.consumo.precios import PRECIOS_USD_POR_1M, _precios_bd
        detalle['tarifa_estimada'] = bool(proveedor not in ('cache', 'ollama') and
                                         modelo not in PRECIOS_USD_POR_1M and modelo not in _precios_bd())
        from ia.consumo.tarifas import cotizar_version
        detalle.setdefault('region', getattr(credencial, 'region_facturacion', 'global'))
        costo, version = cotizar_version(proveedor, modelo, tokens_entrada, tokens_salida, detalle, costo)
        detalle.update(version)
        detalle['costo_usd'] = str(costo)
        if base_url:
            from ia.red.http import url_publicable
            detalle['endpoint_configurado'] = url_publicable(base_url)
        if facturables is not None and facturables != (tokens_entrada or 0):
            # Trazabilidad del descuento: entrada equivalente que se tarifó.
            detalle['tokens_entrada_facturables'] = facturables
        from ia.models import ConsumoIA
        ConsumoIA.objects.create(
            empresa=empresa, conversacion=conversacion, origen=origen,
            tokens_entrada=tokens_entrada or 0, tokens_salida=tokens_salida or 0,
            tokens_total=total, modelo=modelo, proveedor=proveedor, credencial=credencial,
            costo_usd=costo, metadatos=detalle,
        )
    except Exception:
        logger.exception('No se pudo registrar el consumo IA (empresa=%s origen=%s modelo=%s)',
                         getattr(empresa, 'pk', None), origen, modelo)
        if estricto:
            raise
