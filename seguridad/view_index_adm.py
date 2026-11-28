# -*- coding: utf-8 -*-
"""Panel administrativo: lo que pasó hoy y a dónde ir ahora.

Antes era una grilla de módulos y nada más — el mismo menú del sidebar, repetido. Ahora
abre con las cifras del negocio (cotizaciones, emisiones, brókers, gasto de IA), los
accesos que cada usuario fijó, lo que se movió recién y lo que necesita atención. La
grilla de módulos queda abajo, que es donde sirve: para encontrar lo que no se usa a diario.
"""
import sys
from datetime import date, datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.http import JsonResponse
from django.shortcuts import render

from core.funciones import addData, secure_module
from core.funciones_adicionales import salva_logs

from .models import Modulo, ModuloFavorito

MAXIMO_FAVORITOS = 12


@login_required
@secure_module
def index_adm(request):
    data = {
        'titulo': 'Panel',
        'descripcion': 'El pulso del sistema y tus accesos a mano.',
        'modulo': 'Menu',
        'ruta': '/',
        'fecha': datetime.now(),
    }
    addData(request, data)

    if request.method == 'POST':
        res_json = []
        action = request.POST['action']
        try:
            if action == 'favorito':
                modulo = Modulo.objects.get(pk=int(request.POST['id']), status=True)
                favoritos, _creado = ModuloFavorito.objects.get_or_create(usuario=request.user)
                fijados = favoritos.ids()
                if modulo.pk in fijados:
                    favoritos.modulos.remove(modulo)
                    mensaje = 'Quitaste «{}» de favoritos.'.format(modulo.nombre)
                    messages.error(request, mensaje)
                    fijado = False
                else:
                    if len(fijados) >= MAXIMO_FAVORITOS:
                        raise ValueError(
                            'Ya tenés {} accesos fijados, que es el máximo. Quitá uno para '
                            'agregar otro.'.format(MAXIMO_FAVORITOS))
                    favoritos.modulos.add(modulo)
                    mensaje = 'Agregaste «{}» a favoritos.'.format(modulo.nombre)
                    messages.success(request, mensaje)
                    fijado = True
                res_json.append({'error': False, 'fijado': fijado, 'message': mensaje})

        except Modulo.DoesNotExist:
            res_json.append({'error': True, 'message': 'El módulo ya no existe.'})
        except ValueError as ex:
            res_json.append({'error': True, 'message': str(ex)})
        except Exception as ex:
            salva_logs(request, __file__, request.method, action, type(ex).__name__,
                       'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
            res_json.append({'error': True, 'message': 'Intente nuevamente'})
        return JsonResponse(res_json, safe=False)

    # `addData` ya lo resolvió: tiene grupos (o es superusuario). Sin grupos no hay
    # menú ni panel que mostrar, solo el aviso.
    if not data['PERFIL_EXISTE']:
        return render(request, 'seguridad/index_adm.html', data)

    permitidos = data.get('modulos_id') or []

    # Accesos fijados por este usuario, cruzados con lo que su rol todavía puede ver:
    # quitarle un permiso no obliga a limpiarle los favoritos.
    favoritos = ModuloFavorito.objects.filter(usuario=request.user).first()
    fijados = favoritos.ids() if favoritos else []
    data['favoritos_id'] = fijados
    data['favoritos'] = Modulo.objects.filter(
        pk__in=[m for m in fijados if m in permitidos], status=True).order_by('nombre')

    hoy = date.today()
    primero_del_mes = hoy.replace(day=1)

    from cotizador_am.admin_views._alcance import alcance_total, cotizaciones_visibles
    from cotizador_am.admin_views.clientes import clientes_visibles
    from cotizador_am.models import CotizacionAM, EmisionAM
    from ia.models import ConfiguracionIAEmpresa, ConsumoIA, CredencialIA
    from seguridad.models import Empresa

    # Superusuario: todos los brókers, gasto de IA y alertas de las ApiKeys. Cualquier
    # otro usuario, su entorno (core/funciones_entorno.py): sus cotizaciones, emisiones
    # y clientes, con el mismo corte que esas pantallas.
    data['vista_plataforma'] = plataforma = alcance_total(request)
    cotizaciones = cotizaciones_visibles(request, CotizacionAM).filter(status=True)
    emisiones = cotizaciones_visibles(request, EmisionAM).filter(status=True)
    clientes = clientes_visibles(request).filter(status=True)

    data['kpis'] = kpis = {
        'cotizaciones_mes': cotizaciones.filter(fecha_cotizacion__gte=primero_del_mes).count(),
        'cotizaciones_hoy': cotizaciones.filter(fecha_cotizacion=hoy).count(),
        'emitidas_mes': emisiones.filter(
            estado='CREADA', fecha_registro__date__gte=primero_del_mes).count(),
        'emitidas_total': emisiones.filter(estado='CREADA').count(),
        'emisiones_error': emisiones.filter(estado='ERROR').count(),
        'clientes_total': clientes.count(),
        'clientes_mes': clientes.filter(fecha_registro__date__gte=primero_del_mes).count(),
    }
    if plataforma:
        kpis['brokers_activos'] = Empresa.objects.filter(status=True, activa=True).count()
        kpis['gasto_ia_mes'] = ConsumoIA.todos.filter(fecha__date__gte=primero_del_mes).aggregate(
            v=Sum('costo_usd'))['v'] or 0
    else:
        from core.funciones_entorno import empresa_del_usuario
        empresa = empresa_del_usuario(request)
        data['nombre_entorno'] = empresa.nombre if empresa else ''

    # Las tarjetas y alertas enlazan solo a pantallas que el rol puede abrir.
    urls_permitidas = set(Modulo.objects.filter(pk__in=permitidos).values_list('url', flat=True))
    data['url_cotizaciones'] = '/cotimedica/admin/cotizaciones/'
    data['url_emisiones'] = '/cotimedica/admin/emisiones/'
    data['url_clientes'] = '/cotimedica/admin/clientes/'
    data['urls_permitidas'] = urls_permitidas

    # Alertas: solo contadores con su enlace. Un listado de las ultimas filas no aporta
    # nada que la pantalla del modulo no muestre mejor — lo que sirve en el panel es
    # cuantas cosas hay esperando y el camino directo para ir a resolverlas.
    pendientes = []
    if plataforma:
        keys_falla = CredencialIA.objects.filter(status=True).exclude(ultimo_error='').count()
        if keys_falla:
            pendientes.append({
                'texto': '{} ApiKey{} de IA con error en su última prueba'.format(
                    keys_falla, '' if keys_falla == 1 else 's'),
                'url': '/ia/admin/credenciales/?estado=con_error', 'tono': 'danger'})

        keys_sin_probar = CredencialIA.objects.filter(status=True, ultima_prueba__isnull=True).count()
        if keys_sin_probar:
            pendientes.append({
                'texto': '{} ApiKey{} de IA sin probar nunca'.format(
                    keys_sin_probar, '' if keys_sin_probar == 1 else 's'),
                'url': '/ia/admin/credenciales/?estado=sin_probar', 'tono': 'warning'})

    if kpis['emisiones_error']:
        pendientes.append({
            'texto': '{} {} en error contra la aseguradora'.format(
                kpis['emisiones_error'],
                'emisión quedó' if kpis['emisiones_error'] == 1 else 'emisiones quedaron'),
            'url': '/cotimedica/admin/emisiones/?estado=ERROR', 'tono': 'danger'})

    if plataforma:
        sin_asistente = Empresa.objects.filter(status=True, activa=True).exclude(
            pk__in=ConfiguracionIAEmpresa.todos.filter(status=True, activo=True)
            .values_list('empresa_id', flat=True)).count()
        if sin_asistente:
            pendientes.append({
                'texto': '{} bróker{} sin asistente IA encendido'.format(
                    sin_asistente, '' if sin_asistente == 1 else 's'),
                'url': '/ia/admin/configuracion/', 'tono': 'secondary'})

    enviadas = cotizaciones.filter(estado='ENVIADA').count()
    if enviadas:
        pendientes.append({
            'texto': '{} {} esperando emisión'.format(
                enviadas, 'cotización enviada' if enviadas == 1 else 'cotizaciones enviadas'),
            'url': '/cotimedica/admin/cotizaciones/', 'tono': 'primary'})

    pendientes = [p for p in pendientes if p['url'].split('?')[0] in urls_permitidas]
    data['pendientes'] = pendientes
    data['maximo_favoritos'] = MAXIMO_FAVORITOS
    data['buscar'] = (request.GET.get('buscar') or '').strip()

    # Grilla de modulos SIN los que ya estan fijados arriba: repetirlos era ruido. Los
    # grupos que quedan vacios no se pintan. `grupos` no se toca: es la variable con la
    # que base.html arma el menu lateral.
    grupos_panel = []
    for grupo in (data.get('grupos') or []):
        modulos = [m for m in grupo.modulos_activos()
                   if m.id in permitidos and m.id not in fijados]
        if modulos:
            grupos_panel.append({'nombre': grupo.nombre, 'icono': grupo.icono,
                                 'modulos': modulos})
    data['grupos_panel'] = grupos_panel
    return render(request, 'seguridad/index_adm.html', data)
