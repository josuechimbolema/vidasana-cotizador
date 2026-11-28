# -*- coding: utf-8 -*-
"""Reporte administrador de consumo IA — como el de cotizaciones.

Filtra por empresa y rango de fechas; muestra en (casi) tiempo real el consumo
de tokens y costo (auto-refresh), con "Ver detalle" que abre TODA la metadata
registrada de cada llamada (pregunta, respuesta, latencia, RAGs consultados, etc.).
"""
import json
from datetime import date, datetime, timedelta

from django.contrib.auth.decorators import login_required
from django.db.models import Q, Sum, Count
from django.http import JsonResponse
from django.shortcuts import render

from core.funciones import addData, paginador, secure_module, solo_administrador
from ia.models import ConsumoIA, CredencialIA, RagAseguradora
from seguridad.models import Empresa


def _rango_fechas(request):
    """(desde, hasta) desde GET; default: últimos 7 días."""
    hoy = date.today()
    desde_raw = request.GET.get('desde', '')
    hasta_raw = request.GET.get('hasta', '')
    try:
        desde = datetime.strptime(desde_raw, '%Y-%m-%d').date() if desde_raw else hoy - timedelta(days=7)
    except ValueError:
        desde = hoy - timedelta(days=7)
    try:
        hasta = datetime.strptime(hasta_raw, '%Y-%m-%d').date() if hasta_raw else hoy
    except ValueError:
        hasta = hoy
    return desde, hasta


@login_required
@secure_module
@solo_administrador
def consumoIAView(request):
    data = {
        'titulo': 'Consumo IA por Tenant',
        'modulo': 'IA Cotizaciones',
        'ruta': request.path,
        'fecha': str(date.today()),
    }
    addData(request, data)

    if 'action' in request.GET:
        action = request.GET['action']
        if action == 'detalle':
            try:
                consumo = ConsumoIA.objects.select_related('empresa').get(
                    pk=int(request.GET['id']))
                return JsonResponse({
                    'result': True,
                    'detalle': {
                        'id': consumo.pk,
                        'empresa': consumo.empresa.nombre if consumo.empresa else '(global)',
                        'fecha': consumo.fecha.strftime('%Y-%m-%d %H:%M:%S'),
                        'origen': consumo.get_origen_display(),
                        'modelo': consumo.modelo,
                        'proveedor': consumo.proveedor,
                        'tokens_entrada': consumo.tokens_entrada,
                        'tokens_salida': consumo.tokens_salida,
                        'tokens_total': consumo.tokens_total,
                        'costo_usd': str(consumo.costo_usd),
                        'metadatos': json.dumps(consumo.metadatos or {}, indent=2, ensure_ascii=False),
                    },
                })
            except Exception as ex:
                return JsonResponse({'result': False, 'message': str(ex)})

    desde, hasta = _rango_fechas(request)
    filtros = Q(fecha__date__gte=desde, fecha__date__lte=hasta)
    url_vars = '&desde=%s&hasta=%s' % (desde, hasta)

    empresa_id = request.GET.get('empresa_id', '')
    if empresa_id.isdigit():
        filtros = filtros & Q(empresa_id=int(empresa_id))
        data['empresa_id'] = int(empresa_id)
        url_vars += '&empresa_id=' + empresa_id

    origen = request.GET.get('origen', '')
    if origen:
        filtros = filtros & Q(origen=origen)
        data['origen'] = origen
        url_vars += '&origen=' + origen

    # Trazabilidad de UNA ApiKey: acá aterriza el botón "Ver trazabilidad" del listado
    # de ApiKeys IA, para no duplicar el detalle llamada por llamada en otra pantalla.
    credencial_id = request.GET.get('credencial_id', '')
    if credencial_id.isdigit():
        filtros = filtros & Q(credencial_id=int(credencial_id))
        data['credencial_id'] = int(credencial_id)
        data['credencial_filtrada'] = CredencialIA.objects.filter(
            pk=int(credencial_id)).first()
        url_vars += '&credencial_id=' + credencial_id

    listado = ConsumoIA.objects.filter(filtros).select_related('empresa')

    # Totales del filtro actual
    data['totales'] = listado.aggregate(
        tokens=Sum('tokens_total'), entrada=Sum('tokens_entrada'), salida=Sum('tokens_salida'),
        costo=Sum('costo_usd'), llamadas=Count('id'),
    )
    # Resumen por empresa (para la tabla superior)
    data['resumen_por_tenant'] = (
        listado.values('empresa__nombre').annotate(
            tokens=Sum('tokens_total'), costo=Sum('costo_usd'), llamadas=Count('id'),
        ).order_by('-tokens')[:20]
    )
    # Resumen por proveedor·modelo — gasto real desglosado por cada modelo usado.
    # Cada fila dice además si su tarifa salió del Catálogo LLM o de la semilla del
    # código: un modelo que se está usando y no está tarifado en el catálogo cotiza
    # con el precio genérico, y ese gasto no es el real.
    from ia.funciones.catalogo_llm import precios_bd
    tarifados = precios_bd()
    resumen_por_modelo = list(
        listado.values('proveedor', 'modelo').annotate(
            tokens=Sum('tokens_total'), costo=Sum('costo_usd'), llamadas=Count('id'),
        ).order_by('-costo', '-tokens')[:30]
    )
    for fila in resumen_por_modelo:
        fila['en_catalogo'] = (fila.get('modelo') or '').strip() in tarifados
    data['resumen_por_modelo'] = resumen_por_modelo
    data['modelos_sin_tarifa'] = sum(1 for f in resumen_por_modelo if not f['en_catalogo'])
    # Resumen por credencial (API Key) — cuánto le pagamos a cada llave del pool
    data['resumen_por_credencial'] = (
        listado.values('credencial__nombre', 'credencial__proveedor').annotate(
            tokens=Sum('tokens_total'), costo=Sum('costo_usd'), llamadas=Count('id'),
        ).order_by('-costo', '-tokens')[:30]
    )
    # Lectura interpretada del período: qué cuesta una respuesta, cuánto tarda, qué parte
    # del gasto es andamiaje (indexar, resumir) y no conversación, cuánto ahorró el caché
    # y hacia dónde va el mes. Los totales de arriba dicen cuánto; esto dice si está bien.
    from ia.funciones.reportes_consumo import brokers_en_riesgo, lectura_del_periodo
    data['lectura'] = lectura_del_periodo(listado, (hasta - desde).days + 1)
    data['brokers_en_riesgo'] = brokers_en_riesgo()

    # Estado de RAGs — para saber de un vistazo si hay RAGs sí o no
    data['rags'] = RagAseguradora.objects.filter(status=True).select_related('aseguradora').order_by(
        'es_general', 'aseguradora__nombre')

    data['desde'], data['hasta'] = desde, hasta
    data['url_vars'] = url_vars
    data['empresas'] = Empresa.objects.filter(status=True).order_by('nombre')
    # El gasto no es solo «de quien»: tambien importa «con que llave». El filtro por
    # credencial ya existia, pero solo llegaba por el boton «Ver trazabilidad» de
    # ApiKeys IA; desde la pantalla no habia forma de elegirla.
    data['credenciales'] = CredencialIA.objects.filter(status=True).order_by('nombre')
    data['list_count'] = listado.count()
    paginador(request, listado.order_by('-fecha'), 30, data)
    return render(request, 'ia/consumo/listado.html', data)
