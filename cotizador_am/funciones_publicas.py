# -*- coding: utf-8 -*-
"""Utilidades del cotizador público de asistencia médica."""
import json
import re

from django.http import JsonResponse

from core.funciones import get_decrypt, get_encrypt

VIGENCIA_TOKEN_SEGUNDOS = 60 * 60 * 8

PARENTESCOS_DEPENDIENTE = ('CONYUGE', 'HIJO', 'PADRE', 'MADRE', 'OTRO')
TIPOS_GRUPO = ('INDIVIDUAL', 'TITULAR_MAS_UNO', 'FAMILIA')
BUDGETS_PUBLICOS = ('todos', 'economico', 'equilibrio', 'alta_proteccion')
MAX_DEPENDIENTES = 12

ETIQUETA_PARENTESCO = {
    'TITULAR': 'Titular',
    'CONYUGE': 'Cónyuge',
    'HIJO': 'Hijo/a',
    'PADRE': 'Padre',
    'MADRE': 'Madre',
    'OTRO': 'Acompañante',
}


def ok_json(datos=None, **extra):
    respuesta = {'ok': True}
    if datos:
        respuesta.update(datos)
    respuesta.update(extra)
    return JsonResponse(respuesta)


def err_json(mensaje, status=400, **extra):
    return JsonResponse({'ok': False, 'error': mensaje, **extra}, status=status)


def leer_body(request):
    """Body como dict, venga en JSON o en form-urlencoded."""
    tipo = (request.META.get('CONTENT_TYPE') or '').lower()
    if 'application/json' in tipo:
        try:
            cargado = json.loads(request.body.decode('utf-8') or '{}')
            return cargado if isinstance(cargado, dict) else {}
        except (ValueError, UnicodeDecodeError):
            return {}
    return request.POST.dict()


def firmar_datos(datos):
    """Token firmado. Devuelve (ok, token)."""
    return get_encrypt(datos, compress=False)


def leer_token(token):
    """Datos del token, o None si está roto, alterado o vencido."""
    if not token:
        return None
    ok, datos = get_decrypt(token, max_age=VIGENCIA_TOKEN_SEGUNDOS)
    return datos if ok and isinstance(datos, dict) else None


def validar_email(valor):
    return bool(re.match(r'^[^\s@]+@[^\s@]+\.[^\s@]+$', str(valor or '').strip().lower()))


def solo_digitos(valor):
    return re.sub(r'\D', '', str(valor or ''))


def validar_dependientes(crudos, tipo_grupo):
    """Sanea la lista de dependientes del formulario."""
    if tipo_grupo == 'INDIVIDUAL':
        return ([], None)
    if not isinstance(crudos, list) or not crudos:
        return ([], 'Agregá al menos un dependiente.')
    if tipo_grupo == 'TITULAR_MAS_UNO' and len(crudos) != 1:
        return ([], 'Titular + 1 requiere exactamente un dependiente.')
    if tipo_grupo == 'FAMILIA' and not (1 <= len(crudos) <= MAX_DEPENDIENTES):
        return ([], f'Familia admite entre 1 y {MAX_DEPENDIENTES} dependientes.')

    canon = []
    for numero, dep in enumerate(crudos, start=1):
        if not isinstance(dep, dict):
            return ([], f'Dependiente #{numero} inválido.')
        parentesco = str(dep.get('parentesco') or '').upper().strip()
        if parentesco not in PARENTESCOS_DEPENDIENTE:
            return ([], f'Dependiente #{numero}: parentesco inválido.')
        try:
            edad = int(dep.get('edad'))
        except (TypeError, ValueError):
            return ([], f'Dependiente #{numero}: la edad no es un número.')
        if not (0 <= edad <= 120):
            return ([], f'Dependiente #{numero}: edad fuera de rango (0 a 120).')
        sexo = str(dep.get('sexo') or '').upper()[:1]
        if sexo not in ('M', 'F'):
            return ([], f'Dependiente #{numero}: el sexo debe ser M o F.')
        cedula = str(dep.get('cedula') or '').strip()
        if cedula and (not cedula.isdigit() or len(cedula) not in (10, 13)):
            return ([], f'Dependiente #{numero}: cédula inválida (10 o 13 dígitos, o vacía).')
        canon.append({
            'parentesco': parentesco, 'edad': edad, 'sexo': sexo, 'cedula': cedula,
            'nombres': str(dep.get('nombres') or '').strip(),
            'apellidos': str(dep.get('apellidos') or '').strip(),
        })
    return (canon, None)


def empresa_actual(request):
    """La `Empresa` del request, ya resuelta, o None."""
    empresa = getattr(request, 'empresa', None)
    return empresa if getattr(empresa, 'pk', None) else None


def empresa_requerida(vista):
    """Corta con un mensaje claro si el host no resolvió ninguna empresa."""
    from functools import wraps

    from django.shortcuts import render

    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        if empresa_actual(request) is None:
            if request.method == 'POST':
                return err_json('No hay una empresa configurada para este dominio.', status=503)
            from core.funciones import addData
            data = {
                'titulo': 'Cotizador no disponible',
                'mensaje': 'No hay una empresa configurada para este dominio. '
                           'Avise al administrador del sitio.',
            }
            addData(request, data)
            return render(request, 'cotizador_am/publico/error.html', data)
        return vista(request, *args, **kwargs)

    return envoltura
