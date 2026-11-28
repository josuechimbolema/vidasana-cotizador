"""Catálogo del cotizador AM — patrón estándar del proyecto.

Una sola vista `catalogo_view` para TODOS los recursos
(aseguradoras / planes / planes_dentales / coberturas / tarifas / procedimientos / reglas)
con dispatch por `action`:

GET sin action            → render del listado
GET action=add            → JSON con HTML del form (modal)  → cotizador_am/admin/form.html
GET action=change&id      → JSON con HTML del form precargado
GET action=ficha&id       → ficha completa de la aseguradora
GET action=simular        → prueba del motor de recomendación, sin escribir nada
POST action=add           → form.save() → JsonResponse {"reload": True}
POST action=change        → form.save() (con instance) → JsonResponse {"reload": True}
POST action=edicion_rapida→ valor, destacada y etiqueta corta de una cobertura, sin recargar
POST action=delete        → status=False / delete()      → JsonResponse {"error": False}

Errores → JSON con mensaje y línea (FormError reutiliza dict_error).
"""
import re
from collections import OrderedDict
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.forms.models import model_to_dict
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.template.loader import get_template

from core.custom_models import FormError
from core.funciones import addData, paginador, secure_module
from cotizador_am import funciones_presentacion as fp
from cotizador_am.admin_views._helpers import safe_view_json
from cotizador_am.forms import RECURSOS
from cotizador_am.funciones_catalogo_admin import (
    FRASE_PRESUPUESTO, FRASE_RED, LIMITE_TARJETA, analizar_reglas, analizar_tarifas, coberturas_en_tarjeta,
    condiciones_regla, frase_regla, interpretar_valor, matriz_coberturas, sin_tildes,
    valor_para_editar,
)
from cotizador_am.models import (
    BUDGET_INTENT_CHOICES, MODALIDAD_CHOICES, NETWORK_PREF_CHOICES, AseguradoraAM,
    CoberturaPlanAM, PlanAM, PlanDentalAM, ProcedimientoDentalAM, ReglaRecomendacionAM,
    TarifaAM,
)

URL_ASEGURADORAS = '/cotimedica/admin/catalogo/?recurso=aseguradoras'


def _pk(valor):
    valor = str(valor or '').strip()
    return int(valor) if valor.isdigit() else None


def _planes_con_detalle(planes_qs):
    """Planes con lo necesario para leerlos sin entrar: coberturas, tarifas y reglas."""
    return list(
        planes_qs.select_related('aseguradora')
        .prefetch_related(
            Prefetch('coberturas', queryset=CoberturaPlanAM.objects.filter(status=True)),
            Prefetch('tarifas', queryset=TarifaAM.objects.filter(status=True)
                     .select_related('plan_dental')),
        )
        .annotate(n_reglas=Count('reglas_recomendacion', distinct=True,
                                 filter=Q(reglas_recomendacion__status=True)))
        .order_by('aseguradora__nombre', 'monto_cobertura', 'pk')
    )


# ─────────────────────────────────────────────────────────────────────────────
# GET sub-handlers — listado de cada recurso
# ─────────────────────────────────────────────────────────────────────────────
def _get_aseguradoras(request, data, padre):
    criterio = (request.GET.get('criterio') or '').strip()
    filtros = Q(status=True)
    url_vars = '&recurso=aseguradoras'
    if criterio:
        filtros = filtros & (Q(nombre__icontains=criterio) | Q(nombre_producto__icontains=criterio))
        data['criterio'] = criterio
        url_vars += '&criterio=' + criterio

    listado = AseguradoraAM.objects.filter(filtros).annotate(
        n_planes=Count('planes', distinct=True, filter=Q(planes__status=True)),
        n_dentales=Count('planes_dentales', distinct=True, filter=Q(planes_dentales__status=True)),
        n_reglas=Count('planes__reglas_recomendacion', distinct=True,
                       filter=Q(planes__reglas_recomendacion__status=True)),
    ).order_by('-vigencia_anio', 'nombre')

    data['list_count'] = listado.count()
    data['url_vars'] = url_vars
    paginador(request, listado, 25, data)

    buscar = (request.GET.get('buscar') or '').strip()
    if buscar:
        data['buscar'] = buscar
        termino = sin_tildes(buscar)
        resultados = []
        planes = _planes_con_detalle(PlanAM.objects.filter(status=True, aseguradora__status=True))
        por_aseguradora = OrderedDict()
        for plan in planes:
            por_aseguradora.setdefault(plan.aseguradora, []).append(plan)
        for aseguradora, planes_aseg in por_aseguradora.items():
            filas = matriz_coberturas(planes_aseg, buscar)
            if filas:
                resultados.append({'aseguradora': aseguradora, 'planes': planes_aseg, 'filas': filas})
        procedimientos = [
            p for p in ProcedimientoDentalAM.objects.filter(
                status=True, plan_dental__status=True, plan_dental__aseguradora__status=True,
            ).select_related('plan_dental', 'plan_dental__aseguradora').order_by(
                'plan_dental__aseguradora__nombre', 'plan_dental__codigo', 'orden', 'pk')
            if termino in sin_tildes(p.procedimiento) or termino in sin_tildes(p.categoria)
        ]
        data['resultados_busqueda'] = resultados
        data['procedimientos_busqueda'] = procedimientos
        data['total_busqueda'] = sum(len(r['filas']) for r in resultados) + len(procedimientos)


def _get_planes(request, data, padre):
    aseguradoras = list(AseguradoraAM.objects.filter(status=True).order_by('nombre', '-vigencia_anio'))
    aseg = None
    if padre:
        aseg = next((a for a in aseguradoras if a.pk == _pk(padre)), None)
        if not aseg:
            return redirect(URL_ASEGURADORAS)
    planes_qs = PlanAM.objects.filter(status=True, aseguradora__status=True)
    if aseg:
        planes_qs = planes_qs.filter(aseguradora=aseg)
    planes = _planes_con_detalle(planes_qs)

    dentales = {}
    for d in PlanDentalAM.objects.filter(status=True, aseguradora__status=True).order_by('codigo', 'pk'):
        dentales.setdefault(d.aseguradora_id, []).append(d)

    for plan in planes:
        coberturas = list(plan.coberturas.all())
        resumen = analizar_tarifas(plan.tarifas.all(), dentales.get(plan.aseguradora_id, []))
        tarjeta, automatica = coberturas_en_tarjeta(coberturas)
        plan.n_coberturas = len(coberturas)
        plan.n_destacadas = sum(1 for c in coberturas if c.destacada)
        plan.n_tarjeta = len(tarjeta)
        plan.tarjeta_automatica = automatica
        plan.tarifas_resumen = resumen
        pendientes = []
        if not coberturas:
            pendientes.append(('alerta', 'Sin coberturas cargadas'))
        elif not plan.n_destacadas:
            pendientes.append(('aviso', 'Sin destacadas: la tarjeta elige sola'))
        elif plan.n_destacadas > LIMITE_TARJETA:
            pendientes.append(('aviso', f'{plan.n_destacadas} destacadas: la tarjeta muestra {LIMITE_TARJETA}'))
        if not resumen['total']:
            pendientes.append(('alerta', 'Sin tarifas: no se puede cotizar'))
        for hueco in resumen['huecos']:
            pendientes.append(('alerta', f'Sin tarifa de {hueco["texto"]}'))
        if resumen['total'] and resumen['faltantes']:
            pendientes.append(('alerta', f'Faltan {resumen["faltantes"]} tarifas en la tabla'))
        if resumen['solapes']:
            pendientes.append(('alerta', 'Hay rangos de edad que se pisan'))
        if resumen['total']:
            for d in resumen['dentales_sin_tarifa']:
                pendientes.append(('alerta', f'{d.nombre} sin tarifas'))
        if plan.aseguradora.es_api and not (plan.plan_id_vidabuena or '').strip():
            pendientes.append(('alerta', 'Sin ID de la API: no se puede emitir'))
        if not plan.n_reglas:
            pendientes.append(('aviso', 'Ninguna regla del motor lo recomienda'))
        plan.pendientes = [{'nivel': n, 'texto': t} for n, t in pendientes]
        plan.listo = not any(n == 'alerta' for n, _ in pendientes)

    buscar = (request.GET.get('buscar') or '').strip()
    if buscar:
        data['buscar'] = buscar
        data['matriz'] = matriz_coberturas(planes, buscar)

    data.update({
        'padre': aseg,
        'aseguradoras': aseguradoras,
        'listado': planes,
        'modalidades': MODALIDAD_CHOICES,
        'n_listos': sum(1 for p in planes if p.listo),
        'limite_tarjeta': LIMITE_TARJETA,
        'titulo': f'Planes · {aseg.nombre}' if aseg else 'Planes',
    })


def _get_planes_dentales(request, data, padre):
    aseg = AseguradoraAM.objects.filter(pk=_pk(padre), status=True).first() if _pk(padre) else None
    if not aseg:
        return redirect(URL_ASEGURADORAS)
    qs = aseg.planes_dentales.filter(status=True).annotate(
        n_proc=Count('procedimientos', distinct=True, filter=Q(procedimientos__status=True)),
        n_planes_tarifa=Count('tarifas__plan', distinct=True,
                              filter=Q(tarifas__status=True, tarifas__plan__status=True)),
    ).order_by('codigo')
    data['padre'] = aseg
    data['listado'] = list(qs)
    data['n_planes'] = aseg.planes.filter(status=True).count()
    data['titulo'] = f'Planes dentales · {aseg.nombre}'


def _get_coberturas(request, data, padre):
    plan = PlanAM.objects.select_related('aseguradora').filter(
        pk=_pk(padre), status=True, aseguradora__status=True).first() if _pk(padre) else None
    if not plan:
        return redirect(URL_ASEGURADORAS)
    coberturas = sorted(
        plan.coberturas.filter(status=True),
        key=lambda c: (fp.ORDEN_CATEGORIA.get(c.categoria, len(fp.ORDEN_CATEGORIA)), c.orden, c.pk))
    tarjeta, automatica = coberturas_en_tarjeta(coberturas)

    grupos = OrderedDict()
    for c in coberturas:
        c.valor_interpretado = fp.valor_cobertura(c)
        c.valor_editable = valor_para_editar(c)
        c.no_aplica = fp.es_no_aplica(c.valor_texto) and c.valor_numerico is None
        c.en_tarjeta = c.pk in tarjeta
        grupos.setdefault(c.categoria, []).append(c)

    data.update({
        'padre': plan,
        'grupos': [{'clave': clave,
                    'titulo': fp.TITULO_CATEGORIA.get(clave, clave.replace('_', ' ').title()),
                    'items': items,
                    'n_destacadas': sum(1 for c in items if c.destacada)}
                   for clave, items in grupos.items()],
        'total_coberturas': len(coberturas),
        'n_destacadas': sum(1 for c in coberturas if c.destacada),
        'tarjeta_automatica': automatica,
        'limite_tarjeta': LIMITE_TARJETA,
        'hermanos': list(plan.aseguradora.planes.filter(status=True).order_by('monto_cobertura', 'pk')),
        'criterio': (request.GET.get('criterio') or request.GET.get('q') or '').strip(),
        'categoria': (request.GET.get('categoria') or '').strip(),
        'solo_destacadas': request.GET.get('destacadas') == '1',
        'titulo': f'Coberturas · {plan.nombre}',
    })


def _get_tarifas(request, data, padre):
    plan = PlanAM.objects.select_related('aseguradora').filter(
        pk=_pk(padre), status=True, aseguradora__status=True).first() if _pk(padre) else None
    if not plan:
        return redirect(URL_ASEGURADORAS)

    f_edad = (request.GET.get('edad') or '').strip()
    f_sexo = (request.GET.get('sexo') or '').upper()
    f_dental = (request.GET.get('dental') or '').upper()

    planes_dentales = list(PlanDentalAM.objects.filter(
        aseguradora=plan.aseguradora, status=True).order_by('codigo', 'pk'))
    tarifas = list(plan.tarifas.filter(status=True).select_related('plan_dental'))
    resumen = analizar_tarifas(tarifas, planes_dentales)

    sexos = [s for s in (('M', 'Masculino'), ('F', 'Femenino')) if f_sexo not in ('M', 'F') or s[0] == f_sexo]
    visibles_dentales = [d for d in planes_dentales if not f_dental or d.codigo == f_dental]
    visibles = {(s, d.codigo) for s, _ in sexos for d in visibles_dentales}
    primer_dental = visibles_dentales[0].codigo if visibles_dentales else None
    for fila in resumen['filas']:
        if fila['tipo'] == 'rango':
            fila['visibles'] = [dict(c, inicio=c['dental'] == primer_dental)
                                for c in fila['celdas'] if (c['sexo'], c['dental']) in visibles]

    columnas = [{'sexo': s, 'sexo_label': etiqueta, 'dental_codigo': d.codigo,
                 'dental_nombre': d.nombre, 'inicio_grupo': i == 0}
                for s, etiqueta in sexos for i, d in enumerate(visibles_dentales)]

    data.update({
        'padre': plan,
        'listado': tarifas,
        'resumen': resumen,
        'planes_dentales': planes_dentales,
        'grupos_sexo': [{'sexo': s, 'label': etiqueta, 'n': len(visibles_dentales)} for s, etiqueta in sexos],
        'columnas_pivote': columnas,
        'n_columnas': len(columnas) + 2,
        'hermanos': list(plan.aseguradora.planes.filter(status=True).order_by('monto_cobertura', 'pk')),
        'filtro_edad': f_edad if f_edad.isdigit() else '',
        'filtro_sexo': f_sexo if f_sexo in ('M', 'F') else '',
        'filtro_dental': f_dental,
        'titulo': f'Tarifas · {plan.nombre}',
    })


def _get_procedimientos(request, data, padre):
    pd = PlanDentalAM.objects.select_related('aseguradora').filter(
        pk=_pk(padre), status=True).first() if _pk(padre) else None
    if not pd:
        return redirect(URL_ASEGURADORAS)
    grupos = OrderedDict()
    for p in pd.procedimientos.filter(status=True).order_by('orden', 'pk'):
        grupos.setdefault((p.categoria or '').strip() or 'Sin categoría', []).append(p)
    data.update({
        'padre': pd,
        'grupos': [{'titulo': titulo, 'items': items,
                    'n_sin_copago': sum(1 for p in items if not p.copago)}
                   for titulo, items in grupos.items()],
        'total_procedimientos': sum(len(v) for v in grupos.values()),
        'hermanos': list(PlanDentalAM.objects.filter(
            aseguradora_id=pd.aseguradora_id, status=True).order_by('codigo', 'pk')),
        'criterio': (request.GET.get('criterio') or request.GET.get('q') or '').strip(),
        'titulo': f'Procedimientos · {pd.nombre}',
    })


def _get_reglas(request, data, padre):
    """Reglas del motor, siempre en el contexto de una aseguradora."""
    aseg = AseguradoraAM.objects.filter(pk=_pk(padre), status=True).first() if _pk(padre) else None
    if not aseg:
        return redirect(URL_ASEGURADORAS)

    globales = list(
        ReglaRecomendacionAM.objects
        .filter(status=True, plan__status=True, plan__aseguradora__status=True)
        .select_related('plan', 'plan__aseguradora')
        .order_by('prioridad', 'pk'))
    analisis = analizar_reglas(globales)
    posicion = {r.pk: i for i, r in enumerate(globales, start=1)}

    reglas = list(
        ReglaRecomendacionAM.objects
        .filter(status=True, plan__aseguradora=aseg)
        .select_related('plan', 'plan__aseguradora')
        .order_by('prioridad', 'pk'))
    for r in reglas:
        r.frase = frase_regla(r)
        r.condiciones = condiciones_regla(r)
        r.ignorada = not r.plan.status
        r.tapada_por = analisis.get(r.pk, {}).get('tapada_por')
        r.posicion = posicion.get(r.pk)

    defaults = [r for r in globales if r.es_default]
    data.update({
        'padre': aseg,
        'listado': reglas,
        'list_count': len(reglas),
        'n_tapadas': sum(1 for r in reglas if r.tapada_por),
        'n_globales': len(globales),
        'otras_aseguradoras': len({r.plan.aseguradora_id for r in globales} - {aseg.pk}),
        'defaults': defaults,
        'opciones_presupuesto': BUDGET_INTENT_CHOICES,
        'opciones_red': NETWORK_PREF_CHOICES,
        'criterio': (request.GET.get('criterio') or '').strip(),
        'titulo': f'Reglas del motor · {aseg.nombre}',
    })


GET_HANDLERS = {
    'aseguradoras':    _get_aseguradoras,
    'planes':          _get_planes,
    'planes_dentales': _get_planes_dentales,
    'coberturas':      _get_coberturas,
    'tarifas':         _get_tarifas,
    'procedimientos':  _get_procedimientos,
    'reglas':          _get_reglas,
}


# ─────────────────────────────────────────────────────────────────────────────
# Form helper — instancia el Form con el padre/plan seteado cuando aplica
# ─────────────────────────────────────────────────────────────────────────────
def _build_form(request, recurso, instance=None):
    spec = RECURSOS[recurso]
    Form = spec['form']
    kwargs = {'request': request, 'instance': instance}
    # TarifaAMForm necesita conocer el plan para filtrar plan_dental
    if recurso == 'tarifas':
        plan = None
        if instance:
            plan = instance.plan
        else:
            pk_padre = request.GET.get('pk_padre') or request.POST.get('pk_padre')
            if _pk(pk_padre):
                plan = PlanAM.objects.filter(pk=_pk(pk_padre), status=True).first()
        kwargs['plan'] = plan

    # ReglaRecomendacionAMForm filtra los planes por la aseguradora padre
    if recurso == 'reglas':
        aseg = None
        if instance and instance.plan_id:
            aseg = instance.plan.aseguradora
        else:
            pk_padre = request.GET.get('pk_padre') or request.POST.get('pk_padre')
            if _pk(pk_padre):
                aseg = AseguradoraAM.objects.filter(pk=_pk(pk_padre), status=True).first()
        kwargs['aseguradora'] = aseg
    if request.method == 'POST':
        return Form(request.POST, request.FILES, **kwargs)
    if instance:
        return Form(initial=model_to_dict(instance), **kwargs)
    # Una celda vacía de la tabla de tarifas abre el alta con su rango, sexo y dental.
    if recurso == 'tarifas':
        inicial = {k: request.GET[k] for k in ('sexo', 'edad_min', 'edad_max', 'plan_dental')
                   if (request.GET.get(k) or '').strip()}
        if inicial:
            return Form(initial=inicial, **kwargs)
    return Form(**kwargs)


def _set_padre(obj, recurso, request):
    """Setea el FK padre del objeto antes de save() según el recurso."""
    spec = RECURSOS[recurso]
    padre_field = spec['padre_field']
    if not padre_field:
        return
    pk_padre = request.POST.get('pk_padre') or request.GET.get('pk_padre')
    if _pk(pk_padre):
        setattr(obj, f'{padre_field}_id', _pk(pk_padre))


# ─────────────────────────────────────────────────────────────────────────────
# VISTA ÚNICA
# ─────────────────────────────────────────────────────────────────────────────
@login_required
@secure_module
@safe_view_json
def catalogo_view(request):
    # El recurso se lee PRIMERO del POST. `forms.js` postea a `window.location`, no al
    # `action` del form, asi que en la ficha de una aseguradora
    # (?recurso=aseguradoras&action=ficha&id=1) el querystring dice «aseguradoras»
    # aunque se este editando un plan. El form ya manda el hidden `recurso` correcto.
    recurso = (request.POST.get('recurso') or request.GET.get('recurso')
               or 'aseguradoras').strip()
    if recurso not in RECURSOS:
        return JsonResponse({'result': False, 'mensaje': f'Recurso desconocido: {recurso}'}, status=400)
    spec = RECURSOS[recurso]
    Modelo = spec['modelo']

    # ═══════════════════════════ POST ═══════════════════════════
    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        res_json = []
        try:
            with transaction.atomic():
                if action == 'add':
                    form = _build_form(request, recurso)
                    if form.is_valid():
                        obj = form.save(commit=False)
                        _set_padre(obj, recurso, request)
                        obj.save()
                        form.save_m2m()
                        messages.success(request, 'Registro guardado')
                        res_json.append({'error': False, 'reload': True})
                    else:
                        raise FormError(form)

                elif action == 'change':
                    instance = Modelo.objects.get(pk=int(request.POST['pk']), status=True)
                    form = _build_form(request, recurso, instance=instance)
                    if form.is_valid():
                        obj = form.save(commit=False)
                        _set_padre(obj, recurso, request)
                        obj.save()
                        form.save_m2m()
                        messages.success(request, 'Registro editado')
                        res_json.append({'error': False, 'reload': True})
                    else:
                        raise FormError(form)

                elif action == 'edicion_rapida' and recurso == 'coberturas':
                    cobertura = CoberturaPlanAM.objects.select_related('plan').filter(
                        pk=_pk(request.POST.get('id')), plan_id=_pk(request.POST.get('pk_padre')),
                        status=True, plan__status=True, plan__aseguradora__status=True,
                    ).first()
                    error = ''
                    campos = []
                    if cobertura is None:
                        error = 'Esa cobertura ya no está activa en este plan. Recargá la página.'
                    if not error and 'valor' in request.POST:
                        texto, numero = interpretar_valor(request.POST.get('valor'))
                        if not texto:
                            error = 'Escribí el valor. Si el plan no la cubre, poné «No aplica».'
                        else:
                            cobertura.valor_texto, cobertura.valor_numerico = texto, numero
                            campos += ['valor_texto', 'valor_numerico']
                    if not error and 'etiqueta_corta' in request.POST:
                        etiqueta = ' '.join((request.POST.get('etiqueta_corta') or '').split())
                        if len(etiqueta) > 80:
                            error = f'La etiqueta corta admite 80 caracteres y tiene {len(etiqueta)}.'
                        else:
                            cobertura.etiqueta_corta = etiqueta
                            campos.append('etiqueta_corta')
                    if not error and 'destacada' in request.POST:
                        cobertura.destacada = request.POST.get('destacada') in ('1', 'true', 'on')
                        campos.append('destacada')
                    if not error and not campos:
                        error = 'No llegó ningún dato para guardar.'

                    if error:
                        res_json = {'error': True, 'message': error}
                    else:
                        cobertura.save(request=request, update_fields=campos)
                        hermanas = list(cobertura.plan.coberturas.filter(status=True))
                        tarjeta, automatica = coberturas_en_tarjeta(hermanas)
                        no_aplica = fp.es_no_aplica(cobertura.valor_texto) and cobertura.valor_numerico is None
                        aviso = ''
                        if cobertura.destacada and no_aplica:
                            aviso = 'Está destacada pero dice «No aplica»: no sale en la tarjeta.'
                        elif cobertura.destacada and cobertura.pk not in tarjeta:
                            aviso = (f'Ya hay {LIMITE_TARJETA} destacadas antes que esta: '
                                     f'no entra en la tarjeta.')
                        res_json = {
                            'error': False,
                            'id': cobertura.pk,
                            'valor': fp.valor_cobertura(cobertura),
                            'valor_editable': valor_para_editar(cobertura),
                            'no_aplica': no_aplica,
                            'destacada': cobertura.destacada,
                            'etiqueta_corta': cobertura.etiqueta_corta,
                            'en_tarjeta': tarjeta,
                            'tarjeta_automatica': automatica,
                            'n_destacadas': sum(1 for c in hermanas if c.destacada),
                            'aviso': aviso,
                        }

                elif action == 'duplicar' and recurso == 'aseguradoras':
                    from cotizador_am.funciones_catalogo_duplicar import duplicar_aseguradora
                    origen = AseguradoraAM.objects.get(pk=int(request.POST['id']))
                    nuevo_nombre = (request.POST.get('nuevo_nombre') or '').strip()
                    nuevo_producto = (request.POST.get('nuevo_producto') or '').strip()
                    vig = (request.POST.get('nueva_vigencia') or '').strip()
                    nueva_vigencia = int(vig) if vig.isdigit() else None
                    if not nuevo_nombre:
                        res_json.append({'error': True, 'message': 'Ingrese el nombre de la nueva aseguradora.'})
                    else:
                        try:
                            nueva, cont = duplicar_aseguradora(
                                origen, nuevo_nombre, nuevo_producto, nueva_vigencia,
                            )
                            messages.success(
                                request,
                                f'Aseguradora duplicada como "{nueva}": '
                                f'{cont["planes"]} planes, {cont["coberturas"]} coberturas, '
                                f'{cont["tarifas"]} tarifas, {cont["dentales"]} dentales, '
                                f'{cont["procedimientos"]} procedimientos y {cont["reglas"]} reglas.'
                            )
                            res_json.append({'error': False, 'reload': True})
                        except ValueError as ex:
                            res_json.append({'error': True, 'message': str(ex)})

                elif action == 'delete':
                    instance = Modelo.objects.get(pk=int(request.POST['id']), status=True)
                    if hasattr(instance, 'status'):
                        # Baja en cascada: apagar solo la aseguradora dejaria sus
                        # planes y tarifas activos y cotizables.
                        from cotizador_am.funciones_catalogo_borrado import (
                            apagar_en_cascada, resumen)
                        detalle = resumen(apagar_en_cascada(recurso, instance))
                        messages.success(request, 'Registro eliminado{}'.format(
                            ' junto con ' + detalle if detalle else ''))
                    else:
                        instance.delete()
                        messages.success(request, 'Registro eliminado')
                    res_json = {'error': False}

                else:
                    res_json.append({'error': True, 'message': f'Acción inválida: {action}'})
        except FormError as ex:
            res_json.append(ex.dict_error)
        except Exception as ex:
            res_json.append({'error': True, 'message': f'Intente nuevamente: {ex}'})
        return JsonResponse(res_json, safe=False)

    # ═══════════════════════════ GET ═══════════════════════════
    data = {
        'titulo':  f'{spec["label"]}',
        'modulo':  'Cotizador AM',
        'ruta':    request.path,
        'fecha':   str(date.today()),
        'recurso': recurso,
        'meta':    spec,
    }
    addData(request, data)

    accion_get = (request.GET.get('action') or '').strip().lower()

    # GET action=add → JSON con HTML del form en blanco
    if accion_get == 'add':
        data['action'] = 'add'
        data['form'] = _build_form(request, recurso)
        template = get_template('cotizador_am/admin/form.html')
        return JsonResponse({'result': True, 'data': template.render(data)})

    # GET action=change&id → JSON con HTML del form precargado
    if accion_get == 'change':
        try:
            instance = Modelo.objects.get(pk=int(request.GET['id']), status=True)
        except (Modelo.DoesNotExist, ValueError, KeyError):
            return JsonResponse({'result': False, 'mensaje': 'Registro no encontrado.'}, status=404)
        data['action'] = 'change'
        data['filtro'] = instance
        data['form'] = _build_form(request, recurso, instance=instance)
        template = get_template('cotizador_am/admin/form.html')
        return JsonResponse({'result': True, 'data': template.render(data)})

    # GET action=simular → qué plan recomienda el motor para un grupo. Solo lee.
    if accion_get == 'simular':
        from cotizador_am.funciones_cotizador_am import (
            normalizar_budget, recomendar_plan, riesgo_por_edad, tipo_familia)
        edades = [int(e) for e in re.findall(r'\d+', request.GET.get('edades') or '')]
        presupuesto = (request.GET.get('presupuesto') or 'desconocido').strip()
        red = (request.GET.get('red') or 'desconocido').strip()
        maxima = request.GET.get('maxima') in ('1', 'true', 'on')
        if not edades:
            return JsonResponse({'result': False, 'mensaje': 'Escribí al menos una edad, ej.: 45, 42, 12.'})
        if len(edades) > 12:
            return JsonResponse({'result': False, 'mensaje': 'El grupo admite hasta 12 personas.'})
        if any(e > 99 for e in edades):
            return JsonResponse({'result': False, 'mensaje': 'Las edades van de 0 a 99 años.'})
        if presupuesto not in dict(BUDGET_INTENT_CHOICES):
            presupuesto = 'desconocido'
        if red not in dict(NETWORK_PREF_CHOICES):
            red = 'desconocido'

        empresa = getattr(request, 'empresa', None)
        codigo, razon, regla = recomendar_plan(
            [{'age': e} for e in edades], presupuesto, red, maxima, empresa=empresa)
        riesgo = riesgo_por_edad(max(edades))
        familia = tipo_familia(len(edades))
        maxima_efectiva = maxima or normalizar_budget(presupuesto) == 'alta_proteccion'
        lectura = [
            {'bajo': 'Riesgo bajo', 'medio': 'Riesgo medio', 'alto': 'Riesgo alto'}[riesgo]
            + f' (el mayor tiene {max(edades)} años)',
            {'individual': 'Una persona', 'titular_mas_uno': 'Dos personas',
             'familia': f'{len(edades)} personas'}[familia],
            FRASE_PRESUPUESTO.get(normalizar_budget(presupuesto), presupuesto).capitalize(),
            FRASE_RED.get(red, red).capitalize(),
            'Pide máxima protección' if maxima_efectiva else 'No pide máxima protección',
            'Bróker: %s (solo sus aseguradoras habilitadas)' % (
                getattr(empresa, 'nombre', None) or getattr(empresa, 'host', None) or 'todos'),
        ]
        if regla is None:
            return JsonResponse({'result': True, 'regla_id': None, 'lectura': lectura,
                                 'mensaje': razon})
        aseg_actual = _pk(request.GET.get('pk_padre'))
        return JsonResponse({
            'result': True,
            'lectura': lectura,
            'regla_id': regla.pk,
            'regla_nombre': regla.nombre,
            'prioridad': regla.prioridad,
            'frase': frase_regla(regla),
            'es_default': regla.es_default,
            'plan': regla.plan.nombre,
            'plan_codigo': codigo,
            'aseguradora': str(regla.plan.aseguradora),
            'otra_aseguradora': bool(aseg_actual) and regla.plan.aseguradora_id != aseg_actual,
            'razon': razon,
        })

    # Select2 en vivo del catalogo de la aseguradora (planes de la API, CIE10,
    # bancos). Vivia en la pantalla de emision del back-office, que se elimino.
    if accion_get in ('plans', 'disease', 'banks'):
        from cotizador_am.funciones_emision import responder_proxy_catalogo
        respuesta = responder_proxy_catalogo(request, getattr(request, 'empresa', None))
        if respuesta is not None:
            return respuesta

    # GET action=integracion&id → ficha de la integracion de una aseguradora
    if accion_get == 'integracion' and recurso == 'aseguradoras':
        try:
            instance = Modelo.objects.get(pk=int(request.GET['id']), status=True)
        except (Modelo.DoesNotExist, ValueError, KeyError):
            return JsonResponse({'result': False, 'mensaje': 'Registro no encontrado.'}, status=404)
        data['integracion'] = _ficha_integracion(instance)
        template = get_template('cotizador_am/admin/integracion.html')
        return JsonResponse({'result': True, 'data': template.render(data)})

    # GET action=arbol_borrado&id → JSON con el HTML de lo que se va a apagar
    if accion_get == 'arbol_borrado':
        try:
            instance = Modelo.objects.get(pk=int(request.GET['id']), status=True)
        except (Modelo.DoesNotExist, ValueError, KeyError):
            return JsonResponse({'result': False, 'mensaje': 'Registro no encontrado.'}, status=404)
        from cotizador_am.funciones_catalogo_borrado import arbol_de_borrado
        nombre, ramas = arbol_de_borrado(recurso, instance)
        data.update({'pk': instance.pk, 'nombre_registro': nombre,
                     'ramas': [r for r in ramas if r['cantidad']],
                     'etiqueta_registro': spec['label']})
        template = get_template('cotizador_am/admin/arbol_borrado.html')
        return JsonResponse({'result': True, 'data': template.render(data)})

    # GET action=ficha (solo aseguradoras)
    if accion_get == 'ficha' and recurso == 'aseguradoras':
        return _render_ficha(request, data)

    # GET sin action → listado
    pk_padre = request.GET.get('pk_padre')
    handler = GET_HANDLERS[recurso]
    resp = handler(request, data, pk_padre)
    if resp is not None:
        return resp
    return render(request, 'cotizador_am/admin/catalogo.html', data)


# ─────────────────────────────────────────────────────────────────────────────
# Ficha completa (action=ficha&recurso=aseguradoras&id=<pk>)
# ─────────────────────────────────────────────────────────────────────────────
def _render_ficha(request, data):
    from cotizador_am.funciones_presentacion import ORDEN_CATEGORIA, TITULO_CATEGORIA
    pk = request.GET.get('id') or request.GET.get('pk_padre')
    if not pk:
        return JsonResponse({'result': False, 'mensaje': 'id requerido'}, status=400)
    aseguradora = AseguradoraAM.objects.filter(pk=int(pk), status=True).first()
    if not aseguradora:
        return redirect('/cotimedica/admin/catalogo/?recurso=aseguradoras')

    planes_qs = (aseguradora.planes
                 .filter(status=True)
                 .prefetch_related('coberturas', 'tarifas__plan_dental')
                 .order_by('monto_cobertura', 'pk'))  # 'pk' desempata: sin el, dos planes del
                 # mismo monto cambiaban de lugar en cada recarga (orden no determinista).
    planes_dentales = list(
        PlanDentalAM.objects.filter(aseguradora=aseguradora, status=True).order_by('codigo', 'pk')
    )
    dentales_codigos = [d.codigo for d in planes_dentales]
    sexos = [('M', 'Masculino'), ('F', 'Femenino')]

    # Reglas que apuntan a planes de esta aseguradora (decision engine)
    from cotizador_am.models import ReglaRecomendacionAM
    reglas_por_plan = {}
    for r in (ReglaRecomendacionAM.objects
              .filter(plan__aseguradora=aseguradora, status=True)
              .select_related('plan')
              .order_by('prioridad', 'pk')):
        reglas_por_plan.setdefault(r.plan_id, []).append(r)

    planes_data = []
    for plan in planes_qs:
        # Mismo orden de lectura que el cuadro de cobertura del cotizador y del PDF
        # (funciones_presentacion); acá se agrupan los objetos y no sus textos porque
        # cada fila se edita desde la ficha.
        coberturas_por_cat = OrderedDict()
        for c in sorted((c for c in plan.coberturas.all() if c.status),
                        key=lambda c: (ORDEN_CATEGORIA.get(c.categoria, len(ORDEN_CATEGORIA)),
                                       c.orden, c.pk)):
            titulo = TITULO_CATEGORIA.get(c.categoria, c.categoria.replace('_', ' ').title())
            coberturas_por_cat.setdefault(titulo, []).append(c)
        tarifas_vigentes = [t for t in plan.tarifas.all() if t.status]
        rangos_set, pivote = set(), {}
        for t in tarifas_vigentes:
            rng = (t.edad_min, t.edad_max)
            rangos_set.add(rng)
            pivote.setdefault(rng, {})[(t.sexo, t.plan_dental.codigo)] = t
        pivote_rows = []
        for rng in sorted(rangos_set, key=lambda r: r[0]):
            celdas = [{'sexo': s, 'dental_codigo': d, 'tarifa': pivote.get(rng, {}).get((s, d))}
                      for s, _ in sexos for d in dentales_codigos]
            pivote_rows.append({'edad_min': rng[0], 'edad_max': rng[1], 'celdas': celdas})

        planes_data.append({
            'plan': plan,
            'coberturas_por_cat': list(coberturas_por_cat.items()),
            'total_coberturas':   sum(len(v) for v in coberturas_por_cat.values()),
            'pivote_rows':        pivote_rows,
            'total_tarifas':      len(tarifas_vigentes),
            'reglas':             reglas_por_plan.get(plan.pk, []),
        })

    dentales_data = []
    for pd in planes_dentales:
        proc_por_cat = OrderedDict()
        for p in pd.procedimientos.filter(status=True).order_by('categoria', 'orden', 'pk'):
            proc_por_cat.setdefault(p.categoria or 'Sin categoría', []).append(p)
        dentales_data.append({
            'plan_dental': pd,
            'proc_por_cat': list(proc_por_cat.items()),
            'total_procedimientos': pd.procedimientos.filter(status=True).count(),
        })

    columnas_pivote = [{
        'sexo': s_code, 'sexo_label': s_label,
        'dental_codigo': d.codigo, 'dental_nombre': d.nombre,
    } for s_code, s_label in sexos for d in planes_dentales]

    data.update({
        'aseguradora':      aseguradora,
        'planes_data':      planes_data,
        'dentales_data':    dentales_data,
        'planes_dentales':  planes_dentales,
        'columnas_pivote':  columnas_pivote,
        'total_planes':     len(planes_data),
        'total_dentales':   len(dentales_data),
    })
    return render(request, 'cotizador_am/admin/ficha.html', data)


def _ficha_integracion(aseguradora):
    """Qué hay detrás del badge de la columna Integración.

    Responde de una sola mirada la pregunta que hoy obliga a abrir tres pantallas:
    si esta aseguradora emite por API, si sus credenciales están cargadas, si sus
    planes están mapeados con los de la aseguradora y si sus llamadas fallan.
    """
    from cotizador_am.models import (AseguradoraEmpresaAM, EmisionApiRequestAM,
                                     PlanAM)

    es_api = aseguradora.modo_cotizacion == 'API'
    ficha = {
        'aseguradora': str(aseguradora),
        'es_api': es_api,
        'codigo_api': aseguradora.codigo_api or '',
        'empresas': list(
            AseguradoraEmpresaAM.todos.filter(
                aseguradora=aseguradora, habilitada=True, status=True,
            ).values_list('empresa__nombre', flat=True)),
    }

    if not es_api:
        return ficha

    from seguridad.funciones_credenciales_api import get_credencial
    host = get_credencial('VIDA_BUENA_AM.Host', '') or ''
    token = get_credencial('VIDA_BUENA_AM.Token', '') or ''
    planes = list(PlanAM.objects.filter(aseguradora=aseguradora, status=True))
    sin_mapear = [p.nombre for p in planes if not (p.plan_id_vidabuena or '').strip()]
    trazas = EmisionApiRequestAM.objects.filter(status=True)

    ficha.update({
        'host': host,
        # El token no se muestra entero ni a un administrador: la pantalla de
        # credenciales es la unica que lo edita.
        'credencial': (token[:4] + '••••••' + token[-4:]) if len(token) > 8 else
                      ('••••••' if token else ''),
        'planes_total': len(planes),
        'planes_mapeados': len(planes) - len(sin_mapear),
        'planes_sin_mapear': sin_mapear[:6],
        'trazas': trazas.count(),
        'trazas_con_error': trazas.filter(con_error=True).count(),
    })
    return ficha
