# -*- coding: utf-8 -*-
"""Tarifas con vigencia y fotografía por consumo; no recalcula el histórico."""
from decimal import Decimal
from django.utils import timezone

VERSION = '2026-09-25.3'


def cotizar_version(proveedor, modelo, entrada, salida, metadatos, costo_previo):
    from ia.models import TarifaIA
    from ia.consumo.precios import (
        costo_usd,
        PRECIOS_USD_POR_1M,
        PRECIOS_USD_POR_1M_DEFAULT,
        FACTOR_CACHE_POR_PROVEEDOR,
        FACTOR_CACHE_DEFAULT,
        _precios_bd,
    )
    region = str(metadatos.get('region') or 'global').strip().lower()
    tarifa = TarifaIA.objects.filter(status=True, proveedor=proveedor, modelo=modelo,
        region=region, vigente_desde__lte=timezone.now().date()).order_by('-vigente_desde', '-id').first()
    meta = {'tarifa_version': VERSION, 'region': region}
    if proveedor == 'cache' or (proveedor == 'ollama' and not tarifa) or str(metadatos.get('modo', '')).startswith('voz_live'):
        meta['tarifa_tipo'] = 'multimodal' if str(metadatos.get('modo', '')).startswith('voz_live') else proveedor
        meta['tarifa_snapshot'] = {'costo_usd': str(costo_previo), 'version': VERSION}
        if proveedor == 'ollama':
            from ia.consumo.precios import costo_usd_ollama
            meta['tarifa_snapshot'].update(entrada=str(costo_usd_ollama(modelo, 1000000, 0)),
                                          salida=str(costo_usd_ollama(modelo, 0, 1000000)))
        elif meta['tarifa_tipo'] == 'multimodal':
            from ia.consumo.precios import MODELOS_LIVE_TARIFADOS
            if modelo in MODELOS_LIVE_TARIFADOS:
                meta['tarifa_snapshot'].update(entrada={'TEXT': '.75', 'IMAGE': '1', 'VIDEO': '1', 'AUDIO': '3'},
                                              salida={'TEXT': '4.5', 'AUDIO': '12'})
                meta['tarifa_fuente'] = 'https://ai.google.dev/gemini-api/docs/pricing'
            meta['tarifa_estimada'] = True  # El uso Live lo declara el navegador.
        if proveedor != 'cache':
            meta['region_sin_tarifa'] = region != 'global'
        if meta['tarifa_tipo'] == 'multimodal' and tarifa:
            # Una tabla de tokens de texto no representa precios de audio/video.
            meta['tarifa_texto_no_aplicable_live'] = tarifa.pk
        return costo_previo, meta
    if tarifa:
        precios = {k: getattr(tarifa, k) for k in ('entrada', 'salida', 'cache_lectura', 'cache_escritura_5m', 'cache_escritura_1h')}
        meta.update(tarifa_version='bd:%s' % tarifa.pk, tarifa_fuente=tarifa.fuente, tarifa_estimada=False)
    else:
        # Respeta los overrides legacy y promociones del catálogo central.
        precio_in, precio_out = costo_usd(modelo, 1000000, 0), costo_usd(modelo, 0, 1000000)
        factor = FACTOR_CACHE_POR_PROVEEDOR.get(proveedor, FACTOR_CACHE_DEFAULT)
        if proveedor == 'openai' and modelo.startswith('gpt-4.1'):
            factor = Decimal('.25')
        if proveedor == 'gemini' and modelo.startswith(('gemini-2.5', 'gemini-3')):
            factor = Decimal('.1')
        precios = dict(entrada=precio_in, salida=precio_out, cache_lectura=precio_in*factor,
            cache_escritura_5m=precio_in*Decimal('1.25'), cache_escritura_1h=precio_in*2)
        meta['tarifa_estimada'] = modelo not in PRECIOS_USD_POR_1M and modelo not in _precios_bd()
        meta['region_sin_tarifa'] = region != 'global'
    def cantidad(clave, tope):
        try:
            return min(max(0, int(metadatos.get(clave) or (metadatos.get('llamada') or {}).get(clave) or 0)), tope)
        except (TypeError, ValueError, OverflowError):
            return 0
    saldo = max(0, int(entrada or 0))
    lectura = cantidad('tokens_cacheados', saldo); saldo -= lectura
    corto = cantidad('tokens_cache_escritura_5m', saldo); saldo -= corto
    hora = cantidad('tokens_cache_escritura_1h', saldo); saldo -= hora
    costo = (saldo*precios['entrada'] + max(0,int(salida or 0))*precios['salida'] +
             lectura*precios['cache_lectura'] + corto*precios['cache_escritura_5m'] +
             hora*precios['cache_escritura_1h'])/Decimal(1000000)
    meta['tarifa_snapshot'] = {k: str(v) for k,v in precios.items()}
    meta.update(tokens_cacheados=lectura, tokens_cache_escritura_5m=corto, tokens_cache_escritura_1h=hora)
    return costo.quantize(Decimal('.000001')), meta
