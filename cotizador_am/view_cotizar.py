# -*- coding: utf-8 -*-
"""Cotizador público — paso 1: datos del titular y del grupo."""
import json
import logging
from datetime import date

from django.shortcuts import render

from core.funciones import addData

from .funciones_cotizador_am import calcular_edad, parse_fecha, planes_de_empresa
from .funciones_publicas import (BUDGETS_PUBLICOS, TIPOS_GRUPO, empresa_actual, empresa_requerida, err_json,
                                 firmar_datos, leer_body, leer_token, ok_json, solo_digitos,
                                 validar_dependientes, validar_email)

logger = logging.getLogger('django.request')


@empresa_requerida
def cotizar_view(request):
    data = {
        'titulo': 'Cotice su asistencia médica',
        'modulo': 'Cotizador',
        'ruta': request.path,
        'fecha': str(date.today()),
    }
    addData(request, data)

    if request.method == 'POST':
        body = leer_body(request)
        accion = (body.get('action') or '').strip().lower()
        try:
            if accion == 'ir_a_planes':
                return _ir_a_planes(request, body)
            return err_json(f'Acción no soportada: {accion or "(vacía)"}.')
        except Exception:
            logger.exception('cotizador AM — paso 1, acción %s', accion)
            return err_json('No se pudo procesar la solicitud.', status=500)

    if request.GET.get('action') == 'consulta_cedula':
        from .consulta_cedula import consultar_cedula
        from django.http import JsonResponse
        return JsonResponse(consultar_cedula(request.GET.get('cedula')))

    data['aseguradoras'] = sorted(
        {p.aseguradora for p in planes_de_empresa(empresa_actual(request)).select_related('aseguradora')},
        key=lambda a: a.nombre,
    )
    data['precargar'] = {}
    data['dependientes_json'] = '[]'

    reusar = leer_token(request.GET.get('reusar'))
    if reusar:
        data['precargar'] = {
            campo: reusar.get(campo, '')
            for campo in ('cedula', 'nombres', 'apellidos', 'fecha_nacimiento', 'sexo',
                          'email', 'telefono', 'budget_intent', 'tipo_grupo')
        }
        data['dependientes_json'] = json.dumps(reusar.get('dependientes') or [])

    # El asistente ya aparece en el PASO 1: la mayoria de las dudas ("que cubre",
    # "que es el deducible", "hay plan dental") llegan antes de que el visitante cargue
    # un solo dato, y hasta ahora tenia que cotizar para poder preguntar.
    from ia.am.pantallas import COTIZAR, RECOTIZAR, contexto_widget_am
    nombre = ((reusar or {}).get('nombres') or '').split()
    data.update(contexto_widget_am(request, '', RECOTIZAR if reusar else COTIZAR,
                                   nombre[0].title() if nombre else ''))

    return render(request, 'cotizador_am/publico/cotizar.html', data)


def _ir_a_planes(request, body):
    """Valida los datos del titular y del grupo, y firma el token del paso 2."""
    obligatorios = ('cedula', 'nombres', 'apellidos', 'fecha_nacimiento', 'sexo',
                    'telefono', 'email')
    faltan = [c for c in obligatorios if not str(body.get(c) or '').strip()]
    if faltan:
        return err_json('Faltan datos: %s' % ', '.join(faltan))

    cedula = str(body['cedula']).strip()
    if not cedula.isdigit() or len(cedula) not in (10, 13):
        return err_json('La cédula debe tener 10 dígitos (o 13 si es RUC).')

    nacimiento = parse_fecha(str(body['fecha_nacimiento']))
    if not nacimiento:
        return err_json('La fecha de nacimiento no es válida.')
    if nacimiento > date.today():
        return err_json('La fecha de nacimiento no puede ser futura.')

    edad = calcular_edad(nacimiento)
    if edad > 120:
        return err_json('Revise la fecha de nacimiento: la edad no es válida.')

    sexo = str(body['sexo']).upper()[:1]
    if sexo not in ('M', 'F'):
        return err_json('Elija el sexo.')

    if not validar_email(body['email']):
        return err_json('El correo no tiene un formato válido.')

    telefono = solo_digitos(body['telefono'])
    if len(telefono) < 7:
        return err_json('El teléfono necesita al menos 7 dígitos.')

    budget = str(body.get('budget_intent') or 'todos').strip().lower()
    if budget not in BUDGETS_PUBLICOS:
        budget = 'todos'

    tipo_grupo = str(body.get('tipo_grupo') or 'INDIVIDUAL').upper().strip()
    if tipo_grupo not in TIPOS_GRUPO:
        tipo_grupo = 'INDIVIDUAL'

    if tipo_grupo != 'INDIVIDUAL' and budget == 'todos':
        budget = 'equilibrio'

    dependientes = body.get('dependientes')
    if isinstance(dependientes, str):
        try:
            dependientes = json.loads(dependientes or '[]')
        except ValueError:
            return err_json('La lista de dependientes no se pudo leer.')
    dependientes, error = validar_dependientes(dependientes, tipo_grupo)
    if error:
        return err_json(error)

    ok, token = firmar_datos({
        'cedula': cedula,
        'nombres': str(body['nombres']).strip(),
        'apellidos': str(body['apellidos']).strip(),
        'fecha_nacimiento': nacimiento.isoformat(),
        'sexo': sexo,
        'email': str(body['email']).strip().lower(),
        'telefono': telefono,
        'edad': edad,
        'budget_intent': budget,
        'tipo_grupo': tipo_grupo,
        'dependientes': dependientes,
    })
    if not ok:
        return err_json('No se pudieron firmar los datos del cliente.', status=500)

    return ok_json({'redirect_url': f'/cotizar/planes/?id={token}'})
