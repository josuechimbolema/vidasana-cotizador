# -*- coding: utf-8 -*-
"""Centro de IA — hub del asistente de asistencia médica en una sola pantalla:

- Resumen del período: tokens, USD, conversaciones y errores.
- Por ASEGURADORA: estado del RAG (construido sí/no, fragmentos, documentos).
- Por ENTORNO/empresa: IA activa, consumo (USD y tokens), límites,
  conversaciones y último error del proveedor.
"""
from datetime import date, datetime

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Sum
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone

from core.funciones import addData, secure_module, solo_administrador
from ia.models import (
    ConfiguracionIAEmpresa, ConsumoIA, ConversacionIA,
    CredencialIA, LogIA, RagAseguradora,
)


def _inicio_mes():
    ahora = timezone.now()
    return ahora.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _mask_key(clave):
    """API key enmascarada para mostrarla sin exponerla: primeros y últimos 4."""
    clave = (clave or '').strip()
    if not clave:
        return ''
    if len(clave) <= 8:
        return '••••'
    return '%s…%s' % (clave[:4], clave[-4:])


def _detalle_keys():
    """Qué API Key usa cada caso, qué entornos están activos y con qué credencial.

    Responde la duda del cuadro «Consumo por servicio»: la fila «sin credencial
    del pool asignada» NO es consumo perdido — son los servicios del SISTEMA
    (construcción de RAG, aprendizaje por feedback) que toman la key de
    Configuración IA, no del pool. El chat sí sale del pool, una credencial
    por entorno. Devuelve dict listo para el modal.
    """
    from ia.red.urls import get_config_extraccion
    from ia.constantes.proveedores import PROVEEDOR_IA_CHOICES
    prov_choices = dict(PROVEEDOR_IA_CHOICES)

    # A) Key del SISTEMA (Configuración IA) = la fila «sin credencial del pool».
    prov_ext, modelo_ext, apikey_ext, _base_ext = get_config_extraccion()
    sistema = {
        'proveedor': prov_choices.get(prov_ext, str(prov_ext)),
        'modelo': modelo_ext or '(default del proveedor)',
        'api_key': _mask_key(apikey_ext),
        'tiene_key': bool(apikey_ext),
        'servicios': ['Construcción de conocimiento (RAG)',
                      'Aprendizaje por feedback'],
    }

    # B) Entornos y la credencial del pool que usa cada uno (la de sus chats).
    configs = list(ConfiguracionIAEmpresa.objects.filter(status=True)
                   .select_related('empresa', 'credencial'))
    usada_por = {}   # cred_id -> [nombres de entorno]
    entornos = []
    for cfg in configs:
        cred = cfg._cred()
        entornos.append({
            'nombre': cfg.empresa.nombre,
            'activo': bool(cfg.activo and cfg.credenciales_completas()),
            'credencial': cfg.credencial_nombre(),
            'del_pool': cred is not None,
            'proveedor': prov_choices.get(cfg.proveedor_efectivo(), str(cfg.proveedor_efectivo())),
            'modelo': cfg.modelo_efectivo(),
            'api_key': _mask_key(cfg.api_key_efectiva()),
        })
        if cred is not None:
            usada_por.setdefault(cred.pk, []).append(cfg.empresa.nombre)
    entornos.sort(key=lambda e: (not e['activo'], e['nombre'].lower()))

    # C) Pool de credenciales y qué entornos las usan.
    pool = []
    for cred in CredencialIA.objects.filter(status=True).order_by('nombre'):
        pool.append({
            'nombre': cred.nombre,
            'proveedor': cred.get_proveedor_display(),
            'modelo': cred.modelo or '(default)',
            'activa': bool(cred.activo),
            'api_key': _mask_key(cred.api_key),
            'usada_por': usada_por.get(cred.pk, []),
        })

    return {'sistema': sistema, 'entornos': entornos, 'pool': pool}


# Servicios que NO salen del pool: usan la key de Configuración IA (del sistema).
_SERVICIO_POR_ORIGEN = {'embedding': 'rag', 'feedback_rag': 'feedback',
                        'resumen': 'resumen'}
_SERVICIOS_DEL_SISTEMA = ('rag', 'feedback')
_NOMBRE_SERVICIO = {
    'am': 'Cotizador de asistencia médica',
    'rag': 'Construcción de conocimiento (RAG)',
    'feedback': 'Aprendizaje por feedback',
    'resumen': 'Resumen de historial del chat',
}


def _fmt_fecha(valor):
    """dd/mm/aaaa hh:mm. El proyecto maneja fechas naive en varias rutas, así
    que se convierte a hora local solo cuando la fecha trae zona."""
    if not valor:
        return ''
    if timezone.is_aware(valor):
        valor = timezone.localtime(valor)
    return valor.strftime('%d/%m/%Y %H:%M')


def _clave_servicio(origen, metadatos):
    """Servicio al que pertenece una llamada, o None si no se puede clasificar."""
    if origen == 'chat':
        return 'am'
    return _SERVICIO_POR_ORIGEN.get(origen)


def _consumo_por_servicio(qs, qs_hoy=None):
    """Reparte el consumo entre los servicios que de verdad usan IA.

    La tabla por API Key sola confunde: la construcción del RAG aparece como
    "sin credencial" porque no sale del pool sino de Configuración IA.
    Agrupar por servicio explica el gasto en los términos del negocio.
    """
    servicios = [
        {'clave': 'am', 'nombre': 'Cotizador de asistencia médica',
         'detalle': 'Chat del cliente sobre los planes de salud',
         'icono': 'fa-notes-medical', 'origen': 'pool',
         'llamadas': 0, 'tokens': 0, 'usd': 0},
        {'clave': 'rag', 'nombre': 'Construcción de conocimiento (RAG)',
         'detalle': 'Vectoriza los documentos de las aseguradoras',
         'icono': 'fa-database', 'origen': 'config',
         'llamadas': 0, 'tokens': 0, 'usd': 0},
        {'clave': 'feedback', 'nombre': 'Aprendizaje por feedback',
         'detalle': 'Aprende de las respuestas marcadas como útiles',
         'icono': 'fa-thumbs-up', 'origen': 'config',
         'llamadas': 0, 'tokens': 0, 'usd': 0},
        # origen='resumen': el resumen rolling del historial del chat. Sin esta
        # fila, ese gasto desaparecía del cuadro y la suma por servicio dejaba
        # de cuadrar con el total del día.
        {'clave': 'resumen', 'nombre': 'Resumen de historial del chat',
         'detalle': 'Comprime la conversación vieja para no reenviarla entera',
         'icono': 'fa-compress-alt', 'origen': 'pool',
         'llamadas': 0, 'tokens': 0, 'usd': 0},
    ]
    por_clave = {s['clave']: s for s in servicios}

    for s in servicios:
        s.update({'hoy_llamadas': 0, 'hoy_tokens': 0, 'hoy_usd': 0, 'ultimo_uso': None})

    for fila in qs.order_by().values('origen', 'metadatos',
                                     'tokens_total', 'costo_usd', 'fecha'):
        destino = por_clave.get(_clave_servicio(fila['origen'], fila['metadatos']))
        if destino is None:
            continue
        destino['llamadas'] += 1
        destino['tokens'] += fila['tokens_total'] or 0
        destino['usd'] += fila['costo_usd'] or 0
        if destino['ultimo_uso'] is None or fila['fecha'] > destino['ultimo_uso']:
            destino['ultimo_uso'] = fila['fecha']

    # Columna de HOY: se calcula aparte del rango para responder "¿cuánto va hoy
    # en cada servicio?" sin tener que mover el filtro de fechas.
    for fila in (qs_hoy or qs.none()).order_by().values(
            'origen', 'metadatos', 'tokens_total', 'costo_usd'):
        destino = por_clave.get(_clave_servicio(fila['origen'], fila['metadatos']))
        if destino is None:
            continue
        destino['hoy_llamadas'] += 1
        destino['hoy_tokens'] += fila['tokens_total'] or 0
        destino['hoy_usd'] += fila['costo_usd'] or 0

    for s in servicios:
        s['tokens_por_llamada'] = int(s['tokens'] / s['llamadas']) if s['llamadas'] else 0
        # Tasa real USD por 1M tokens: hace evidente por qué un servicio con
        # muchos tokens puede costar poco (modelo barato, ej. gemini-flash a
        # $0.30/M) y otro con pocos tokens costar más (modelo/imputado caro).
        s['usd_por_1m'] = (float(s['usd']) / s['tokens'] * 1000000) if s['tokens'] else 0
    servicios.sort(key=lambda s: -s['tokens'])
    return servicios


def _rango_desde_request(request):
    """(desde, hasta) a partir de ``?desde=&hasta=`` en formato YYYY-MM-DD.

    Sin parámetros devuelve el mes en curso, que era el comportamiento fijo de
    antes. Si vienen invertidas se corrigen en vez de devolver un rango vacío.
    """
    hoy = timezone.now().date()
    try:
        desde = datetime.strptime(request.GET.get('desde', ''), '%Y-%m-%d').date()
    except (ValueError, TypeError):
        desde = _inicio_mes().date()
    try:
        hasta = datetime.strptime(request.GET.get('hasta', ''), '%Y-%m-%d').date()
    except (ValueError, TypeError):
        hasta = hoy
    if desde > hasta:
        desde, hasta = hasta, desde
    return desde, hasta


def _filtrar_rango(qs, desde, hasta):
    return qs.filter(fecha__date__gte=desde, fecha__date__lte=hasta)


def _detalle_sin_credencial(desde, hasta):
    """Quién está gastando en la fila «Sin credencial del pool asignada».

    Esa fila mezcla dos cosas muy distintas y por eso confunde:
    - servicios del SISTEMA (RAG, feedback), que por diseño
      usan la key de Configuración IA y no la del pool: es lo esperado;
    - chats de un entorno cuya key está puesta a mano en la empresa en vez de
      tomarla del pool: eso sí hay que corregirlo.

    Devuelve el desglose por entorno y por servicio, con el enlace directo a
    las conversaciones de cada entorno dentro del mismo rango de fechas.
    """
    qs = _filtrar_rango(
        ConsumoIA.objects.filter(credencial__isnull=True), desde, hasta)

    entornos, servicios = {}, {}
    totales = {'llamadas': 0, 'tokens': 0, 'usd': 0.0}
    for fila in qs.order_by().values('empresa_id', 'empresa__nombre', 'origen',
                                     'metadatos', 'tokens_total', 'costo_usd', 'fecha'):
        clave = _clave_servicio(fila['origen'], fila['metadatos'])
        tokens = fila['tokens_total'] or 0
        usd = float(fila['costo_usd'] or 0)

        ent = entornos.setdefault(fila['empresa_id'], {
            'empresa_id': fila['empresa_id'],
            'nombre': fila['empresa__nombre'] or '(sin entorno — proceso del sistema)',
            'llamadas': 0, 'tokens': 0, 'usd': 0.0,
            'servicios': [], 'conversaciones': set(), 'chats': 0,
            'ultimo_uso': None,
        })
        if ent['ultimo_uso'] is None or fila['fecha'] > ent['ultimo_uso']:
            ent['ultimo_uso'] = fila['fecha']
        ent['llamadas'] += 1
        ent['tokens'] += tokens
        ent['usd'] += usd
        nombre_serv = _NOMBRE_SERVICIO.get(clave, 'Otro / sin clasificar')
        if nombre_serv not in ent['servicios']:
            ent['servicios'].append(nombre_serv)
        if clave == 'am':
            ent['chats'] += 1
            conv_am = (fila['metadatos'] or {}).get('am_conversacion_id')
            if conv_am:
                ent['conversaciones'].add(conv_am)

        serv = servicios.setdefault(clave, {
            'clave': clave, 'nombre': nombre_serv,
            'del_sistema': clave in _SERVICIOS_DEL_SISTEMA,
            'llamadas': 0, 'tokens': 0, 'usd': 0.0, 'ultimo_uso': None,
        })
        if serv['ultimo_uso'] is None or fila['fecha'] > serv['ultimo_uso']:
            serv['ultimo_uso'] = fila['fecha']
        serv['llamadas'] += 1
        serv['tokens'] += tokens
        serv['usd'] += usd

        totales['llamadas'] += 1
        totales['tokens'] += tokens
        totales['usd'] += usd

    rango = '&desde=%s&hasta=%s' % (desde, hasta)
    filas_entorno = []
    for ent in entornos.values():
        # El consumo del RAG no genera conversaciones, pero igual se enlaza el
        # entorno: es el salto que se pide para ir a mirarlo. Solo queda sin
        # enlace la fila de procesos globales, que no tiene entorno al que ir.
        if ent['empresa_id']:
            ent['url_conversaciones'] = '/cotizacion-ia-admin/conversaciones/?empresa_id=%s%s' % (
                ent['empresa_id'], rango)
        ent['conversaciones'] = len(ent['conversaciones'])
        ent['ultimo_uso'] = _fmt_fecha(ent['ultimo_uso'])
        # Chat sin credencial del pool = la key está puesta a mano en la empresa.
        ent['revisar'] = bool(ent['chats'])
        filas_entorno.append(ent)
    filas_entorno.sort(key=lambda e: -e['tokens'])

    filas_servicio = sorted(servicios.values(), key=lambda s: -s['tokens'])
    for serv in filas_servicio:
        serv['ultimo_uso'] = _fmt_fecha(serv['ultimo_uso'])
    return {
        'entornos': filas_entorno,
        'servicios': filas_servicio,
        'totales': totales,
        'chats_sin_pool': sum(1 for e in filas_entorno if e['revisar']),
        'desde': str(desde), 'hasta': str(hasta),
    }


def _detalle_servicio(clave, desde, hasta):
    """Quién usó un servicio (chat, RAG, feedback).

    El cuadro "Consumo por servicio" dice cuánto gastó cada parte del sistema,
    pero no quién: esto lo abre por entorno, con el último uso y el enlace
    directo a las conversaciones de ese entorno en el mismo rango.
    """
    qs = _filtrar_rango(ConsumoIA.objects.all(), desde, hasta)
    hoy_fecha = timezone.now().date()
    entornos = {}
    totales = {'llamadas': 0, 'tokens': 0, 'usd': 0.0,
               'hoy_llamadas': 0, 'hoy_tokens': 0, 'hoy_usd': 0.0}
    for fila in qs.order_by().values('empresa_id', 'empresa__nombre', 'origen', 'conversacion_id',
                                     'metadatos', 'tokens_total', 'costo_usd', 'fecha'):
        if _clave_servicio(fila['origen'], fila['conversacion_id'], fila['metadatos']) != clave:
            continue
        tokens = fila['tokens_total'] or 0
        usd = float(fila['costo_usd'] or 0)
        ent = entornos.setdefault(fila['empresa_id'], {
            'empresa_id': fila['empresa_id'],
            'nombre': fila['empresa__nombre'] or '(sin entorno — proceso del sistema)',
            'llamadas': 0, 'tokens': 0, 'usd': 0.0,
            'hoy_llamadas': 0, 'hoy_tokens': 0, 'hoy_usd': 0.0,
            'conversaciones': set(), 'ultimo_uso': None, 'url_conversaciones': '',
        })
        ent['llamadas'] += 1
        ent['tokens'] += tokens
        ent['usd'] += usd
        # Lo de HOY va aparte y no reemplaza al rango: el detalle tiene que
        # cuadrar con la fila de la tabla (rango) y con su columna "Hoy".
        if fila['fecha'].date() == hoy_fecha:
            ent['hoy_llamadas'] += 1
            ent['hoy_tokens'] += tokens
            ent['hoy_usd'] += usd
            totales['hoy_llamadas'] += 1
            totales['hoy_tokens'] += tokens
            totales['hoy_usd'] += usd
        if fila['conversacion_id']:
            ent['conversaciones'].add(fila['conversacion_id'])
        if ent['ultimo_uso'] is None or fila['fecha'] > ent['ultimo_uso']:
            ent['ultimo_uso'] = fila['fecha']
        totales['llamadas'] += 1
        totales['tokens'] += tokens
        totales['usd'] += usd

    filas = []
    for ent in entornos.values():
        ent['conversaciones'] = len(ent['conversaciones'])
        ent['ultimo_uso'] = _fmt_fecha(ent['ultimo_uso'])
        filas.append(ent)
    filas.sort(key=lambda e: -e['tokens'])
    return {
        'clave': clave,
        'nombre': _NOMBRE_SERVICIO.get(clave, clave),
        'entornos': filas,
        'totales': totales,
        'desde': str(desde), 'hasta': str(hasta), 'hoy': str(hoy_fecha),
    }


@login_required
@secure_module
@solo_administrador
def centroIAView(request):
    if request.GET.get('action') == 'detalle_keys':
        return JsonResponse(_detalle_keys())
    if request.GET.get('action') == 'detalle_servicio':
        d_sv, h_sv = _rango_desde_request(request)
        return JsonResponse(_detalle_servicio(request.GET.get('clave', ''), d_sv, h_sv))
    if request.GET.get('action') == 'sin_credencial':
        d_sc, h_sc = _rango_desde_request(request)
        return JsonResponse(_detalle_sin_credencial(d_sc, h_sc))
    if request.GET.get('action') == 'optimizar':
        from ia.operacion.optimizador import auditar_consumo
        d_opt, h_opt = _rango_desde_request(request)
        return JsonResponse(auditar_consumo(d_opt, h_opt))
    if request.method == 'POST' and request.POST.get('action') == 'banco_pruebas':
        from ia.funciones.banco_pruebas import ejecutar_banco
        preguntas = (request.POST.get('preguntas') or '').split('\n')
        try:
            return JsonResponse(ejecutar_banco(
                request.POST.get('conversacion_id'), preguntas=preguntas))
        except Exception as ex:
            return JsonResponse({'error': True, 'mensaje': 'No se pudo correr el banco: %s' % ex})

    data = {
        'titulo': 'Centro de IA',
        'modulo': 'IA Cotizaciones',
        'ruta': request.path,
        'fecha': str(date.today()),
    }
    addData(request, data)

    # Todo el tablero responde a este rango: resumen, entornos y API keys.
    # Antes estaba clavado al mes en curso y no se podía mirar una
    # semana concreta para entender un pico de consumo.
    desde, hasta = _rango_desde_request(request)
    hoy_fecha = timezone.now().date()

    # ── Resumen global del mes ───────────────────────────────────────────────
    consumos_mes = _filtrar_rango(ConsumoIA.objects.all(), desde, hasta)
    resumen = {
        'tokens_mes': consumos_mes.aggregate(t=Sum('tokens_total')).get('t') or 0,
        'usd_mes': consumos_mes.aggregate(c=Sum('costo_usd')).get('c') or 0,
        'convs': ConversacionIA.objects.filter(status=True).count(),
        'errores_mes': _filtrar_rango(
            LogIA.objects.filter(nivel='error'), desde, hasta).count(),
        'rag_general': RagAseguradora.objects.filter(es_general=True, status=True).first(),
    }

    # ── Por ASEGURADORA (fusión por nombre) ──────────────────────────────────
    filas_aseg = []
    for r in (RagAseguradora.objects.filter(status=True, es_general=False)
              .select_related('aseguradora').order_by('aseguradora__nombre')):
        if not r.aseguradora:
            continue
        filas_aseg.append({
            'nombre': r.aseguradora.nombre,
            'rag': r,
            'ok': r.tiene_rag(),
            'frag': r.total_fragmentos,
            'docs': r.get_documentos().count(),
        })

    # ── Por ENTORNO/empresa ───────────────────────────────────────────────────
    filas_tenant = []
    configs = ConfiguracionIAEmpresa.objects.filter(status=True).select_related('empresa')
    for cfg in configs:
        empresa = cfg.empresa
        tokens_tenant = (_filtrar_rango(
            ConsumoIA.objects.filter(empresa=empresa), desde, hasta)
            .aggregate(t=Sum('tokens_total')).get('t') or 0)
        convs = ConversacionIA.objects.filter(empresa=empresa, status=True).count()
        # Último error del proveedor: el msgerror de la config o el último log de error
        ultimo_error = (cfg.msgerror or '').strip()
        if not ultimo_error:
            log = (LogIA.objects.filter(empresa=empresa, nivel='error')
                   .order_by('-fecha').first())
            ultimo_error = (log.mensaje[:120] if log else '')
        filas_tenant.append({
            'empresa': empresa,
            'nombre': empresa.nombre,
            'activo': cfg.activo and cfg.credenciales_completas(),
            'credencial': cfg.credencial_nombre(),
            'usd_mes': cfg.costo_consumido_mes(),
            'limite_mensual': cfg.limite_mensual_usd,
            'supera_mensual': cfg.supera_limite_mensual(),
            'tokens_mes': tokens_tenant,
            'convs': convs,
            'error': ultimo_error,
        })
    filas_tenant.sort(key=lambda f: (not f['activo'], -float(f['usd_mes'] or 0)))

    # ── Conversaciones recientes para el banco de pruebas (elegir el objetivo) ──
    convs_prueba = []
    for c in (ConversacionIA.objects.filter(status=True)
              .select_related('empresa').order_by('-id')[:15]):
        convs_prueba.append({
            'id': c.pk,
            'label': '%s · cotización %s (conv %s)' % (
                c.empresa.nombre, c.cotizacion_id, c.pk)})

    # ── Conteo de RAGs por tipo (construidos / total) ────────────────────────
    resumen.update({
        'rags_total': len(filas_aseg),
        'rags_ok': sum(1 for f in filas_aseg if f['ok']),
    })

    # ── Consumo por DÍA (dentro del rango) ───────────────────────────────────
    # El tablero solo mostraba el acumulado del período: no se podía responder
    # "¿cuánto gasté hoy?" sin cambiar el filtro. Esta tabla parte el rango día
    # por día, con la tasa real USD/1M para ver de un vistazo un día caro.
    filas_dia = []
    for fila in consumos_mes.order_by().values('fecha__date').annotate(
            llamadas=Count('id'), tokens=Sum('tokens_total'), usd=Sum('costo_usd')
    ).order_by('-fecha__date'):
        tokens_dia = fila['tokens'] or 0
        usd_dia = fila['usd'] or 0
        filas_dia.append({
            'dia': fila['fecha__date'],
            'llamadas': fila['llamadas'],
            'tokens': tokens_dia,
            'usd': usd_dia,
            'usd_por_1m': (float(usd_dia) / tokens_dia * 1000000) if tokens_dia else 0,
            'es_hoy': fila['fecha__date'] == hoy_fecha,
        })

    # Hoy va aparte del rango: aunque el filtro apunte a otras fechas, la
    # tarjeta de arriba siempre responde "cuánto llevo gastado hoy".
    consumos_hoy = ConsumoIA.objects.filter(fecha__date=hoy_fecha)
    resumen['hoy'] = consumos_hoy.aggregate(
        tokens=Sum('tokens_total'), usd=Sum('costo_usd'), llamadas=Count('id'))

    # ── Consumo por API KEY del pool ─────────────────────────────────────────
    # .order_by() antes del values(): el Meta.ordering ['-fecha'] de
    # ConsumoIA entra al GROUP BY y devolvería una fila por llamada.
    consumo_credencial = {
        r['credencial']: r for r in
        consumos_mes.order_by().values('credencial').annotate(
            tokens=Sum('tokens_total'), usd=Sum('costo_usd'), llamadas=Count('id'))
    }
    filas_credencial = []
    for cred in CredencialIA.objects.filter(status=True).order_by('nombre'):
        r = consumo_credencial.get(cred.pk) or {}
        tokens_cred = r.get('tokens') or 0
        usd_cred = r.get('usd') or 0
        filas_credencial.append({
            'obj': cred,
            'nombre': cred.nombre,
            'proveedor': cred.get_proveedor_display() if hasattr(cred, 'get_proveedor_display') else cred.proveedor,
            'modelo': getattr(cred, 'modelo', '') or '',
            'tokens': tokens_cred,
            'usd': usd_cred,
            'llamadas': r.get('llamadas') or 0,
            'usd_por_1m': (float(usd_cred) / tokens_cred * 1000000) if tokens_cred else 0,
        })
    # El consumo que no quedó atado a ninguna credencial del pool (llamadas
    # anteriores al pool o con la key puesta directamente en la empresa).
    sin_credencial = consumo_credencial.get(None) or {}
    filas_credencial.sort(key=lambda f: -(f['tokens'] or 0))

    data.update({
        'resumen': resumen,
        'filas_aseg': filas_aseg,
        'filas_tenant': filas_tenant,
        'total_aseg': len(filas_aseg),
        'total_tenant': len(filas_tenant),
        'filas_dia': filas_dia,
        'hoy_fecha': hoy_fecha,
        'filas_credencial': filas_credencial,
        'sin_credencial': sin_credencial,
        'servicios_ia': _consumo_por_servicio(consumos_mes, consumos_hoy),
        'convs_prueba': convs_prueba,
        'desde': desde,
        'hasta': hasta,
    })
    return render(request, 'ia/centro/dashboard.html', data)
