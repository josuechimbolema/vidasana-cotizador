# -*- coding: utf-8 -*-
"""Lectura interpretada del consumo: los números que el reporte no muestra solos.

Un listado de llamadas con tokens y costo dice cuánto se gastó, pero no si eso está
bien. Estas funciones sacan del mismo queryset las señales que sí se pueden leer:

* Cuánto cuesta una respuesta y cuánto tarda (promedio y cola alta).
* Qué parte del gasto es la conversación con el cliente y qué parte es andamiaje
  (indexar la base, resumir el historial): el andamiaje no se ve en pantalla y es
  donde el gasto se escapa sin que nadie lo note.
* Cuánto ahorró el caché del proveedor — se mide en `metadatos.tokens_cacheados`
  y se tarifa al factor reducido, pero el ahorro nunca se mostraba.
* Cuántas respuestas salieron por el camino de respaldo (el motor falló y contestó
  igual): un pico ahí es una integración rota, no un cliente feliz.
* Hacia dónde va el mes si el ritmo del período se mantiene.

Todo sale del mismo `queryset` que ya filtró la pantalla, así que la lectura siempre
concuerda con la tabla que está viendo el administrador. Ninguna función lanza: un
reporte no puede tumbar la pantalla.
"""
from decimal import Decimal

from django.db.models import Avg, Count, F, FloatField, IntegerField, Sum
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast, Coalesce

# El chat es lo que el cliente ve; el resto es andamiaje que igual se paga.
ORIGENES_CONVERSACION = ('chat',)


def _float(valor):
    try:
        return float(valor or 0)
    except (TypeError, ValueError):
        return 0.0


def latencias(consumos):
    """(promedio_ms, p95_ms, medidas) de `metadatos.latencia_ms`.

    El p95 se saca ordenando y saltando: Django no trae `PERCENTILE_CONT` y traerse
    todas las latencias a memoria para un período largo no vale la pena.
    """
    try:
        medidas = consumos.filter(metadatos__latencia_ms__isnull=False).annotate(
            latencia=Cast(KeyTextTransform('latencia_ms', 'metadatos'), FloatField()))
        total = medidas.count()
        if not total:
            return 0, 0, 0
        promedio = medidas.aggregate(v=Avg('latencia'))['v'] or 0
        # Ordenadas de mayor a menor, el p95 es la que está en el 5% superior.
        p95 = medidas.order_by('-latencia').values_list('latencia', flat=True)[
            min(total - 1, int(total * 0.05))]
        return int(promedio), int(p95 or 0), total
    except Exception:
        return 0, 0, 0


def ahorro_por_cache(consumos):
    """(tokens_cacheados, usd_ahorrados) del caché del proveedor en el período.

    El descuento ya está aplicado en `costo_usd`; acá se reconstruye lo que se habría
    pagado sin caché para poder mostrar la diferencia.
    """
    try:
        from ia.consumo.precios import (PRECIOS_USD_POR_1M, PRECIOS_USD_POR_1M_DEFAULT)
        from ia.funciones.catalogo_llm import precios_bd
        tarifas = dict(PRECIOS_USD_POR_1M)
        tarifas.update(precios_bd())

        filas = (consumos
                 .annotate(facturables=Coalesce(
                     Cast(KeyTextTransform('tokens_entrada_facturables', 'metadatos'),
                          IntegerField()),
                     F('tokens_entrada')))
                 .values('modelo')
                 .annotate(entrada=Sum('tokens_entrada'), pagados=Sum('facturables')))

        cacheados = consumos.filter(metadatos__tokens_cacheados__isnull=False).annotate(
            cache=Cast(KeyTextTransform('tokens_cacheados', 'metadatos'), IntegerField())
        ).aggregate(v=Sum('cache'))['v'] or 0

        ahorro = Decimal('0')
        for fila in filas:
            regalados = (fila['entrada'] or 0) - (fila['pagados'] or 0)
            if regalados <= 0:
                continue
            precio_entrada = tarifas.get((fila['modelo'] or '').strip(),
                                         PRECIOS_USD_POR_1M_DEFAULT)[0]
            ahorro += (Decimal(regalados) / Decimal(1000000)) * precio_entrada
        return cacheados, ahorro.quantize(Decimal('0.000001'))
    except Exception:
        return 0, Decimal('0')


def lectura_del_periodo(consumos, dias_del_periodo):
    """Las señales del período, listas para pintar. `consumos` es el queryset ya filtrado."""
    lectura = {
        'llamadas': 0, 'costo': Decimal('0'), 'tokens': 0,
        'costo_por_llamada': Decimal('0'), 'tokens_por_llamada': 0,
        'latencia_promedio': 0, 'latencia_p95': 0, 'latencias_medidas': 0,
        'costo_conversacion': Decimal('0'), 'costo_andamiaje': Decimal('0'),
        'pct_andamiaje': 0,
        'tokens_cacheados': 0, 'ahorro_cache': Decimal('0'),
        'respuestas_respaldo': 0, 'servidas_de_cache': 0,
        'proyeccion_mensual': Decimal('0'),
        'dias_con_actividad': 0,
    }
    try:
        totales = consumos.aggregate(
            llamadas=Count('id'), costo=Sum('costo_usd'), tokens=Sum('tokens_total'))
        llamadas = totales['llamadas'] or 0
        costo = totales['costo'] or Decimal('0')
        lectura.update({'llamadas': llamadas, 'costo': costo,
                        'tokens': totales['tokens'] or 0})
        if not llamadas:
            return lectura

        lectura['costo_por_llamada'] = (costo / llamadas).quantize(Decimal('0.000001'))
        lectura['tokens_por_llamada'] = int((totales['tokens'] or 0) / llamadas)

        promedio, p95, medidas = latencias(consumos)
        lectura.update({'latencia_promedio': promedio, 'latencia_p95': p95,
                        'latencias_medidas': medidas})

        conversacion = consumos.filter(origen__in=ORIGENES_CONVERSACION).aggregate(
            v=Sum('costo_usd'))['v'] or Decimal('0')
        andamiaje = costo - conversacion
        lectura['costo_conversacion'] = conversacion
        lectura['costo_andamiaje'] = andamiaje
        if costo:
            lectura['pct_andamiaje'] = int(andamiaje * 100 / costo)

        lectura['tokens_cacheados'], lectura['ahorro_cache'] = ahorro_por_cache(consumos)
        lectura['respuestas_respaldo'] = consumos.filter(metadatos__era_respaldo=True).count()
        lectura['servidas_de_cache'] = consumos.filter(proveedor='cache').count()
        lectura['dias_con_actividad'] = consumos.values('fecha__date').distinct().count()

        dias = max(1, dias_del_periodo)
        lectura['proyeccion_mensual'] = ((costo / dias) * 30).quantize(Decimal('0.01'))
    except Exception:
        pass
    return lectura


def brokers_en_riesgo():
    """Brókers que ya pasaron su límite de gasto, o están a menos del 20% de pasarlo.

    El límite se configura por empresa en «Asistente por empresa»; sin esta lectura
    solo se descubre cuando el asistente se apaga solo.
    """
    en_riesgo = []
    try:
        from ia.models import ConfiguracionIAEmpresa
        for config in (ConfiguracionIAEmpresa.todos
                       .filter(status=True, activo=True).select_related('empresa')):
            tokens_hoy = config.tokens_consumidos_hoy()
            costo_mes = config.costo_consumido_mes()
            aviso = ''
            if config.limite_diario_tokens:
                usado = tokens_hoy * 100 / config.limite_diario_tokens
                if usado >= 100:
                    aviso = 'pasó su límite diario de tokens'
                elif usado >= 80:
                    aviso = 'va por el {}% de su límite diario'.format(int(usado))
            if not aviso and config.limite_mensual_usd:
                usado = _float(costo_mes) * 100 / _float(config.limite_mensual_usd)
                if usado >= 100:
                    aviso = 'pasó su tope mensual en USD'
                elif usado >= 80:
                    aviso = 'va por el {}% de su tope mensual'.format(int(usado))
            if aviso:
                en_riesgo.append({
                    'empresa': config.empresa.nombre if config.empresa else '(sin empresa)',
                    'empresa_id': config.empresa_id,
                    'aviso': aviso,
                    'tokens_hoy': tokens_hoy,
                    'costo_mes': costo_mes,
                })
    except Exception:
        pass
    return en_riesgo


def detalle_turno(consumo):
    """Un `ConsumoIA` de un turno, aplanado para mostrarlo como traza.

    Todo lo interesante de un turno (prompt de sistema con el que trabajó, RAGs
    consultados, latencia, tokens cacheados, si los tokens son medidos o
    estimados) vive dentro del JSON `metadatos`, así que leerlo desde la
    plantilla es imposible. Acá se aplana una sola vez y lo consumen tanto el
    hilo de Conversaciones como el detalle de Consumo.
    """
    meta = consumo.metadatos or {}
    contexto = meta.get('contexto') or {}
    return {
        'id': consumo.pk,
        'fecha': consumo.fecha.strftime('%d/%m/%Y %H:%M:%S') if consumo.fecha else '',
        'origen': consumo.get_origen_display(),
        'proveedor': consumo.proveedor or '',
        'modelo': consumo.modelo or '',
        'credencial': consumo.credencial.nombre if consumo.credencial_id else '',
        'tokens_entrada': consumo.tokens_entrada,
        'tokens_salida': consumo.tokens_salida,
        'tokens_total': consumo.tokens_total,
        'tokens_cacheados': meta.get('tokens_cacheados') or 0,
        'tokens_facturables': meta.get('tokens_entrada_facturables'),
        'tokens_estimados': bool(meta.get('tokens_estimados')),
        'costo': '{:.6f}'.format(consumo.costo_usd or 0),
        'latencia_ms': meta.get('latencia_ms') or 0,
        'modo': meta.get('modo') or '',
        'streaming': bool(meta.get('streaming')),
        'pregunta': meta.get('pregunta') or '',
        'prompt_sistema': meta.get('prompt_sistema') or '',
        'rags': contexto.get('rags_consultados') or [],
        'aseguradoras': contexto.get('aseguradoras') or [],
        'planes_enfocados': contexto.get('planes_enfocados'),
        'chars_cotizacion': contexto.get('chars_contexto_cotizacion') or 0,
        'chars_rag': contexto.get('chars_contexto_rag') or 0,
        'chars_prefijo_cacheable': contexto.get('chars_prefijo_cacheable') or 0,
        'pregunta_directa': bool(contexto.get('pregunta_directa')),
        'query_expandida': bool(contexto.get('query_rag_expandida')),
        'fragmentos': contexto.get('fragmentos'),
        'latencia_rag_ms': contexto.get('latencia_rag_ms'),
    }


def trazas_de_conversacion(conversacion, mensajes):
    """Reparte los consumos de una conversación entre sus mensajes del asistente.

    El enlace consumo→conversación es la clave `am_conversacion_id` del JSON. Cada
    respuesta del motor lleva su `mensaje_id` y todo consumo de la misma traza (un
    request = un turno: intentos descartados, herramientas, respaldo, embeddings de la
    consulta) se suma a esa respuesta (`ia.consumo.emparejar`). Los consumos viejos,
    sin `mensaje_id`, se emparejan como antes: por el texto de la respuesta y, si eso
    no alcanza, por orden cronológico.

    Devuelve `(por_mensaje, andamiaje)`: un dict {mensaje_id: detalle} y la lista
    de consumos que no son de ningún turno (resúmenes de historial, embeddings de
    construcción) — gasto de la conversación que igual se pagó.
    """
    from ia.consumo.emparejar import agrupar_por_mensaje, resumen_del_turno
    from ia.consumo.precios import ORIGEN_CHAT, ORIGEN_PRUEBA_RAG
    from ia.models import ConsumoIA

    consumos = list(ConsumoIA.todos.filter(
        metadatos__am_conversacion_id=conversacion.pk).select_related('credencial').order_by('fecha'))
    ids_ai = [m.pk for m in mensajes if m.role == 'ai']
    grupos, sueltos = agrupar_por_mensaje(consumos, ids_ai)

    por_mensaje = {}
    for mensaje_id, grupo in grupos.items():
        resumen = resumen_del_turno(grupo)
        detalle = detalle_turno(resumen['principal'])
        if resumen['llamadas'] > 1:
            detalle.update(costo='{:.6f}'.format(resumen['costo']), tokens_entrada=resumen['entrada'],
                           tokens_salida=resumen['salida'],
                           tokens_total=resumen['entrada'] + resumen['salida'], llamadas_turno=resumen['llamadas'])
        por_mensaje[mensaje_id] = detalle

    de_turno = [c for c in sueltos if c.origen in (ORIGEN_CHAT, ORIGEN_PRUEBA_RAG)]
    andamiaje = [detalle_turno(c) for c in sueltos if c.origen not in (ORIGEN_CHAT, ORIGEN_PRUEBA_RAG)]
    pendientes = list(de_turno)
    for mensaje in mensajes:
        if mensaje.role != 'ai' or mensaje.pk in por_mensaje:
            continue
        contenido = (mensaje.contenido or '').strip()
        elegido = None
        for indice, consumo in enumerate(pendientes):
            grabada = ((consumo.metadatos or {}).get('respuesta') or '').strip()
            if grabada and contenido.startswith(grabada[:120]):
                elegido = pendientes.pop(indice)
                break
        if elegido is None and pendientes:
            elegido = pendientes.pop(0)
        if elegido is not None:
            por_mensaje[mensaje.pk] = detalle_turno(elegido)

    # Lo que sobró no encontró mensaje (respuesta borrada, hilo truncado): se
    # muestra como andamiaje antes que desaparecer del total.
    andamiaje.extend(detalle_turno(c) for c in pendientes)
    return por_mensaje, andamiaje
