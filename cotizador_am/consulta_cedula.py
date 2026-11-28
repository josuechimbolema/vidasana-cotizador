# -*- coding: utf-8 -*-
"""Autollenado por cédula: nombres, apellidos, sexo, fecha de nacimiento y estado civil.

Se consume el endpoint que ya publica Broktech (``/endpoints/vidanueva/cliente-cedula/``),
que por dentro resuelve contra el registro civil y su propia cartera. Traer acá esa
cadena de proveedores sería duplicarla: este sistema solo pregunta.

La URL y las credenciales salen de ``ConfiguracionCredenciales`` (pantalla
Configuración → Credenciales de APIs) y, si no hay fila, del ``credenciales.json``
del servidor. Nunca viajan al navegador: el formulario público llama a la vista del
cotizador y es el servidor el que consulta.
"""
import logging

import requests
from django.conf import settings

from core.constantes import CIVIL_MAP
from core.validadores import es_cedula, es_ruc
from seguridad.funciones_credenciales_api import get_credencial

logger = logging.getLogger('django.request')

TIEMPO_ESPERA = 20  # segundos; el endpoint encadena varios proveedores.


def _config():
    url = (get_credencial('CONSULTA_CEDULA.URL',
                          getattr(settings, 'CONSULTA_CEDULA_URL', '')) or '').strip()
    usuario = (get_credencial('CONSULTA_CEDULA.USUARIO',
                              getattr(settings, 'CONSULTA_CEDULA_USUARIO', '')) or '').strip()
    clave = (get_credencial('CONSULTA_CEDULA.PASSWORD',
                            getattr(settings, 'CONSULTA_CEDULA_PASSWORD', '')) or '').strip()
    return url, usuario, clave


def cedula_valida(cedula):
    """Cédula (10) o RUC (13) con dígito verificador válido.

    El largo por sí solo dejaba pasar cédulas inexistentes que después reventaban
    en la emisión de Vida Buena.
    """
    cedula = (cedula or '').strip()
    return bool(es_cedula(cedula) or es_ruc(cedula))


# El endpoint manda `gender` como letra y `sexo` como codigo (1 hombre, 2 mujer).
_SEXO_POR_CODIGO = {'1': 'M', '2': 'F'}


def _sexo(letra, codigo=None):
    texto = str(letra or '').strip().upper()
    # Primero MUJER: empieza con M, igual que MASCULINO.
    if texto.startswith('MUJER') or texto.startswith('F'):
        return 'F'
    if texto.startswith('HOMBRE') or texto.startswith('M'):
        return 'M'
    return _SEXO_POR_CODIGO.get(str(codigo or '').strip(), '')


# Estado civil en los códigos de Vida Buena, desde el código 1..5 de CIVIL_MAP.
_CIVIL_VB = {1: 'S', 2: 'M', 3: 'FU', 4: 'D', 5: 'W'}


def _estado_civil(texto, codigo=None):
    """Estado civil del registro civil → código de Vida Buena.

    Manda el texto crudo del registro civil (``civilStatus``: 'SOLTERO',
    'CASADO', 'DIVORCIADO', 'VIUDO' o 'ENUNIONDEHECHO'); el código numérico que
    el endpoint saca de su propia cartera es el respaldo, porque puede estar
    viejo (hay fichas en "Casado" cuando el registro civil dice "Divorciado").
    Devuelve '' si no se reconoce, para no prellenar un valor inventado.
    """
    valor = CIVIL_MAP.get(str(texto or '').upper().strip())
    if valor is None:
        try:
            valor = int(codigo)
        except (TypeError, ValueError):
            return ''
    return _CIVIL_VB.get(valor, '')


def consultar_cedula(cedula):
    """Devuelve ``{ok, nombres, apellidos, sexo, fecha_nacimiento, estado_civil, email, telefono}``.

    Nunca lanza: el cotizador tiene que seguir funcionando aunque el servicio de
    cédulas no conteste. Ante cualquier problema devuelve ``ok=False`` y un mensaje
    que se le puede mostrar al cliente.
    """
    cedula = (cedula or '').strip()
    # Dos fallos distintos con dos mensajes distintos: decirle "10 dígitos" a
    # quien YA escribió 10 lo manda a contar de nuevo en vez de revisar el número.
    if not cedula.isdigit() or len(cedula) not in (10, 13):
        return {'ok': False, 'error': 'Ingrese una cédula (10 dígitos) o un RUC (13).'}
    if not cedula_valida(cedula):
        mensaje = ('La cédula no es válida. Revise que los dígitos estén bien escritos.'
                   if len(cedula) == 10 else
                   'El RUC no es válido. Revise que los dígitos estén bien escritos.')
        return {'ok': False, 'error': mensaje}

    url, usuario, clave = _config()
    if not url:
        return {'ok': False, 'error': 'La consulta por cédula no está configurada.'}

    try:
        respuesta = requests.post(
            url, json={'cedula': cedula},
            auth=(usuario, clave) if usuario else None,
            timeout=TIEMPO_ESPERA,
        )
        cuerpo = respuesta.json()
    except ValueError:
        logger.warning('consulta cedula: respuesta no es JSON (%s)', cedula)
        return {'ok': False, 'error': 'El servicio de cédulas respondió algo inesperado.'}
    except requests.RequestException:
        logger.warning('consulta cedula: no responde (%s)', cedula)
        return {'ok': False, 'error': 'El servicio de cédulas no responde. Escriba los datos.'}

    if not cuerpo.get('status'):
        if cuerpo.get('origenDatos') == 'ninguno':
            return {'ok': False, 'error': 'No se encontraron datos para esa cédula.'}
        return {'ok': False,
                'error': cuerpo.get('msg') or cuerpo.get('error') or 'No se pudo consultar.'}

    cliente = cuerpo.get('cliente') or {}
    nombres = (cliente.get('nombres') or '').strip()
    apellidos = (cliente.get('apellidos') or '').strip()
    if not (nombres or apellidos):
        return {'ok': False, 'error': 'No se encontraron datos para esa cédula.'}

    return {
        'ok': True,
        'nombres': nombres,
        'apellidos': apellidos,
        'sexo': _sexo(cliente.get('gender'), cliente.get('sexo')),
        'estado_civil': _estado_civil(cliente.get('civilStatus'), cliente.get('estadocivil')),
        'fecha_nacimiento': (cliente.get('fecha_nacimiento') or '')[:10],
        'email': (cliente.get('email') or '').strip(),
        'telefono': (cliente.get('celular') or cliente.get('telefono') or '').strip(),
        'origen': cuerpo.get('origenDatos') or '',
    }
