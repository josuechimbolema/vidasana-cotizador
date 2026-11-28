# -*- coding: utf-8 -*-
"""Motor de cotización de asistencia médica."""
import json
import logging
from collections import OrderedDict
from datetime import date, datetime
from decimal import Decimal
from functools import wraps

from django.conf import settings
from django.db import transaction
from django.http import HttpResponseForbidden, JsonResponse
from django.utils import timezone

from core.custom_middleware import get_empresa_actual

from .models import (AseguradoCotizacionAM, AseguradoraEmpresaAM, CotizacionAM,
                     CotizacionPlanAM, PlanAM, PlanDentalAM, ReglaRecomendacionAM, TarifaAM)

logger = logging.getLogger(__name__)

DEV_AVISO_EMAIL = (getattr(settings, 'ALERTAS_NOTIFY_EMAILS', None) or [''])[0]


class ErrorCotizacion(Exception):
    """Aborta la construcción de una cotización con un motivo legible."""


def calcular_edad(fnac):
    """Edad en años cumplidos a partir de una fecha de nacimiento."""
    if not fnac:
        return 0
    hoy = date.today()
    edad = hoy.year - fnac.year - ((hoy.month, hoy.day) < (fnac.month, fnac.day))
    return max(edad, 0)


def parse_fecha(s):
    """Parsea YYYY-MM-DD, DD/MM/YYYY o DD-MM-YYYY. Devuelve `date` o None."""
    if not s:
        return None
    if isinstance(s, date):
        return s
    for formato in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y'):
        try:
            return datetime.strptime(s, formato).date()
        except ValueError:
            pass
    return None


def _sintetizar_fnac(edad):
    """Fecha de nacimiento sintética (1 de enero) para un dependiente que solo aportó edad."""
    try:
        edad_int = max(0, int(edad))
    except (TypeError, ValueError):
        edad_int = 0
    return date(date.today().year - edad_int, 1, 1)


def _autonombre_dependiente(parentesco, indice):
    """Nombre legible para un dependiente del que no se cargó el nombre real."""
    etiquetas = {
        'CONYUGE': 'Cónyuge',
        'HIJO': 'Hijo/a',
        'PADRE': 'Padre',
        'MADRE': 'Madre',
        'OTRO': 'Acompañante',
    }
    p = (parentesco or '').upper()
    base = etiquetas.get(p, 'Acompañante')
    if p == 'OTRO' or indice > 1:
        return f'{base} {indice}'
    return base


def planes_de_empresa(empresa):
    """Planes que esta empresa bróker puede cotizar."""
    qs = PlanAM.objects.filter(status=True, aseguradora__status=True)
    if empresa is None:
        return qs
    habilitadas = list(
        AseguradoraEmpresaAM.objects
        .filter(empresa=empresa, habilitada=True, status=True)
        .values_list('aseguradora_id', flat=True)
    )
    return qs.filter(aseguradora_id__in=habilitadas) if habilitadas else qs


def buscar_tarifa(plan, plan_dental, sexo, edad):
    """TarifaAM cuyo rango [edad_min, edad_max) contiene la edad."""
    return TarifaAM.objects.filter(
        plan=plan, plan_dental=plan_dental, sexo=sexo,
        edad_min__lte=edad, edad_max__gt=edad, status=True,
    ).first()


def _plan_dental_por_defecto(aseguradora):
    return PlanDentalAM.objects.filter(
        aseguradora=aseguradora, status=True,
    ).order_by('codigo').first()


def _selecciones_todos_los_planes(empresa, sexo, edad):
    """Todos los planes de la empresa que tengan tarifa para ese sexo y edad."""
    selecciones = []
    for plan in planes_de_empresa(empresa).select_related('aseguradora'):
        hay_tarifa = TarifaAM.objects.filter(
            plan=plan, sexo=sexo, edad_min__lte=edad, edad_max__gt=edad, status=True,
        ).exists()
        if not hay_tarifa:
            continue
        dental = _plan_dental_por_defecto(plan.aseguradora)
        if not dental:
            continue
        selecciones.append({'plan_id': plan.pk, 'plan_dental_id': dental.pk})
    return selecciones


def riesgo_por_edad(edad_maxima):
    """bajo / medio / alto, según la edad máxima del grupo."""
    if edad_maxima <= 35:
        return 'bajo'
    if 36 <= edad_maxima <= 50:
        return 'medio'
    return 'alto'


def tipo_familia(cantidad_miembros):
    if cantidad_miembros <= 1:
        return 'individual'
    if cantidad_miembros == 2:
        return 'titular_mas_uno'
    return 'familia'


_BUDGET_SINONIMOS = {
    'economico': 'economico', 'economy': 'economico', 'barato': 'economico',
    'low': 'economico', 'low_cost': 'economico', 'minimo': 'economico',
    'equilibrio': 'equilibrio', 'equilibrado': 'equilibrio', 'medio': 'equilibrio',
    'medium': 'equilibrio', 'balanced': 'equilibrio', 'balance': 'equilibrio',
    'alta_proteccion': 'alta_proteccion', 'mayor_proteccion': 'alta_proteccion',
    'maxima_proteccion': 'alta_proteccion', 'alta': 'alta_proteccion',
    'high': 'alta_proteccion', 'premium': 'alta_proteccion', 'top': 'alta_proteccion',
    'todos': 'todos', 'all': 'todos', 'todo': 'todos', 'completo': 'todos',
    'mostrar_todos': 'todos', 'show_all': 'todos',
    'desconocido': 'desconocido', '': 'desconocido', None: 'desconocido',
}

_NETWORK_SINONIMOS = {
    'red_cerrada_ok': 'red_cerrada_ok', 'cerrada': 'red_cerrada_ok',
    'closed': 'red_cerrada_ok', 'red_cerrada': 'red_cerrada_ok',
    'quiere_red_abierta': 'quiere_red_abierta', 'abierta': 'quiere_red_abierta',
    'open': 'quiere_red_abierta', 'red_abierta': 'quiere_red_abierta',
    'desconocido': 'desconocido', '': 'desconocido', None: 'desconocido',
}


def _normalizar(valor, tabla):
    clave = (str(valor).strip().lower().replace(' ', '_').replace('-', '_')) if valor is not None else None
    return tabla.get(clave, 'desconocido')


def normalizar_budget(valor):
    return _normalizar(valor, _BUDGET_SINONIMOS)


def normalizar_network(valor):
    return _normalizar(valor, _NETWORK_SINONIMOS)


def recomendar_plan(miembros, budget_intent='desconocido',
                    network_preference='desconocido', wants_max_protection=False,
                    empresa=None, planes=None):
    """Aplica las reglas de `ReglaRecomendacionAM` y devuelve (codigo, razon, regla).

    Con varias aseguradoras, las reglas de todas viven en una sola tabla. `empresa` deja
    en juego solo las de los planes que ese bróker tiene habilitados, y `planes` (ids)
    acota todavía más, a los que de verdad se le muestran al cliente (por ejemplo, los
    que tienen tarifa para las edades del grupo). Si la regla que habría ganado apunta a
    un plan fuera de ese conjunto, el motor sigue con la siguiente en vez de fallar.
    Quien llama usa `regla.plan`, no el código: dos aseguradoras pueden repetir códigos.
    `empresa` va explícito: fuera de un request no hay de dónde deducirla.
    """
    budget_intent = normalizar_budget(budget_intent)
    network_preference = normalizar_network(network_preference)
    if budget_intent == 'alta_proteccion':
        wants_max_protection = True
    if budget_intent == 'todos':
        budget_intent = 'desconocido'

    miembros = miembros or []
    edades = [int(m.get('age') or 0) for m in miembros]
    riesgo = riesgo_por_edad(max(edades)) if edades else ''
    familia = tipo_familia(len(miembros))

    qs = (ReglaRecomendacionAM.objects
          .filter(status=True, plan__status=True, plan__aseguradora__status=True)
          .select_related('plan', 'plan__aseguradora'))
    if empresa is not None:
        qs = qs.filter(plan__in=planes_de_empresa(empresa))
    if planes is not None:
        qs = qs.filter(plan_id__in=list(planes))
    reglas = list(qs.order_by('prioridad', 'pk'))

    def matchea(regla):
        if regla.riesgo and regla.riesgo != riesgo:
            return False
        if regla.fam and regla.fam != familia:
            return False
        if regla.budget_intent and regla.budget_intent != budget_intent:
            return False
        if regla.network_preference and regla.network_preference != network_preference:
            return False
        if regla.wants_max_protection is not None and \
                regla.wants_max_protection != bool(wants_max_protection):
            return False
        return True

    for r in reglas:
        if not r.es_default and matchea(r):
            return (r.plan.codigo, r.razon, r)

    for r in reglas:
        if r.es_default:
            return (r.plan.codigo, r.razon, r)

    return (None, 'No hay reglas de recomendación activas.', None)


def normalizar_miembros(miembros, edad_titular, sexo_titular):
    """Lleva la lista de miembros a su forma canónica e inserta al titular si falta."""
    miembros = miembros or []
    canon = []
    contador = {}
    hay_titular = False

    for m in miembros:
        parentesco = str(m.get('parentesco') or '').upper().strip() or 'OTRO'
        if parentesco == 'TITULAR':
            hay_titular = True
        edad = m.get('edad')
        sexo = (m.get('sexo') or '').upper()[:1]
        if not edad and edad != 0:
            edad = edad_titular if parentesco == 'TITULAR' else 0
        if sexo not in ('M', 'F'):
            sexo = sexo_titular if parentesco == 'TITULAR' else 'M'
        contador[parentesco] = contador.get(parentesco, 0) + 1
        canon.append({
            'parentesco': parentesco,
            'edad': int(edad or 0),
            'sexo': sexo,
            'selecciones': m.get('selecciones') or [],
            'indice_parentesco': contador[parentesco],
            'cedula': str(m.get('cedula') or '').strip(),
            'nombres': str(m.get('nombres') or '').strip(),
            'apellidos': str(m.get('apellidos') or '').strip(),
        })

    # Validaciones del grupo familiar
    if contador.get('CONYUGE', 0) > 1:
        raise ErrorCotizacion('Solo se puede registrar un cónyuge por cotización.')
    for m in canon:
        if m['parentesco'] == 'CONYUGE' and 0 < m['edad'] < 18:
            raise ErrorCotizacion('El cónyuge debe ser mayor de edad (18 años o más).')

    if not hay_titular:
        canon.insert(0, {
            'parentesco': 'TITULAR', 'edad': int(edad_titular or 0), 'sexo': sexo_titular,
            'selecciones': [], 'indice_parentesco': 1,
            'cedula': '', 'nombres': '', 'apellidos': '',
        })
    return canon


def upsert_cliente(empresa, datos):
    """Cliente titular como `Cliente`, buscado por documento.

    Quien cotiza NO es un `Usuario` del sistema: no tiene login ni módulos. El
    cliente es global (una persona, una fila) y de qué bróker entró lo sella
    `tenant_origen` al crearlo. Los datos que llegan solo COMPLETAN los vacíos,
    nunca pisan lo ya cargado: el formulario público manda menos campos que el
    back-office.
    """
    from cotizador_am.models import Cliente

    documento = (datos.get('cedula') or '').strip()
    if not documento:
        return None

    cliente = Cliente.objects.filter(documento=documento, status=True).first()
    if cliente is None:
        cliente = Cliente(
            documento=documento,
            tipo_documento='C' if len(documento) <= 10 else 'R',
        )
        # Fuera de un request (comandos, crons) `ModeloBase` no puede sellar el
        # origen solo: se lo pasamos explícito.
        if empresa is not None and getattr(empresa, 'pk', None):
            cliente.tenant_origen_id = empresa.pk

    for campo, valor in (('nombres', datos.get('nombres')),
                         ('apellidos', datos.get('apellidos')),
                         ('email', datos.get('email')),
                         ('telefono', datos.get('telefono')),
                         ('direccion', datos.get('direccion'))):
        valor = str(valor or '').strip()
        if valor and not str(getattr(cliente, campo) or '').strip():
            setattr(cliente, campo, valor)

    if not cliente.fecha_nacimiento and datos.get('fecha_nacimiento'):
        cliente.fecha_nacimiento = parse_fecha(datos['fecha_nacimiento'])

    sexo = str(datos.get('sexo') or '').upper()[:1]
    if not cliente.sexo and sexo in ('M', 'F'):
        cliente.sexo = sexo

    cliente.save()
    return cliente


def _construir_cotizacion(empresa, cliente_data, selecciones, miembros, members,
                          budget_intent, network_preference, wants_max_protection,
                          observaciones, estado, asesor, origen, tipo_grupo):
    """Construye la cotización o lanza `ErrorCotizacion`. Usar `crear_cotizacion_am`."""
    if empresa is None:
        raise ErrorCotizacion('No se resolvió la empresa para la cotización.')

    obligatorios = ('cedula', 'nombres', 'apellidos', 'fecha_nacimiento', 'sexo')
    faltan = [c for c in obligatorios if not str(cliente_data.get(c) or '').strip()]
    if faltan:
        raise ErrorCotizacion('Faltan datos del cliente: %s' % ', '.join(faltan))

    fnac = cliente_data.get('fecha_nacimiento')
    if isinstance(fnac, str):
        fnac = parse_fecha(fnac)
    if not fnac:
        raise ErrorCotizacion('La fecha de nacimiento no es válida.')

    sexo = str(cliente_data.get('sexo') or '').upper()[:1]
    if sexo not in ('M', 'F'):
        raise ErrorCotizacion('El sexo debe ser M o F.')

    edad = calcular_edad(fnac)
    budget = normalizar_budget(budget_intent)
    regla_aplicada = None
    razon_recomendacion = ''

    if miembros:
        canon = normalizar_miembros(miembros, edad, sexo)
        if selecciones and not any(m['selecciones'] for m in canon):
            for m in canon:
                if m['parentesco'] == 'TITULAR':
                    m['selecciones'] = list(selecciones)
                    break
    else:
        canon = [{
            'parentesco': 'TITULAR', 'edad': edad, 'sexo': sexo,
            'selecciones': list(selecciones or []), 'indice_parentesco': 1,
            'cedula': '', 'nombres': '', 'apellidos': '',
        }]

    titular = next(m for m in canon if m['parentesco'] == 'TITULAR')

    if not titular['selecciones']:
        if budget == 'todos':
            titular['selecciones'] = _selecciones_todos_los_planes(empresa, sexo, edad)
            if not titular['selecciones']:
                raise ErrorCotizacion(f'No hay planes con tarifa para edad {edad} y sexo {sexo}.')
        else:
            para_motor = members or [{'age': edad, 'gender': sexo, 'relationship': 'titular'}]
            codigo, razon, regla = recomendar_plan(
                miembros=para_motor, budget_intent=budget_intent,
                network_preference=network_preference,
                wants_max_protection=wants_max_protection,
                empresa=empresa,
            )
            regla_aplicada = regla
            razon_recomendacion = razon or ''
            if regla is None:
                raise ErrorCotizacion(razon or 'No hay reglas de recomendación para los planes de este bróker.')
            plan = regla.plan
            dental = _plan_dental_por_defecto(plan.aseguradora)
            if not dental:
                raise ErrorCotizacion(f'No hay plan dental para {plan.aseguradora.nombre}.')
            titular['selecciones'] = [{'plan_id': plan.pk, 'plan_dental_id': dental.pk}]

    for m in canon:
        if m['parentesco'] == 'TITULAR' or m['selecciones']:
            continue
        if budget == 'todos':
            m['selecciones'] = _selecciones_todos_los_planes(empresa, m['sexo'], m['edad'])
            if not m['selecciones']:
                raise ErrorCotizacion(f"No hay planes con tarifa para {m['parentesco']} "
                                      f"(edad {m['edad']}, sexo {m['sexo']}).")
        elif titular['selecciones']:
            m['selecciones'] = list(titular['selecciones'])
        else:
            raise ErrorCotizacion(f"Falta la selección de plan para {m['parentesco']}.")

    dependientes = [m for m in canon if m['parentesco'] != 'TITULAR']
    if not tipo_grupo:
        if not dependientes:
            tipo_grupo = 'INDIVIDUAL'
        elif len(dependientes) == 1:
            tipo_grupo = 'TITULAR_MAS_UNO'
        else:
            tipo_grupo = 'FAMILIA'

    cliente = upsert_cliente(empresa, {**cliente_data, 'fecha_nacimiento': fnac})

    cotizacion = CotizacionAM.objects.create(
        empresa=empresa,
        cliente=cliente,
        asesor=asesor,
        estado=estado,
        observaciones=observaciones,
        tipo_grupo=tipo_grupo,
        origen=origen or '',
        regla_aplicada=regla_aplicada,
        razon_recomendacion=razon_recomendacion,
    )
    cotizacion.numero_cotizacion = f'AM-{cotizacion.pk:06d}'
    cotizacion.save(update_fields=['numero_cotizacion'])

    ordenados = ([m for m in canon if m['parentesco'] == 'TITULAR']
                 + [m for m in canon if m['parentesco'] != 'TITULAR'])

    asegurados = []
    for indice, m in enumerate(ordenados, start=1):
        if m['parentesco'] == 'TITULAR':
            nombres = str(cliente_data['nombres']).strip()
            apellidos = str(cliente_data['apellidos']).strip()
            cedula = str(cliente_data['cedula']).strip()
            nacimiento = fnac
        else:
            cedula = m.get('cedula') or ''
            nombres = m.get('nombres') or _autonombre_dependiente(m['parentesco'],
                                                                  m['indice_parentesco'])
            apellidos = m.get('apellidos') or ''
            nacimiento = _sintetizar_fnac(m['edad'])

        asegurados.append((m, AseguradoCotizacionAM.objects.create(
            cotizacion=cotizacion,
            parentesco=m['parentesco'],
            indice_miembro=indice,
            nombres=nombres, apellidos=apellidos, cedula=cedula,
            fecha_nacimiento=nacimiento, sexo=m['sexo'], edad_calculada=m['edad'],
        )))

    ahora = timezone.now()
    for m, asegurado in asegurados:
        unica = len(m['selecciones']) == 1
        for seleccion in m['selecciones']:
            try:
                plan = PlanAM.objects.select_related('aseguradora').get(
                    pk=int(seleccion['plan_id']), status=True)
                dental = PlanDentalAM.objects.get(
                    pk=int(seleccion['plan_dental_id']), status=True)
            except (PlanAM.DoesNotExist, PlanDentalAM.DoesNotExist,
                    ValueError, TypeError, KeyError):
                raise ErrorCotizacion(f"Plan o plan dental inválido para {m['parentesco']}.")

            tarifa = buscar_tarifa(plan, dental, m['sexo'], m['edad'])
            if not tarifa:
                raise ErrorCotizacion(f"No hay tarifa para {plan.nombre} "
                                      f"(edad {m['edad']}, sexo {m['sexo']}, {m['parentesco']}).")

            CotizacionPlanAM.objects.create(
                cotizacion=cotizacion,
                asegurado=asegurado,
                aseguradora=plan.aseguradora,
                plan=plan,
                plan_dental=dental,
                tarifa=tarifa,
                prima_mensual=tarifa.prima_mensual,
                prima_anual=tarifa.prima_mensual * 12,
                seleccionado=unica,
                fecha_seleccion=ahora if unica else None,
            )

    return cotizacion


def crear_cotizacion_am(empresa, cliente_data, selecciones=None, miembros=None,
                        members=None, budget_intent='desconocido',
                        network_preference='desconocido', wants_max_protection=False,
                        observaciones='', estado='BORRADOR', asesor=None,
                        origen='', tipo_grupo=''):
    """Punto único de creación de una cotización de asistencia médica."""
    try:
        with transaction.atomic():
            cotizacion = _construir_cotizacion(
                empresa, cliente_data, selecciones, miembros, members, budget_intent,
                network_preference, wants_max_protection, observaciones, estado,
                asesor, origen, tipo_grupo,
            )
        return (cotizacion, None)
    except ErrorCotizacion as e:
        return (None, str(e))


def ok_json(data=None, **extra):
    """JsonResponse({'ok': True, 'data': data, **extra})"""
    out = {'ok': True}
    if data is not None:
        out['data'] = data
    out.update(extra)
    return JsonResponse(out)


def err_json(msg, status=400, **extra):
    """JsonResponse({'ok': False, 'error': msg, **extra}, status=status)"""
    return JsonResponse({'ok': False, 'error': msg, **extra}, status=status)


def read_body(request):
    if request.content_type and 'application/json' in request.content_type:
        try:
            return json.loads((request.body or b'{}').decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            return {}
    return {k: request.POST.get(k) for k in request.POST.keys()}


def administrador_de_empresa(empresa):
    """Usuario dueño de la empresa, o None."""
    if empresa is None:
        return None
    return getattr(empresa, 'usuario', None)


VIGENCIA_COTIZACION_DIAS = 30


def _info_asesor_de_empresa(empresa, asesor=None):
    """Contacto que firma el PDF y el correo, o None si no hay nada que publicar.

    Primero el asesor de la cotización; si no tiene un correo o un teléfono publicables,
    el nombre y el contacto del bróker (`ia.asesor.datos_asesor`). Un correo de dominio interno no se
    publica y, sin correo ni teléfono, no hay a quién escribirle: la caja no sale.
    """
    from ia.asesor import _correo_publicable, datos_asesor

    info = datos_asesor(empresa)
    nombre = info['asesor']
    correo, telefono = info['correo'], info['telefono']
    if asesor is not None:
        correo_asesor = _correo_publicable(getattr(asesor, 'email', ''))
        telefono_asesor = (getattr(asesor, 'telefono', '') or '').strip()
        if correo_asesor or telefono_asesor:
            nombre = (asesor.get_full_name() or asesor.username or '').strip() or nombre
            correo, telefono = correo_asesor, telefono_asesor
    if not (correo or telefono):
        return None
    whatsapp = telefono.lstrip('0')
    if telefono and not telefono.startswith('+') and len(whatsapp) >= 9:
        whatsapp = '593' + whatsapp
    return {'nombre': nombre or info['empresa'], 'empresa': info['empresa'],
            'email': correo, 'telefono': telefono, 'whatsapp': whatsapp}


def _ruta_imagen(campo):
    """`file://` del archivo de una imagen para WeasyPrint, o '' si no hay archivo."""
    import os
    from pathlib import Path
    try:
        if campo and campo.name and os.path.exists(campo.path):
            return Path(campo.path).as_uri()
    except (ValueError, NotImplementedError, OSError):
        pass
    return ''


def _datos_plan(plan):
    """Los datos del plan en el orden del glosario, listos para mostrar."""
    from .funciones_presentacion import deducible, dinero

    modalidad = plan.get_modalidad_display()
    if plan.nivel_referencia:
        modalidad = f'{modalidad} · Red {plan.nivel_referencia}'
    datos = [
        {'etiqueta': 'Suma asegurada', 'valor': dinero(plan.monto_cobertura, 0)},
        {'etiqueta': 'Deducible anual por persona', 'valor': deducible(plan.deducible_anual)},
        {'etiqueta': 'Modalidad y red', 'valor': modalidad},
        {'etiqueta': 'Tipo de cobertura', 'valor': plan.get_tipo_cobertura_display()},
        {'etiqueta': 'Ámbito', 'valor': plan.cobertura_geografica},
    ]
    if plan.monto_muerte_accidental:
        datos.append({'etiqueta': 'Muerte accidental (solo titular)',
                      'valor': dinero(plan.monto_muerte_accidental, 0)})
    return datos


def _ficha_comparativa(plan):
    """Lo que se compara entre planes: maternidad y hospitalización, del cuadro de cobertura."""
    from .funciones_presentacion import coberturas_agrupadas

    grupos = {g['clave']: g['items'] for g in coberturas_agrupadas(plan)}

    def primero(clave):
        return next((i['valor'] for i in grupos.get(clave, []) if not i['no_aplica']), 'No aplica')

    hospitalaria = grupos.get('HOSPITALARIA', [])
    cerrada = next((i for i in hospitalaria if 'red cerrada' in i['nombre'].lower()), None)
    abierta = next((i for i in hospitalaria if 'red abierta' in i['nombre'].lower()), None)
    if cerrada and not cerrada['no_aplica']:
        partes = [f"{cerrada['valor']} en red cerrada"]
        if abierta and not abierta['no_aplica']:
            partes.append(f"{abierta['valor']} en red abierta")
        hospitalizacion = ' · '.join(partes)
    else:
        hospitalizacion = primero('HOSPITALARIA')
    modalidad = plan.get_modalidad_display()
    return {
        'suma_asegurada': plan.monto_cobertura,
        'deducible': plan.deducible_anual,
        'modalidad': modalidad,
        'red': plan.nivel_referencia or '—',
        'maternidad': primero('MATERNIDAD'),
        'hospitalizacion': hospitalizacion,
    }


def _procedimientos_dentales(plan_dental):
    """Copagos del plan dental agrupados por su categoría, en el orden del catálogo."""
    if plan_dental is None:
        return []
    filas = sorted((p for p in plan_dental.procedimientos.all() if p.status),
                   key=lambda p: (p.orden, p.pk))
    grupos = OrderedDict()
    for p in filas:
        grupos.setdefault((p.categoria or '').strip(), []).append(p)
    return [{'titulo': titulo, 'items': items} for titulo, items in grupos.items()]


def _contexto_documento(cotizacion):
    """Lo que comparten el PDF del grupo, el PDF por plan y el correo.

    `modo` dice qué se le muestra a la persona:
    - `plan_comun`: todo el grupo eligió el mismo producto (o es individual y eligió).
    - `mixto`: hay planes elegidos, pero distintos entre las personas.
    - `opciones`: nadie eligió todavía; se muestran las opciones por producto.
    `total_mensual` es el único total: lo elegido o, en `opciones`, el «desde».
    """
    from datetime import timedelta

    from django.db.models import prefetch_related_objects

    from .funciones_presentacion import desde_mensual, miembros_ordenados, opciones_por_producto

    prefetch_related_objects(
        [cotizacion],
        'asegurados__planes_cotizados',
        'planes_cotizados__aseguradora',
        'planes_cotizados__plan__coberturas',
        'planes_cotizados__plan_dental__procedimientos',
    )
    miembros = miembros_ordenados(cotizacion)
    n_personas = len(miembros)
    es_grupo = n_personas > 1
    titular = next((a for a in miembros if a.parentesco == 'TITULAR'),
                   miembros[0] if miembros else None)
    opciones = opciones_por_producto(cotizacion)
    for op in opciones:
        op['ficha'] = _ficha_comparativa(op['plan'])

    elegidos = []
    for a in miembros:
        cp = next((p for p in a.planes_cotizados.all() if p.seleccionado and p.status), None)
        if cp is not None:
            elegidos.append({'asegurado': a, 'etiqueta': a.etiqueta, 'nombre_real': a.nombre_real,
                             'plan_cotizado': cp, 'prima_mensual': cp.prima_mensual or Decimal('0')})

    comun = cotizacion.plan_grupo_comun()
    personas = []
    productos_elegidos = []
    if comun is not None:
        modo = 'plan_comun'
        personas = cotizacion.personas_plan_grupo()
        total_mensual = sum((p['prima_mensual'] or Decimal('0') for p in personas), Decimal('0'))
    elif elegidos:
        modo = 'mixto'
        total_mensual = sum((e['prima_mensual'] for e in elegidos), Decimal('0'))
        vistos = OrderedDict()
        for e in elegidos:
            cp = e['plan_cotizado']
            producto = vistos.setdefault((cp.plan_id, cp.plan_dental_id), {
                'plan': cp.plan, 'aseguradora': cp.aseguradora, 'plan_dental': cp.plan_dental,
                'ficha': _ficha_comparativa(cp.plan), 'personas': [],
            })
            producto['personas'].append(e)
        productos_elegidos = list(vistos.values())
    else:
        modo = 'opciones'
        total_mensual = desde_mensual(cotizacion, opciones)

    if modo == 'opciones':
        etiqueta_total = 'Desde'
    elif es_grupo:
        etiqueta_total = f'Total mensual del grupo · {n_personas} personas'
    else:
        etiqueta_total = 'Total mensual'

    plan = comun.plan if comun is not None else None
    plan_dental = comun.plan_dental if comun is not None else None
    fecha = cotizacion.fecha_cotizacion or date.today()
    empresa = getattr(cotizacion, 'empresa', None) or get_empresa_actual()
    return {
        'cotizacion': cotizacion,
        'titular': titular,
        'miembros': miembros,
        'n_personas': n_personas,
        'es_grupo': es_grupo,
        'modo': modo,
        'total_mensual': total_mensual,
        'total_anual': total_mensual * 12,
        'etiqueta_total': etiqueta_total,
        'opciones': opciones,
        'n_opciones': len(opciones),
        'hay_opcion_completa': any(o['completa'] for o in opciones),
        'elegidos': elegidos,
        'productos_elegidos': productos_elegidos,
        'plan_comun_cp': comun,
        'personas': personas,
        'plan': plan,
        'plan_dental': plan_dental,
        'aseguradora': comun.aseguradora if comun is not None else None,
        'datos_plan': _datos_plan(plan) if plan else [],
        'fecha_cotizacion': fecha,
        'valida_hasta': fecha + timedelta(days=VIGENCIA_COTIZACION_DIAS),
        'vigencia_dias': VIGENCIA_COTIZACION_DIAS,
        'asesor_info': _info_asesor_de_empresa(empresa, getattr(cotizacion, 'asesor', None)),
    }


def generar_pdf_bytes(request, cotizacion):
    """PDF del grupo: un documento por `CotizacionAM`.

    Con un plan para todos, el detalle completo de ese plan y la prima de cada persona;
    con planes distintos, lo que eligió cada persona y la comparación de esos planes; sin
    elegir, una tarjeta por opción (plan + dental) con el total del grupo y una tabla
    comparativa. El cuadro de cada plan va en su PDF por plan.
    """
    from core.weasyprint import WeasyPrintPdf

    from .funciones_presentacion import coberturas_agrupadas

    contexto = _contexto_documento(cotizacion)
    if contexto['plan'] is not None:
        contexto['coberturas'] = coberturas_agrupadas(contexto['plan'], contexto['plan_dental'])
        contexto['dental_grupos'] = _procedimientos_dentales(contexto['plan_dental'])

    pdf_generator = WeasyPrintPdf(
        base_url=request.build_absolute_uri('/'),
        template_name='cotizador_am/pdf.html',
        context=contexto,
        filename=f'{cotizacion.numero_cotizacion}.pdf',
        stylesheets=[],
        attachment=False,
    )
    return pdf_generator.rendered_content


def generar_pdf_plan_bytes(request, cotizacion_plan):
    """PDF de UN plan cotizado: datos, cuadro de coberturas, dental y asesor.

    Si el mismo producto cubre a más de una persona del grupo, trae la prima de cada una
    y el total de ese producto, para que el documento sirva solo.
    """
    from core.weasyprint import WeasyPrintPdf

    from .funciones_presentacion import coberturas_agrupadas

    cp = cotizacion_plan
    cotizacion = cp.cotizacion
    contexto = _contexto_documento(cotizacion)
    asegurado = next((a for a in contexto['miembros'] if a.pk == cp.asegurado_id), cp.asegurado)
    opcion = next((o for o in contexto['opciones']
                   if o['plan_cotizado'].plan_id == cp.plan_id
                   and o['plan_cotizado'].plan_dental_id == cp.plan_dental_id), None)
    personas_producto = opcion['personas'] if opcion and len(opcion['personas']) > 1 else []
    total_producto = opcion['total_mensual'] if personas_producto else cp.prima_mensual
    if personas_producto and opcion['completa']:
        etiqueta_total_producto = f'Total mensual del grupo · {len(personas_producto)} personas'
    elif personas_producto:
        etiqueta_total_producto = (f'Total mensual · {len(personas_producto)} de '
                                   f'{contexto["n_personas"]} personas')
    else:
        etiqueta_total_producto = 'Total mensual'

    contexto.update({
        'cotizacion_plan': cp,
        'asegurado': asegurado,
        'plan': cp.plan,
        'plan_dental': cp.plan_dental,
        'aseguradora': cp.aseguradora,
        'datos_plan': _datos_plan(cp.plan),
        'coberturas': coberturas_agrupadas(cp.plan, cp.plan_dental),
        'dental_grupos': _procedimientos_dentales(cp.plan_dental),
        'personas_producto': personas_producto,
        'total_producto': total_producto,
        'total_producto_anual': (total_producto or Decimal('0')) * 12,
        'etiqueta_total_producto': etiqueta_total_producto,
        'foto_plan': _ruta_imagen(cp.plan.foto),
        'logo_aseguradora': _ruta_imagen(cp.aseguradora.logo),
    })

    pdf_generator = WeasyPrintPdf(
        base_url=request.build_absolute_uri('/'),
        template_name='cotizador_am/pdf_plan.html',
        context=contexto,
        filename=f'{cotizacion.numero_cotizacion}-{cp.plan.codigo}.pdf',
        stylesheets=[],
        attachment=False,
    )
    return pdf_generator.rendered_content


def _parse_emails(valor):
    """Convierte 'a@x.com, b@y.com; c@z.com' → ['a@x.com','b@y.com','c@z.com']."""
    import re
    if not valor:
        return []
    partes = re.split(r'[,;\s]+', str(valor))
    return [p.strip().lower() for p in partes if p.strip()]


def enviar_correo_cotizacion(request, cotizacion, cliente_email=None,
                             subject_override=None, html_template=None,
                             contexto_extra=None, correos_copia_extra=None):
    """Envía correo HTML con el resumen de la cotización (1 grupo) + PDF adjunto.

    `cotizacion`: instancia de CotizacionAM ya creada (con asegurados +
    planes_cotizados).
    `cliente_email`: si no se pasa, se intenta sacar de `cotizacion.cliente.email`.
    `subject_override`: si se pasa, reemplaza el asunto calculado (p.ej. cross-sell).
    `html_template`: plantilla alterna (por defecto 'cotizador_am/email/cotizacion.html').
    `contexto_extra`: dict que se mezcla en `datos` (flags para la plantilla).
    """
    from core.email_config import send_html_mail
    from core.funciones import get_encrypt

    if cotizacion is None:
        return False

    titular = cotizacion.titular
    if not titular:
        return False

    email = (cliente_email or '').strip().lower()
    if not email and cotizacion.cliente:
        email = (cotizacion.cliente.email or '').strip().lower()
    if not email:
        logger.info('cotimedica enviar_correo: sin email destinatario, se omite envío')
        return False
    from django.conf import settings
    if not (getattr(settings, 'EMAIL_HOST_PASSWORD', '') or '').strip():
        # Sin credencial SMTP el proveedor rechaza el envio: se corta antes de pagar
        # el PDF, y el log dice por que no salio.
        logger.warning('cotimedica enviar_correo: EMAIL_HOST_PASSWORD vacio en '
                       'credenciales.json, no se envia la cotizacion %s', cotizacion.pk)
        return False

    # Enlace al resultado — token con el pk de la cotización.
    ok_enc, token = get_encrypt({'pk': cotizacion.pk})
    base = ''
    try:
        base = request.build_absolute_uri('/')[:-1]
    except Exception:
        base = ''
    enlace = f'{base}/cotizar/cotienviada/?id={token}' if ok_enc else ''

    # PDF único del grupo — generado al vuelo (no se persiste).
    adjuntos = []
    try:
        pdf_bytes = generar_pdf_bytes(request, cotizacion)
        adjuntos.append({
            'filename': f'{cotizacion.numero_cotizacion}.pdf',
            'content':  pdf_bytes,
            'mimetype': 'application/pdf',
        })
    except Exception:
        logger.exception('cotimedica enviar_correo: no se pudo generar PDF %s', cotizacion.pk)

    cliente_nombre = f'{titular.nombres} {titular.apellidos}'.upper().strip()
    tipo_grupo = cotizacion.tipo_grupo or 'INDIVIDUAL'

    if subject_override:
        subject = subject_override
    elif tipo_grupo == 'FAMILIA':
        subject = f'🩺 Cotización familiar · {cliente_nombre}'
    elif tipo_grupo == 'TITULAR_MAS_UNO':
        subject = f'🩺 Cotización titular + 1 · {cliente_nombre}'
    else:
        subject = f'🩺 Su cotización de asistencia médica · {cliente_nombre}'

    # Mismo contexto que el PDF: mismo modo, mismo total, mismas etiquetas.
    datos = _contexto_documento(cotizacion)
    datos.update({
        'asegurado':        titular,
        'cliente_nombre':   cliente_nombre,
        'enlace_resultado': enlace,
        'pdf_adjunto':      bool(adjuntos),
    })
    if contexto_extra:
        datos.update(contexto_extra)

    destinatarios = [email]
    owner = administrador_de_empresa(get_empresa_actual())
    copias = []
    if owner and owner.email:
        copias.append(owner.email.strip().lower())
    copias.extend(_parse_emails(correos_copia_extra if isinstance(correos_copia_extra, str)
                                else ' '.join(correos_copia_extra or [])))
    # Dedupe y excluir el destinatario principal.
    vistos = {email}
    copias_cc = []
    for c in copias:
        if c and c not in vistos:
            vistos.add(c)
            copias_cc.append(c)

    try:
        send_html_mail(
            subject=subject,
            html_template=html_template or 'cotizador_am/email/cotizacion.html',
            datos=datos,
            recipient_list=destinatarios,
            recipient_list_cc=copias_cc,
            adjuntosrender=adjuntos or None,
        )
        return True
    except Exception:
        logger.exception('cotimedica enviar_correo_cotizacion')
        return False


def cotimedica_habilitado_required(view):
    """Corta con 403 si el host no resolvio ninguna empresa."""
    @wraps(view)
    def _wrapped(request, *args, **kwargs):
        empresa = get_empresa_actual()
        if empresa is None:
            return HttpResponseForbidden('Cotizador no disponible en este dominio.')
        return view(request, *args, **kwargs)
    return _wrapped


def draft_cotizacion_planes(request, token, payload):
    """Borrador de la cotización en el paso de PLANES, antes de que el cliente elija.

    Hasta ahora la CotizacionAM nacía recién cuando el cliente elegía un plan
    (`view_planes._cotizar`), así que ver los planes no dejaba rastro: quien miraba
    y no cerraba no existía para nadie, y «Cotizaciones Pendientes» no se podía
    llenar sola. Esto la persiste en BORRADOR, sin plan elegido y sin enviar
    correo, para que el asesor vea a quién seguir.

    Se guarda UNA sola por sesión y token: recargar la página o volver atrás no
    crea filas nuevas. Si el cliente después elige un plan, `_cotizar` reutiliza
    este mismo borrador en lugar de abrir otro.

    Vivía en `ia/view_chat_am.py` — el asistente ya lo necesitaba para hablar de
    «lo que ves» — pero es del flujo del cotizador, no de la IA, y ahora lo usan
    los dos. Devuelve la CotizacionAM o None: si algo falla, el paso 2 tiene que
    seguir mostrando los planes igual.
    """
    import hashlib

    from cotizador_am.models import CotizacionAM

    empresa = getattr(request, 'empresa', None)
    clave = 'cotam_draft_' + hashlib.md5((token or '').encode('utf-8')).hexdigest()
    pk_cache = request.session.get(clave)
    if pk_cache:
        existente = CotizacionAM.objects.filter(
            pk=pk_cache, empresa=empresa, status=True, estado='BORRADOR').first()
        if existente is not None:
            return existente

    cliente_data = {
        'cedula':           payload.get('cedula'),
        'nombres':          payload.get('nombres'),
        'apellidos':        payload.get('apellidos'),
        'fecha_nacimiento': payload.get('fecha_nacimiento'),
        'sexo':             payload.get('sexo'),
        'email':            payload.get('email'),
        'telefono':         payload.get('telefono'),
    }
    tipo_grupo = (payload.get('tipo_grupo') or 'INDIVIDUAL').upper()
    deps = payload.get('dependientes') or []
    miembros = None
    if tipo_grupo in ('TITULAR_MAS_UNO', 'FAMILIA') and deps:
        edad_tit = payload.get('edad') or 0
        miembros = [{'parentesco': 'TITULAR', 'edad': int(edad_tit or 0),
                     'sexo': (payload.get('sexo') or 'M').upper()[:1], 'selecciones': []}]
        for d in deps:
            miembros.append({
                'parentesco': (d.get('parentesco') or 'OTRO').upper(),
                'edad': int(d.get('edad') or 0),
                'sexo': (d.get('sexo') or 'M').upper()[:1],
                'selecciones': [],
            })
    # OJO con la firma: `crear_cotizacion_am` recibe `empresa`, no `request`, y no
    # tiene `enviar_correo` — el correo lo manda quien la llama. Con los nombres
    # viejos tiraba TypeError, el `except` de abajo lo tragaba y el borrador NUNCA
    # se creaba: ni «Cotizaciones Pendientes» se llenaba ni el chat encontraba una
    # cotizacion activa. El log deja rastro si vuelve a fallar.
    try:
        cotizacion, error = crear_cotizacion_am(
            empresa=empresa, cliente_data=cliente_data,
            miembros=miembros, tipo_grupo=tipo_grupo if miembros else '',
            budget_intent='todos', estado='BORRADOR', origen='web_todos')
    except Exception:
        logger.exception('cotizador AM — no se pudo crear el borrador del paso 2')
        return None
    if error or not cotizacion:
        return None
    request.session[clave] = cotizacion.pk
    return cotizacion


def miembros_de_cotizacion(cotizacion):
    """Los miembros de una cotización guardada, en la forma que usan las tarjetas de planes.

    Es el equivalente de `view_planes._miembros_del_token` para cuando no hay token: el
    back-office arma la misma grilla del paso 2 a partir de los asegurados del borrador.
    """
    from .funciones_publicas import ETIQUETA_PARENTESCO

    miembros = []
    for idx, a in enumerate(cotizacion.asegurados.all().order_by('indice_miembro', 'pk')):
        sexo = (a.sexo or 'M').upper()[:1]
        edad = a.edad_calculada if a.edad_calculada is not None else calcular_edad(a.fecha_nacimiento)
        miembros.append({
            'idx': idx,
            'parentesco': a.parentesco,
            'parentesco_label': ETIQUETA_PARENTESCO.get(a.parentesco, a.parentesco.title()),
            'edad': int(edad or 0),
            'sexo': sexo,
            'sexo_label': 'Masculino' if sexo == 'M' else 'Femenino',
            'nombres': a.nombres or '',
            'apellidos': a.apellidos or '',
            'cedula': a.cedula or '',
        })
    return miembros


def elegir_plan_de_borrador(cotizacion, plan_id, plan_dental_id, asesor=None):
    """Cierra un borrador del paso 2 con el plan que se eligió, igual que el cotizador público.

    Hace lo mismo que `view_planes._cotizar`: un plan y una opción dental para todo el
    grupo, una cotización nueva en ENVIADA con origen `panel_seleccion` y el borrador
    archivado, para que el cliente no quede dos veces en los listados. Devuelve
    (cotizacion_nueva, error).
    """
    empresa = cotizacion.empresa
    try:
        plan_id = int(plan_id)
        plan_dental_id = int(plan_dental_id)
    except (TypeError, ValueError):
        return (None, 'Elegí un plan y su opción dental.')
    if not PlanDentalAM.objects.filter(pk=plan_dental_id, status=True).exists():
        return (None, 'La opción dental elegida ya no está disponible.')
    if not planes_de_empresa(empresa).filter(pk=plan_id).exists():
        return (None, 'El plan elegido no está habilitado para este bróker.')

    asegurados = list(cotizacion.asegurados.all().order_by('indice_miembro', 'pk'))
    titular = next((a for a in asegurados if a.parentesco == 'TITULAR'), None)
    cliente = cotizacion.cliente
    if titular is None and cliente is None:
        return (None, 'La cotización no tiene titular.')

    cliente_data = {
        'cedula':           (cliente.documento if cliente else '') or (titular.cedula if titular else ''),
        'nombres':          (cliente.nombres if cliente else '') or (titular.nombres if titular else ''),
        'apellidos':        (cliente.apellidos if cliente else '') or (titular.apellidos if titular else ''),
        'fecha_nacimiento': (cliente.fecha_nacimiento if cliente else None) or (titular.fecha_nacimiento if titular else None),
        'sexo':             (cliente.sexo if cliente else '') or (titular.sexo if titular else ''),
        'email':            cliente.email if cliente else '',
        'telefono':         cliente.telefono if cliente else '',
    }

    seleccion = [{'plan_id': plan_id, 'plan_dental_id': plan_dental_id}]
    miembros = None
    if len(asegurados) > 1:
        miembros = [{
            'parentesco': a.parentesco,
            'edad': a.edad_calculada,
            'sexo': a.sexo,
            'cedula': a.cedula if a.parentesco != 'TITULAR' else '',
            'nombres': a.nombres if a.parentesco != 'TITULAR' else '',
            'apellidos': a.apellidos if a.parentesco != 'TITULAR' else '',
            'selecciones': list(seleccion),
        } for a in asegurados]

    try:
        with transaction.atomic():
            nueva = _construir_cotizacion(
                empresa, cliente_data, seleccion, miembros, None, 'desconocido',
                'desconocido', False, cotizacion.observaciones or '', 'ENVIADA',
                asesor or cotizacion.asesor, 'panel_seleccion', cotizacion.tipo_grupo or '',
            )
            CotizacionAM.objects.filter(pk=cotizacion.pk).update(status=False)
    except ErrorCotizacion as e:
        return (None, str(e))
    return (nueva, None)


def motivo_no_emitible(cotizacion):
    """'' si la cotización se puede emitir; si no, el porqué, listo para mostrar al cliente.

    La emisión manda el plan del titular para todo el grupo. Un grupo con planes distintos
    por persona emitiría algo que nadie eligió (la 43 sumaba $273,64 y se cobraba $328,05):
    hasta que se elija un mismo plan para todos —desde «Elegir plan» en el panel— no se emite.
    """
    if cotizacion.asegurados.filter(status=True).count() > 1 and cotizacion.plan_grupo_comun() is None:
        return ('Para emitir, todo el grupo necesita el mismo plan. '
                'Su asesor le ayudará a elegirlo.')
    return ''
