# -*- coding: utf-8 -*-
"""Cotizador público — paso 2: planes disponibles."""
import logging
from datetime import date
from decimal import Decimal

from django.shortcuts import render

from core.funciones import addData

from .funciones_cotizador_am import (calcular_edad, crear_cotizacion_am, parse_fecha,
                                     planes_de_empresa, recomendar_plan)
from .funciones_presentacion import coberturas_agrupadas, coberturas_destacadas, etiquetar_parentescos
from .funciones_publicas import (empresa_actual, empresa_requerida, err_json, firmar_datos, leer_body,
                                 leer_token, ok_json)
from .models import PlanDentalAM, ReglaRecomendacionAM, TarifaAM

logger = logging.getLogger('django.request')

_BUDGET_A_TIPO = {
    'economico': ('ECONOMICO', 'Económico'),
    'equilibrio': ('EQUILIBRADO', 'Equilibrado'),
    'alta_proteccion': ('ALTA_PROTECCION', 'Alta protección'),
}


def _tipos_por_plan():
    budgets = {}
    for regla in ReglaRecomendacionAM.objects.filter(
        status=True, plan__status=True, plan__aseguradora__status=True,
    ).values('plan_id', 'budget_intent'):
        if regla['budget_intent']:
            budgets.setdefault(regla['plan_id'], set()).add(regla['budget_intent'])

    tipos = {}
    for plan_id, intenciones in budgets.items():
        if len(intenciones) == 1:
            tipos[plan_id] = _BUDGET_A_TIPO.get(next(iter(intenciones)), ('VERSATIL', 'Versátil'))
        else:
            tipos[plan_id] = ('VERSATIL', 'Versátil')
    return tipos


def _plan_recomendado(miembros, budget_intent, empresa, planes_ofrecidos):
    """Plan que sugiere el motor entre los que se le muestran, o (None, '') si la intención
    es «todos». Solo compiten las reglas de esos planes: nunca se recomienda uno que no
    está en la lista ni uno de una aseguradora que el bróker no ofrece."""
    if budget_intent not in ('economico', 'equilibrio', 'alta_proteccion') or not planes_ofrecidos:
        return (None, '')
    para_motor = [{'age': m['edad'], 'gender': m['sexo'],
                   'relationship': m['parentesco'].lower()} for m in miembros]
    _, razon, regla = recomendar_plan(para_motor, budget_intent=budget_intent,
                                      empresa=empresa, planes=planes_ofrecidos)
    if regla is None:
        return (None, '')
    return (regla.plan_id, razon or '')


def _armar_planes(empresa, miembros, budget_intent):
    """Planes cotizables para el grupo, con el precio de cada miembro y el total."""
    tipos = _tipos_por_plan()
    tipo_buscado = _BUDGET_A_TIPO.get(budget_intent, (None, ''))[0]
    resultado = []

    for plan in (planes_de_empresa(empresa)
                 .select_related('aseguradora').prefetch_related('coberturas')):

        por_dental = {}
        for miembro in miembros:
            tarifas = TarifaAM.objects.filter(
                plan=plan, sexo=miembro['sexo'], status=True,
                edad_min__lte=miembro['edad'], edad_max__gt=miembro['edad'],
            ).select_related('plan_dental')
            if not tarifas:
                por_dental = {}
                break
            for tarifa in tarifas:
                por_dental.setdefault(tarifa.plan_dental_id, {
                    'plan_dental': tarifa.plan_dental, 'primas': {},
                })['primas'][miembro['idx']] = tarifa
        if not por_dental:
            continue

        opciones = []
        for datos in por_dental.values():
            if len(datos['primas']) != len(miembros):
                continue
            detalle = []
            total = Decimal('0')
            for miembro in miembros:
                tarifa = datos['primas'][miembro['idx']]
                total += tarifa.prima_mensual
                detalle.append({
                    'idx': miembro['idx'],
                    'etiqueta': miembro['parentesco_label'],
                    'edad': miembro['edad'],
                    'sexo_label': miembro.get('sexo_label', ''),
                    'prima_mensual': tarifa.prima_mensual,
                })
            opciones.append({
                'plan_dental_id': datos['plan_dental'].pk,
                'plan_dental_codigo': datos['plan_dental'].codigo,
                'plan_dental_nombre': datos['plan_dental'].nombre,
                'detalle_miembros': detalle,
                'total_mensual': total,
                'total_anual': total * 12,
            })
        if not opciones:
            continue
        opciones.sort(key=lambda o: o['total_mensual'])
        for opcion in opciones:
            opcion['extra_mensual'] = opcion['total_mensual'] - opciones[0]['total_mensual']

        agrupadas = coberturas_agrupadas(plan)
        tipo, tipo_label = tipos.get(plan.pk, ('VERSATIL', 'Versátil'))
        resultado.append({
            'plan_id': plan.pk,
            'plan': plan,
            'codigo': plan.codigo,
            'nombre': plan.nombre,
            'aseguradora': plan.aseguradora.nombre,
            'aseguradora_logo': plan.aseguradora.logo.url if plan.aseguradora.logo else '',
            'aseguradora_color': plan.aseguradora.color_primario or '#1E4263',
            'foto_url': plan.foto.url if plan.foto else '',
            'monto_cobertura': plan.monto_cobertura,
            'modalidad': plan.get_modalidad_display(),
            'tipo_cobertura': plan.get_tipo_cobertura_display(),
            'deducible_anual': plan.deducible_anual,
            'cobertura_geografica': plan.cobertura_geografica,
            'monto_muerte_accidental': plan.monto_muerte_accidental,
            'opciones_dental': opciones,
            'desde_mensual': opciones[0]['total_mensual'],
            'coberturas_destacadas': coberturas_destacadas(plan),
            'coberturas_agrupadas': agrupadas,
            'total_coberturas': sum(len(g['items']) for g in agrupadas),
            'tipo_plan': tipo,
            'tipo_plan_label': tipo_label,
        })

    recomendado_id, razon = _plan_recomendado(
        miembros, budget_intent, empresa, [p['plan_id'] for p in resultado])
    for p in resultado:
        p['es_recomendado'] = p['plan_id'] == recomendado_id
        p['mostrar_tipo'] = not p['es_recomendado'] or p['tipo_plan'] == tipo_buscado

    resultado.sort(key=lambda p: (not p['es_recomendado'], p['desde_mensual']))
    return resultado, recomendado_id, razon


def _miembros_del_token(datos):
    """Titular más dependientes, en la forma que usan las tarjetas."""
    sexo = (datos.get('sexo') or '').upper()[:1]
    miembros = [{
        'idx': 0,
        'parentesco': 'TITULAR',
        'edad': datos.get('edad') or calcular_edad(parse_fecha(datos.get('fecha_nacimiento'))),
        'sexo': sexo,
        'sexo_label': 'Masculino' if sexo == 'M' else 'Femenino',
        'nombres': datos.get('nombres', ''),
        'apellidos': datos.get('apellidos', ''),
    }]
    if (datos.get('tipo_grupo') or 'INDIVIDUAL').upper() != 'INDIVIDUAL':
        for numero, dep in enumerate(datos.get('dependientes') or [], start=1):
            dep_sexo = (dep.get('sexo') or 'M').upper()[:1]
            miembros.append({
                'idx': numero,
                'parentesco': (dep.get('parentesco') or 'OTRO').upper(),
                'edad': int(dep.get('edad') or 0),
                'sexo': dep_sexo,
                'sexo_label': 'Masculino' if dep_sexo == 'M' else 'Femenino',
                'nombres': dep.get('nombres', ''),
                'apellidos': dep.get('apellidos', ''),
            })
    for miembro, etiqueta in zip(miembros, etiquetar_parentescos([m['parentesco'] for m in miembros])):
        miembro['parentesco_label'] = etiqueta
    return miembros


def _frase_recomendacion(razon):
    """La razón del motor («control de costo con red mixta») como oración."""
    razon = (razon or '').strip().rstrip('.')
    return f'{razon[:1].upper()}{razon[1:]}.' if razon else ''


@empresa_requerida
def planes_view(request):
    data = {
        'titulo': 'Planes disponibles',
        'modulo': 'Cotizador',
        'ruta': request.path,
        'fecha': str(date.today()),
    }
    addData(request, data)

    if request.method == 'POST':
        body = leer_body(request)
        accion = (body.get('action') or '').strip().lower()
        try:
            if accion == 'cotizar':
                return _cotizar(request, body)
            return err_json(f'Acción no soportada: {accion or "(vacía)"}.')
        except Exception:
            logger.exception('cotizador AM — paso 2, acción %s', accion)
            return err_json('No se pudo procesar la solicitud.', status=500)

    token = request.GET.get('id') or ''
    cliente = leer_token(token)
    if not cliente:
        data['error'] = 'El enlace no es válido o ya venció. Vuelva a empezar la cotización.'
        return render(request, 'cotizador_am/publico/planes.html', data)

    nacimiento = parse_fecha(cliente.get('fecha_nacimiento'))
    if not nacimiento or (cliente.get('sexo') or '').upper()[:1] not in ('M', 'F'):
        data['error'] = 'Los datos del cliente están incompletos.'
        return render(request, 'cotizador_am/publico/planes.html', data)

    miembros = _miembros_del_token(cliente)
    budget = (cliente.get('budget_intent') or 'todos').lower()
    planes, recomendado_id, razon = _armar_planes(empresa_actual(request), miembros, budget)

    if not planes:
        data['error'] = (
            'No hay planes que cubran a todos los miembros del grupo con esas edades.'
            if len(miembros) > 1 else
            'No hay planes disponibles para esa edad y sexo.'
        )
        data['token'] = token
        return render(request, 'cotizador_am/publico/planes.html', data)

    tipo_grupo = (cliente.get('tipo_grupo') or 'INDIVIDUAL').upper()
    data.update({
        'cliente': cliente,
        'token': token,
        'miembros': miembros,
        'es_grupo': len(miembros) > 1,
        'tipo_grupo': tipo_grupo,
        'tipo_grupo_label': 'Titular + 1' if tipo_grupo == 'TITULAR_MAS_UNO' else 'Familia',
        'budget_intent': budget,
        'planes': planes,
        'total_planes': len(planes),
        'plan_recomendado_id': recomendado_id,
        'plan_recomendado': next((p for p in planes if p['es_recomendado']), None),
        'razon_recomendacion': razon,
        'razon_recomendacion_frase': _frase_recomendacion(razon),
    })

    # Ver los planes ya deja rastro. Antes la CotizacionAM nacía recién al elegir un
    # plan, asi que quien miraba y no cerraba no existía para nadie y «Cotizaciones
    # Pendientes» no se podia llenar sola. El borrador queda en BORRADOR, sin plan
    # elegido y sin correo; es UNO por sesion y token, asi que recargar no duplica.
    # Si falla, la pantalla tiene que seguir mostrando los planes igual.
    from cotizador_am.funciones_cotizador_am import draft_cotizacion_planes
    try:
        borrador = draft_cotizacion_planes(request, token, cliente)
        if borrador is not None:
            data['cotizacion_borrador_id'] = borrador.pk
    except Exception:
        logger.exception('cotizador AM — no se pudo dejar el borrador del paso 2')

    # El asistente acompaña TODO el flujo, no solo el paso 1: acá es donde el
    # cliente compara y donde más pregunta ("¿por qué este y no el otro?").
    # Viaja el mismo token de la página: el chat lo resuelve creando un draft en
    # BORRADOR con los planes que se están viendo (`_draft_cotizacion_planes`),
    # así el asistente habla de LO QUE EL CLIENTE TIENE EN PANTALLA.
    from ia.am.pantallas import PLANES, contexto_widget_am
    data.update(contexto_widget_am(request, token, PLANES))

    return render(request, 'cotizador_am/publico/planes.html', data)


def _descartar_borrador(request, token, empresa):
    """Archiva el borrador que dejo el paso 2 para este token.

    Sin esto, un cliente que mira y despues elige aparecia dos veces: una en
    Pendientes (el borrador) y otra en Listas (la definitiva). Se archiva en vez de
    borrarse, asi el historial no se pierde.
    """
    import hashlib

    from cotizador_am.models import CotizacionAM

    clave = 'cotam_draft_' + hashlib.md5((token or '').encode('utf-8')).hexdigest()
    pk = request.session.pop(clave, None)
    if not pk:
        return
    try:
        CotizacionAM.objects.filter(
            pk=pk, empresa=empresa, status=True, estado='BORRADOR').update(status=False)
    except Exception:
        logger.exception('cotizador AM — no se pudo archivar el borrador %s', pk)


def _cotizar(request, body):
    """Crea la cotización con el plan y la opción dental elegidos."""
    cliente = leer_token(body.get('token'))
    if not cliente:
        return err_json('El enlace no es válido o ya venció. Vuelva a empezar.')

    try:
        plan_id = int(body.get('plan_id'))
        plan_dental_id = int(body.get('plan_dental_id'))
    except (TypeError, ValueError):
        return err_json('Elija un plan y su opción dental.')

    if not PlanDentalAM.objects.filter(pk=plan_dental_id, status=True).exists():
        return err_json('La opción dental elegida ya no está disponible.')
    empresa = empresa_actual(request)
    if not planes_de_empresa(empresa).filter(pk=plan_id).exists():
        return err_json('El plan elegido no está disponible para este sitio.')

    seleccion = [{'plan_id': plan_id, 'plan_dental_id': plan_dental_id}]
    tipo_grupo = (cliente.get('tipo_grupo') or 'INDIVIDUAL').upper()

    miembros = None
    if tipo_grupo != 'INDIVIDUAL':
        miembros = [dict(dep, selecciones=list(seleccion))
                    for dep in (cliente.get('dependientes') or [])]

    # El borrador del paso 2 ya existe: se descarta para no dejar dos filas del mismo
    # cliente —la que miro y la que eligio— en el listado del asesor.
    _descartar_borrador(request, body.get('token'), empresa)

    cotizacion, error = crear_cotizacion_am(
        empresa=empresa,
        cliente_data=cliente,
        selecciones=seleccion,
        miembros=miembros,
        tipo_grupo=tipo_grupo,
        budget_intent=cliente.get('budget_intent') or 'desconocido',
        estado='ENVIADA',
        origen='web_seleccion',
        asesor=request.user if request.user.is_authenticated else None,
    )
    if error:
        return err_json(error)

    # El paso 3 es la misma pantalla que le llega por correo: ahi estan los PDFs y
    # el boton de emitir. Habia una segunda pantalla de resultado que solo resumia;
    # se elimino para no tener dos finales del mismo flujo.
    ok, token_resultado = firmar_datos({'pk': cotizacion.pk})
    if not ok:
        return err_json('La cotización se creó pero no se pudo firmar el enlace.', status=500)

    return ok_json({
        'cotizacion_id': cotizacion.pk,
        'numero': cotizacion.numero_cotizacion,
        'redirect_url': f'/cotizar/cotienviada/?id={token_resultado}',
    })
