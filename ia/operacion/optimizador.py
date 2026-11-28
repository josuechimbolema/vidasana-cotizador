# -*- coding: utf-8 -*-
"""Optimizador de consumo IA — auditoría ARITMÉTICA (sin LLM) del gasto.

Cruza el consumo medido (``ConsumoIA``) con la configuración que
genera el prompt y devuelve hallazgos accionables: dónde se gasta de más y qué
cambiar. Es diagnóstico de SOLO LECTURA — no modifica nada.

Por qué sin LLM: un modelo inventaría cifras y nombres de campo. Esto es
aritmética sobre datos reales, reproducible y auditable. Mismo criterio que el
resto de los cortocircuitos del motor.

Devuelve estructuras JSON-serializables (strings/números/listas) para poder
mandarlas directo por ``JsonResponse`` al panel del Centro de IA.
"""
from decimal import Decimal

from django.db.models import Count, Max, Sum

from ia.consumo.precios import (
    ORIGEN_CHAT, ORIGEN_EMBEDDING, ORIGEN_EXTRACCION, costo_usd,
)
from ia.models import ConfiguracionIAEmpresa, ConsumoIA

SEV_ALTA = 'alta'
SEV_MEDIA = 'media'
SEV_INFO = 'info'
_ORDEN_SEV = {SEV_ALTA: 0, SEV_MEDIA: 1, SEV_INFO: 2}

# Proveedores "virtuales": respuestas servidas SIN llamar al LLM (gratis).
_PROVEEDORES_SIN_LLM = {'cache', 'datos', 'rag-general'}

# Salida esperada de una extracción JSON. Por encima de esto, hay tokens de
# razonamiento facturándose como salida (lo que apaga razonamiento=False).
_EXTRACCION_SALIDA_ESPERADA = 1500

# Cuántas filas de chat como mucho se leen a memoria para inspeccionar metadatos
# (caché, estimados). Acota el costo del análisis en empresas con mucho volumen.
_TOPE_FILAS_META = 800


def _usd(valor):
    """Decimal/valor → string con 4 decimales para el JSON (evita el error de
    serialización de Decimal en JsonResponse)."""
    return str((Decimal(valor or 0)).quantize(Decimal('0.0001')))


def _modelo_dominante(qs):
    """Modelo con más tokens dentro del queryset (para tarifar ahorros)."""
    row = (qs.exclude(modelo='').order_by().values('modelo')
           .annotate(t=Sum('tokens_total')).order_by('-t').first())
    return (row or {}).get('modelo') or ''


def _hallazgo(clave, severidad, titulo, detalle, dato='', recomendacion='',
              ahorro_usd=None):
    return {
        'clave': clave,
        'severidad': severidad,
        'titulo': titulo,
        'detalle': detalle,
        'dato': dato,
        'recomendacion': recomendacion,
        'ahorro_usd': _usd(ahorro_usd) if ahorro_usd is not None else None,
    }


def auditar_consumo(desde, hasta):
    """Audita el consumo del rango [desde, hasta] (fechas ``date``).

    Devuelve dict ``{'hallazgos': [...], 'resumen': {...}}`` ordenado por
    severidad (alta → info) y, dentro de cada nivel, por ahorro estimado.
    """
    qs = ConsumoIA.objects.filter(
        fecha__date__gte=desde, fecha__date__lte=hasta)

    hallazgos = []
    total_ahorro = Decimal('0')

    # ── R1: razonamiento/salida inflada en la extracción de PDFs ─────────────
    ext = qs.filter(origen=ORIGEN_EXTRACCION)
    ext_stats = ext.aggregate(n=Count('id'), out=Sum('tokens_salida'))
    n_ext = ext_stats['n'] or 0
    if n_ext:
        out_prom = (ext_stats['out'] or 0) / float(n_ext)
        if out_prom > _EXTRACCION_SALIDA_ESPERADA:
            modelo = _modelo_dominante(ext)
            exceso_tokens = int((out_prom - _EXTRACCION_SALIDA_ESPERADA) * n_ext)
            ahorro = costo_usd(modelo, 0, exceso_tokens)
            total_ahorro += ahorro
            hallazgos.append(_hallazgo(
                'extraccion_razonamiento', SEV_ALTA,
                'La extracción de PDFs genera demasiada salida',
                'La lectura de PDFs es una tarea de JSON: no necesita razonamiento. '
                'El promedio de salida (%d tokens/lectura) está muy por encima de lo '
                'que pesa un JSON de datos, señal de tokens de razonamiento que se '
                'facturan como salida. Ya se apagó el razonamiento en la extracción, '
                'así que este número debería bajar en las próximas lecturas.' % out_prom,
                dato='%d lecturas · %d tokens de salida promedio (esperado ≤ %d)' % (
                    n_ext, out_prom, _EXTRACCION_SALIDA_ESPERADA),
                recomendacion='Verificar en las próximas importaciones que la salida '
                              'baje. Si no baja, el endpoint rechazó apagar el '
                              'razonamiento (buscar en Logs "reintento con razonamiento '
                              'normal") — considerar un modelo sin razonamiento para '
                              'la extracción.',
                ahorro_usd=ahorro))

    # ── R4: max tokens de respuesta holgado por empresa (guardrail) ───────────
    configs = list(ConfiguracionIAEmpresa.objects.filter(status=True, activo=True)
                   .select_related('empresa'))
    for cfg in configs:
        chat_real = (qs.filter(empresa=cfg.empresa, origen=ORIGEN_CHAT)
                     .exclude(proveedor__in=_PROVEEDORES_SIN_LLM)
                     .filter(tokens_salida__gt=0))
        agg = chat_real.aggregate(n=Count('id'), mx=Max('tokens_salida'))
        n_chat, mx = agg['n'] or 0, agg['mx'] or 0
        if n_chat >= 10 and cfg.max_output_tokens and mx < cfg.max_output_tokens * 0.5:
            sugerido = max(400, int(mx * 1.3))
            hallazgos.append(_hallazgo(
                'max_output_holgado_%s' % cfg.empresa_id, SEV_INFO,
                'Tope de respuesta holgado en «%s»' % cfg.empresa.nombre,
                'La respuesta más larga de este entorno usó %d tokens, muy por debajo '
                'del tope configurado (%d). Bajar el tope no reduce el costo por sí '
                'solo (solo se paga lo generado) pero es un buen freno contra '
                'respuestas desbocadas.' % (mx, cfg.max_output_tokens),
                dato='%d turnos · máx %d tokens · tope %d' % (n_chat, mx, cfg.max_output_tokens),
                recomendacion='Considerar bajar «Máx tokens de respuesta» a ~%d en la '
                              'configuración IA de este entorno.' % sugerido))

    # ── R2/R3/R6: inspección de metadatos de chat + extracción ───────────────
    chat_meta = list(
        qs.filter(origen=ORIGEN_CHAT).exclude(proveedor__in=_PROVEEDORES_SIN_LLM)
        .filter(tokens_entrada__gt=0).order_by('-fecha')
        .values('metadatos', 'tokens_entrada')[:_TOPE_FILAS_META])

    n_chat_meta = len(chat_meta)
    entrada_total = 0
    cacheados_total = 0
    prefijo_chars_total = 0
    estimados = 0
    turnos_cache = 0  # turnos que SÍ deberían usar prefix-cache (single-shot)
    for fila in chat_meta:
        meta = fila.get('metadatos') or {}
        if not isinstance(meta, dict):
            meta = {}
        if meta.get('tokens_estimados'):
            estimados += 1
        # El modo tool-calling hace varias vueltas y NO usa prefix-cache: no
        # cuenta para el chequeo de caché (marcaría un falso positivo).
        if meta.get('modo') == 'tool_calling':
            continue
        turnos_cache += 1
        entrada_total += fila.get('tokens_entrada') or 0
        cacheados_total += int(meta.get('tokens_cacheados') or 0)
        prefijo_chars_total += int(meta.get('chars_prefijo_cacheable') or 0)

    # R2: el prefijo estable existe pero el caché del proveedor no lo reutiliza.
    if turnos_cache >= 10 and entrada_total > 0:
        ratio_cache = cacheados_total / float(entrada_total)
        prefijo_prom = prefijo_chars_total / float(turnos_cache)
        # ~4 chars/token: un prefijo > 4000 chars (~1000 tokens) ya supera el
        # mínimo para cachear en OpenAI; si aun así el caché no pega, el
        # descuento se está perdiendo.
        if prefijo_prom > 4000 and ratio_cache < 0.05:
            hallazgos.append(_hallazgo(
                'cache_no_pega', SEV_MEDIA,
                'El prefijo estable no se está sirviendo desde caché',
                'El prompt se arma para que las reglas + la cotización formen un '
                'prefijo idéntico turno a turno (cacheable). En este período casi no '
                'hubo tokens servidos desde caché (%.1f%% de la entrada), pese a que el '
                'prefijo promedio pesa ~%d caracteres. Se está pagando la entrada '
                'completa cada turno.' % (ratio_cache * 100, prefijo_prom),
                dato='%d turnos · %d tokens cacheados de %d de entrada' % (
                    turnos_cache, cacheados_total, entrada_total),
                recomendacion='Verificar que el proveedor del entorno soporte prompt '
                              'caching (OpenAI / Claude lo hacen; Ollama y varios '
                              'compatibles no) y que el prefijo no cambie entre turnos. '
                              'En proveedores sin caché, este ahorro no existe.'))

    # R3: el proveedor no reporta uso real → costos y límites aproximados.
    if n_chat_meta >= 10 and estimados > 0:
        frac = estimados / float(n_chat_meta)
        if frac >= 0.2:
            hallazgos.append(_hallazgo(
                'tokens_estimados', SEV_MEDIA,
                'El consumo del chat se está estimando, no midiendo',
                'En %.0f%% de los turnos el proveedor no devolvió el uso de tokens '
                '(típico en streaming), así que el consumo se estima a ~4 caracteres '
                'por token. Los costos y los límites diario/mensual quedan aproximados.'
                % (frac * 100),
                dato='%d de %d turnos estimados' % (estimados, n_chat_meta),
                recomendacion='Revisar que el proveedor reporte uso en streaming; si no '
                              'lo hace, evaluar respuesta no-streaming para ese entorno '
                              'o un proveedor que sí lo reporte.'))

    # R6: extracciones que truncaron el PDF (calidad + llamada desperdiciada).
    ext_meta = list(ext.order_by('-fecha').values('metadatos')[:_TOPE_FILAS_META])
    truncados = sum(
        1 for f in ext_meta
        if isinstance(f.get('metadatos'), dict) and f['metadatos'].get('texto_truncado'))
    if truncados:
        hallazgos.append(_hallazgo(
            'pdf_truncado', SEV_MEDIA,
            'Lecturas de PDF que se truncaron',
            '%d lectura(s) llegaron al tope de caracteres y la IA no vio el final del '
            'documento (cuotas/coberturas). La llamada se pagó igual, con datos '
            'incompletos.' % truncados,
            dato='%d de %d lecturas truncadas' % (truncados, len(ext_meta)),
            recomendacion='Subir el tope de caracteres del texto del PDF, o partir el '
                          'documento, para no pagar lecturas con datos incompletos.'))

    # ── R5: embeddings sin instrumentar (costo invisible) ────────────────────
    emb = qs.filter(origen=ORIGEN_EMBEDDING)
    n_emb = emb.count()
    if n_emb:
        emb_tokens = emb.aggregate(t=Sum('tokens_total')).get('t') or 0
        if emb_tokens == 0:
            hallazgos.append(_hallazgo(
                'embeddings_sin_costo', SEV_INFO,
                'Construcción de RAG en modo texto (sin costo de embeddings)',
                'Las %d construcciones de RAG del período se registraron con 0 tokens. '
                'Es lo esperado cuando el RAG corre en modo TEXTO (BM25), que no usa '
                'embeddings y por lo tanto no cuesta. Si tienes una key de embeddings '
                'configurada, en cambio, deberían aparecer tokens: revisa que la '
                'vectorización esté funcionando (no cayendo a modo texto por un error '
                'de key/endpoint).' % n_emb,
                dato='%d construcciones · 0 tokens (modo texto / sin embeddings)' % n_emb,
                recomendacion='Si esperas búsqueda semántica, verifica la key de '
                              'embeddings en Configuración IA y el estado de los RAGs.'))

    hallazgos.sort(key=lambda h: (_ORDEN_SEV.get(h['severidad'], 9),
                                  -float(h['ahorro_usd'] or 0)))

    resumen = {
        'total_hallazgos': len(hallazgos),
        'altas': sum(1 for h in hallazgos if h['severidad'] == SEV_ALTA),
        'medias': sum(1 for h in hallazgos if h['severidad'] == SEV_MEDIA),
        'infos': sum(1 for h in hallazgos if h['severidad'] == SEV_INFO),
        'ahorro_estimado_usd': _usd(total_ahorro),
        'gasto_periodo_usd': _usd(qs.aggregate(c=Sum('costo_usd')).get('c') or 0),
    }
    return {'hallazgos': hallazgos, 'resumen': resumen}
