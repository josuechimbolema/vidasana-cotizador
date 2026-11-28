# -*- coding: utf-8 -*-
"""Herramientas del chat de asistencia médica sobre UNA cotización (camino agéntico).

Lo común (ubicar un plan, índice, pre-fetch, las cuatro herramientas y el turno)
vive en `ia/motor/herramientas_cotizacion.py`; aquí solo los datos del ramo. Las
funciones de datos de abajo las usa también la voz (`ia/am/voz.py`).
"""
import re

from ia.motor.herramientas_cotizacion import HerramientasCotizacion


# ---------------------------------------------------------------------------
# Datos de la cotización AM
# ---------------------------------------------------------------------------

def _planes(cotizacion, plan_ids=None):
    qs = (cotizacion.planes_cotizados.filter(status=True)
          .select_related('aseguradora', 'plan', 'plan_dental', 'asegurado')
          .order_by('asegurado__indice_miembro', 'prima_mensual', 'pk'))
    if plan_ids:
        filtrados = qs.filter(pk__in=list(plan_ids))
        if filtrados.exists():
            qs = filtrados
    return list(qs)


def _asegurados(cotizacion):
    return list(cotizacion.asegurados.filter(status=True).order_by('indice_miembro', 'pk'))


def _aseg(cp):
    return cp.aseguradora.nombre if cp.aseguradora else 'N/D'


def _nombre_plan(cp):
    if cp.plan:
        return cp.plan.nombre or cp.plan.codigo or 'N/D'
    return 'N/D'


def _rol_miembro(cp):
    m = cp.asegurado
    if m is None:
        return 'N/D'
    rol = m.get_parentesco_display() if hasattr(m, 'get_parentesco_display') else m.parentesco
    return '%s (%s años)' % (rol, m.edad_calculada or 'N/D')


def _texto_precio(cp):
    from ia.am.contexto import ficha_plan
    lineas = [
        'PLAN: %s — Aseguradora: %s' % (_nombre_plan(cp), _aseg(cp)),
        '- Miembro: %s' % _rol_miembro(cp),
        '- Prima mensual: $%s | Prima anual: $%s' % (cp.prima_mensual or 0, cp.prima_anual or 0),
    ]
    # La ficha dura viaja también con el precio: quien pregunta cuánto cuesta
    # casi siempre pregunta después por el deducible, y así no hace falta una
    # segunda vuelta de tool-calling para un dato que ya estaba en la BD.
    lineas.extend(ficha_plan(cp.plan))
    if cp.plan_dental:
        lineas.append('- Plan dental: %s (recargo mensual +$%s)' % (
            cp.plan_dental.nombre, getattr(cp.plan_dental, 'recargo_mensual', 0) or 0))
    return '\n'.join(lineas)


def _texto_resumen(cotizacion, asegurados, planes):
    if not planes:
        return 'La cotización no tiene planes cargados.'
    tipo = (cotizacion.get_tipo_grupo_display()
            if hasattr(cotizacion, 'get_tipo_grupo_display') else cotizacion.tipo_grupo)
    ordenados = sorted(planes, key=lambda c: float(c.prima_mensual or 0) or 1e12)
    barato, caro = ordenados[0], ordenados[-1]
    asegs = sorted({_aseg(c) for c in planes})
    return ('Cotización de asistencia médica — grupo: %s, %d miembro(s), %d plan(es) de '
            '%d aseguradora(s): %s.\nMás económico: %s (%s) para %s — mes $%s.\n'
            'Más alto: %s (%s) para %s — mes $%s.\n\nÍndice de planes:\n%s') % (
        tipo, len(asegurados), len(planes), len(asegs), ', '.join(asegs),
        _nombre_plan(barato), _aseg(barato), _rol_miembro(barato), barato.prima_mensual or 0,
        _nombre_plan(caro), _aseg(caro), _rol_miembro(caro), caro.prima_mensual or 0,
        HerramientasAM.indice(planes))


def _texto_coberturas(cp):
    from ia.am.contexto import _coberturas_por_plan, _texto_plan_cotizado
    coberturas_plan = _coberturas_por_plan({cp.plan_id}) if cp.plan_id else {}
    return _texto_plan_cotizado(cp, coberturas_plan, max_coberturas=40)


def _buscar_conocimiento_am(conversacion, planes, tema):
    from ia.am.contexto import construir_contexto_rag_am
    aseguradoras = {}
    for cp in planes:
        if cp.aseguradora_id:
            aseguradoras[cp.aseguradora_id] = cp.aseguradora
    texto, _consultados = construir_contexto_rag_am(
        tema, list(aseguradoras.values()), empresa=conversacion.empresa,
        planes=sorted({cp.plan.nombre for cp in planes if cp.plan_id and cp.plan and cp.plan.nombre}))
    return texto or 'No hay conocimiento adicional cargado para estas aseguradoras sobre ese tema.'


class HerramientasAM(HerramientasCotizacion):
    INSTRUCCION = (
        'Tienes herramientas para consultar ESTA cotización de asistencia médica: un '
        'resumen (grupo, miembros, planes, el más barato/caro), el precio exacto de un '
        'plan, sus coberturas y el conocimiento de las aseguradoras. Úsalas para '
        'responder con datos reales. NUNCA inventes primas ni coberturas: si no las '
        'tienes a la vista, llama a la herramienta correspondiente. Recuerda que en '
        'salud los planes son por miembro del grupo: al dar un precio, aclara a qué '
        'miembro corresponde.')
    RE_PRECIO = re.compile(
        r'precio|costo|cuota|prima|cu[aá]nto\s+(vale|cuesta|pago|es|sale)'
        r'|mensual|anual|m[aá]s\s+(barat|econ[oó]mic|car)', re.I)
    # El deducible, el copago y las carencias son datos DUROS del plan (columnas de
    # PlanAM / CoberturaPlanAM): son justo las preguntas que antes se iban al RAG y
    # volvían sin respuesta.
    RE_COBERTURA = re.compile(
        r'cobertur|cubre|cubri|deducible|copago|carencia|preexist|incluye|ampar'
        r'|suma\s+asegurada|hospital|ambulatori|dental|maternid|geogr[aá]fic'
        r'|muerte\s+accidental|reclamo', re.I)
    DESCRIPCIONES = {
        'resumen_cotizacion': (
            'Resumen de la cotización de salud: tipo de grupo, miembros (edad y parentesco), '
            'cuántos planes hay, el más barato, el más caro y las aseguradoras. Úsala para '
            'preguntas generales.'),
        'precio_plan': (
            'Precio exacto (prima mensual y anual) de UN plan y para qué miembro es. `plan` es '
            'el número del plan (1, 2, 3…) o parte del nombre o aseguradora. Úsala siempre que '
            'pregunten por un precio: no inventes primas.'),
        'coberturas_plan': (
            'Coberturas de UN plan de salud (agrupadas por categoría), su plan dental y primas. '
            '`plan` es el número (1, 2, 3…) o parte del nombre o aseguradora.'),
        'buscar_conocimiento': (
            'Busca en el conocimiento de las aseguradoras de salud de esta cotización '
            '(condiciones, carencias, exclusiones, coberturas especiales). `tema` es lo que se '
            'quiere aclarar. Úsala cuando la respuesta no esté en los precios ni en las '
            'coberturas de los planes.'),
    }

    def __init__(self, conversacion, plan_ids=None):
        super().__init__(conversacion, plan_ids)
        self.asegurados = _asegurados(self.cotizacion)

    cargar_planes = staticmethod(_planes)
    nombre_plan = staticmethod(_nombre_plan)
    aseguradora = staticmethod(_aseg)

    @classmethod
    def clave_ambigua(cls, cp):
        # El mismo plan para varios miembros del grupo no es ambigüedad: se toma el primero.
        return _nombre_plan(cp).lower()

    @classmethod
    def linea_indice(cls, numero, cp):
        return '#%d %s — %s — miembro: %s — mes $%s / anual $%s%s' % (
            numero, _nombre_plan(cp), _aseg(cp), _rol_miembro(cp),
            cp.prima_mensual or 0, cp.prima_anual or 0, ' [ELEGIDO]' if cp.seleccionado else '')

    def texto_resumen(self):
        return _texto_resumen(self.cotizacion, self.asegurados, self.planes)

    def texto_precio(self, cp):
        return _texto_precio(cp)

    def texto_coberturas(self, cp):
        return _texto_coberturas(cp)

    def buscar_conocimiento(self, tema):
        return _buscar_conocimiento_am(self.conversacion, self.planes, tema)

    def contexto_ligero(self):
        from ia.am.contexto import _texto_grupo
        return _texto_grupo(self.cotizacion, self.asegurados)
