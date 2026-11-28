# -*- coding: utf-8 -*-
"""Herramientas que el modelo de voz puede pedir.

Cada una reutiliza las funciones del camino agéntico del chat escrito
(`motores.asistencia_medica_tools`) y devuelve dos cosas: el texto para el
modelo y una tarjeta estructurada para la pantalla del cliente.
"""

from ia.am.herramientas import (
    HerramientasAM, _aseg, _asegurados, _buscar_conocimiento_am, _nombre_plan, _planes,
    _rol_miembro, _texto_coberturas, _texto_precio, _texto_resumen,
)
from ia.am.voz.conocimiento import tarjeta_conocimiento
from ia.motor.herramientas import recortar_salida


def _decl(nombre, descripcion, parametro=None, desc_parametro=''):
    d = {'name': nombre, 'description': descripcion}
    if parametro:
        d['parameters'] = {
            'type': 'OBJECT',
            'properties': {parametro: {'type': 'STRING', 'description': desc_parametro}},
            'required': [parametro],
        }
    return d


def declaraciones_tools():
    ref_plan = 'Número del plan (1, 2, 3…) o parte del nombre o de la aseguradora.'
    return [{'functionDeclarations': [
        _decl('resumen_cotizacion',
              'Resumen de la cotización de salud: grupo, miembros con edad y parentesco, '
              'planes, el más barato, el más caro y las aseguradoras.'),
        _decl('precio_plan',
              'Prima mensual y anual exacta de UN plan, para qué miembro es, y sus datos duros '
              '(deducible, suma asegurada). Úsala siempre antes de decir un precio.',
              'plan', ref_plan),
        _decl('coberturas_plan',
              'Coberturas de UN plan de salud agrupadas por categoría, su plan dental y primas.',
              'plan', ref_plan),
        _decl('buscar_conocimiento',
              'Busca en el conocimiento de las aseguradoras: red médica, hospitales, farmacias, '
              'carencias, preexistencias, exclusiones y condiciones.',
              'tema', 'Lo que se quiere aclarar, en pocas palabras.'),
        _decl('mostrar_contacto_asesor',
              'Muestra en pantalla el contacto del asesor. Úsala cuando el cliente quiera '
              'contratar, emitir o hablar con una persona.',
              'motivo', 'Por qué el cliente necesita al asesor.'),
    ]}]


def _num(valor):
    try:
        return float(valor or 0)
    except (TypeError, ValueError):
        return 0.0


def tarjeta_plan(cp, con_coberturas=False):
    plan = cp.plan
    tarjeta = {
        'tipo': 'plan',
        'plan': _nombre_plan(cp),
        'aseguradora': _aseg(cp),
        'miembro': _rol_miembro(cp),
        'prima_mensual': _num(cp.prima_mensual),
        'prima_anual': _num(cp.prima_anual),
        'deducible': _num(plan.deducible_anual) if plan else None,
        'suma_asegurada': _num(plan.monto_cobertura) if plan else None,
        'dental': cp.plan_dental.nombre if cp.plan_dental else '',
        'coberturas': [],
    }
    if con_coberturas and cp.plan_id:
        from ia.am.contexto import _coberturas_por_plan
        cats = _coberturas_por_plan({cp.plan_id}).get(cp.plan_id) or {}
        for categoria, items in cats.items():
            tarjeta['coberturas'].append({'categoria': categoria, 'items': [i[:160] for i in items[:4]]})
            if len(tarjeta['coberturas']) >= 4:
                break
    return tarjeta


def tarjeta_resumen(planes):
    return {
        'tipo': 'resumen',
        'planes': [{'n': i, 'plan': _nombre_plan(cp), 'aseguradora': _aseg(cp),
                    'miembro': _rol_miembro(cp), 'prima_mensual': _num(cp.prima_mensual)}
                   for i, cp in enumerate(planes, 1)][:8],
    }


def ejecutar_tool(conversacion, nombre, args):
    """Ejecuta una herramienta pedida por el modelo. Devuelve (texto, tarjeta|None)."""
    from ia.asesor import bloque_contacto_asesor, datos_asesor
    args = args or {}
    cot = conversacion.cotizacion
    if cot is None:
        return ('Todavía no hay cotización: los planes con sus precios aparecen cuando el cliente '
                'completa el formulario y toca Cotizar.'), None
    planes = _planes(cot)

    if nombre == 'resumen_cotizacion':
        return recortar_salida(_texto_resumen(cot, _asegurados(cot), planes)), tarjeta_resumen(planes)

    if nombre in ('precio_plan', 'coberturas_plan'):
        cp = HerramientasAM.resolver(planes, args.get('plan'))
        if cp is None:
            return ('No encontré ese plan. Planes disponibles:\n' + HerramientasAM.indice(planes),
                    tarjeta_resumen(planes))
        if nombre == 'precio_plan':
            return recortar_salida(_texto_precio(cp)), tarjeta_plan(cp)
        return recortar_salida(_texto_coberturas(cp)), tarjeta_plan(cp, con_coberturas=True)

    if nombre == 'buscar_conocimiento':
        tema = (args.get('tema') or '').strip()[:300]
        texto = _buscar_conocimiento_am(conversacion, planes, tema)
        return recortar_salida(texto), tarjeta_conocimiento(tema, texto)

    if nombre == 'mostrar_contacto_asesor':
        datos = datos_asesor(conversacion.empresa)
        return bloque_contacto_asesor(datos), {
            'tipo': 'contacto', 'empresa': datos['empresa'], 'asesor': datos['asesor'],
            'telefono': datos['telefono'], 'correo': datos['correo']}

    return 'Herramienta desconocida: %s' % nombre, None
