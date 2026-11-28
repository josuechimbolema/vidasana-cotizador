# -*- coding: utf-8 -*-
"""Lectura del catálogo AM para el panel: lo que el administrador necesita ver de un vistazo.

El panel no inventa reglas de presentación: el dinero, el deducible y el valor de una
cobertura salen de `funciones_presentacion`. Acá vive lo que es propio de administrar:

- Tarifas: la tabla pivote por rango de edad, los huecos de edad y las celdas que faltan.
- Pendientes de un plan: lo que le falta para cotizarse bien (tarifas, destacadas, ID de API).
- Coberturas: agrupadas en orden de lectura, con qué fila sale en la tarjeta del plan.
- Valor de una cobertura escrito a mano: «80%», «1200» o un texto, a sus dos campos.
- Reglas del motor: cada regla como frase y las que nunca se disparan porque otra las tapa.
- Búsqueda en el catálogo: una cobertura comparada entre planes.
"""
import re
import unicodedata
from collections import OrderedDict
from decimal import Decimal, InvalidOperation

from cotizador_am import funciones_presentacion as fp

LIMITE_TARJETA = 5

SEXOS = (('M', 'Masculino'), ('F', 'Femenino'))

FRASE_RIESGO = {
    'bajo': 'el riesgo es bajo (todos con 35 años o menos)',
    'medio': 'el riesgo es medio (el mayor tiene de 36 a 50 años)',
    'alto': 'el riesgo es alto (alguien tiene 51 años o más)',
}

FRASE_FAMILIA = {
    'individual': 'va una sola persona',
    'titular_mas_uno': 'son dos personas',
    'familia': 'son tres personas o más',
}

FRASE_PRESUPUESTO = {
    'economico': 'el presupuesto es económico',
    'equilibrio': 'busca equilibrio entre precio y cobertura',
    'alta_proteccion': 'busca alta protección',
    'desconocido': 'no dijo su presupuesto',
}

FRASE_RED = {
    'red_cerrada_ok': 'acepta red cerrada',
    'quiere_red_abierta': 'quiere red abierta',
    'desconocido': 'no dijo qué red prefiere',
}


def sin_tildes(texto):
    base = unicodedata.normalize('NFKD', str(texto or ''))
    return ''.join(c for c in base if not unicodedata.combining(c)).lower().strip()


def texto_rango_edad(edad_min, edad_max):
    """«0 a 4 años». La edad máxima de una tarifa es excluida."""
    hasta = edad_max - 1
    if hasta <= edad_min:
        return f'{edad_min} años'
    return f'{edad_min} a {hasta} años'


def analizar_tarifas(tarifas, dentales):
    """Tabla pivote de un plan: una fila por rango de edad y una columna por sexo y dental.

    Devuelve `filas` (rangos y huecos intercalados, en orden de edad), `huecos`,
    `solapes`, `faltantes` (celdas sin tarifa), `desde`/`hasta` (edades cubiertas),
    `dentales_con_tarifa`, `dentales_sin_tarifa` y `total`.
    """
    tarifas = [t for t in tarifas if t.status]
    pivote = {}
    for t in tarifas:
        pivote.setdefault((t.edad_min, t.edad_max), {})[(t.sexo, t.plan_dental.codigo)] = t
    rangos = sorted(pivote, key=lambda r: (r[0], r[1]))

    filas, huecos, solapes = [], [], []
    faltantes = 0
    cursor = None
    for rng in rangos:
        if cursor is not None and rng[0] > cursor:
            hueco = {'tipo': 'hueco', 'edad_min': cursor, 'edad_max': rng[0],
                     'texto': texto_rango_edad(cursor, rng[0])}
            huecos.append(hueco)
            filas.append(hueco)
        elif cursor is not None and rng[0] < cursor:
            solapes.append(texto_rango_edad(*rng))
        celdas = []
        for sexo, _ in SEXOS:
            for dental in dentales:
                tarifa = pivote[rng].get((sexo, dental.codigo))
                if tarifa is None:
                    faltantes += 1
                celdas.append({'sexo': sexo, 'dental': dental.codigo, 'dental_pk': dental.pk,
                               'dental_nombre': dental.nombre, 'tarifa': tarifa})
        filas.append({'tipo': 'rango', 'edad_min': rng[0], 'edad_max': rng[1],
                      'texto': texto_rango_edad(*rng), 'celdas': celdas})
        cursor = rng[1] if cursor is None else max(cursor, rng[1])

    con_tarifa = {t.plan_dental.codigo for t in tarifas}
    return {
        'filas': filas,
        'huecos': huecos,
        'solapes': solapes,
        'faltantes': faltantes,
        'desde': rangos[0][0] if rangos else None,
        'hasta': (max(r[1] for r in rangos) - 1) if rangos else None,
        'dentales_con_tarifa': [d for d in dentales if d.codigo in con_tarifa],
        'dentales_sin_tarifa': [d for d in dentales if d.codigo not in con_tarifa],
        'total': len(tarifas),
    }


def coberturas_en_tarjeta(coberturas):
    """Los pk de las coberturas que salen en la tarjeta del plan, y si salen por defecto.

    Mismo criterio que `funciones_presentacion.coberturas_destacadas`: las destacadas en
    orden de lectura, hasta cinco (las «No aplica» salen como «No cubre»); si no hay
    ninguna, la primera con valor de cada categoría de cobertura.
    """
    filas = sorted((c for c in coberturas if c.status),
                   key=lambda c: (fp.ORDEN_CATEGORIA.get(c.categoria, len(fp.ORDEN_CATEGORIA)),
                                  c.orden, c.pk))
    marcadas = [c for c in filas if c.destacada]
    automatica = not marcadas
    if automatica:
        vistas = set()
        for c in filas:
            if c.categoria in fp.CATEGORIAS_DESTACABLES and c.categoria not in vistas \
                    and not fp.es_no_aplica(c.valor_texto):
                vistas.add(c.categoria)
                marcadas.append(c)
    return [c.pk for c in marcadas[:LIMITE_TARJETA]], automatica


def valor_para_editar(cobertura):
    """Lo que se le muestra al administrador en el campo de edición rápida."""
    num = cobertura.valor_numerico
    if num is None:
        return cobertura.valor_texto or ''
    num = Decimal(num)
    if 0 < num <= 1:
        return f'{(num * 100).normalize():f}%'
    return f'{num.normalize():f}'


def interpretar_valor(texto):
    """De lo escrito a (`valor_texto`, `valor_numerico`).

    «80%» → («0.8», 0.8). «1200», «1.200» o «1200,50» → número, con punto de miles y
    coma decimal. Cualquier otro texto se guarda tal cual y el número queda vacío, para que
    el cuadro muestre el texto.
    """
    limpio = ' '.join(str(texto or '').split())
    if not limpio:
        return '', None
    candidato = limpio.replace(' ', '')
    porcentaje = candidato.endswith('%')
    if porcentaje:
        candidato = candidato[:-1]
    if re.fullmatch(r'[1-9]\d{0,2}(\.\d{3})+(,\d+)?', candidato):
        candidato = candidato.replace('.', '')
    if not re.fullmatch(r'\d+([.,]\d+)?', candidato):
        return limpio, None
    try:
        numero = Decimal(candidato.replace(',', '.'))
    except (InvalidOperation, ValueError):
        return limpio, None
    if not numero.is_finite() or numero < 0:
        return limpio, None
    if porcentaje:
        numero = numero / 100
    numero = numero.quantize(Decimal('0.01'))
    return f'{numero.normalize():f}', numero


def condiciones_regla(regla):
    partes = []
    if regla.riesgo:
        partes.append(FRASE_RIESGO.get(regla.riesgo, regla.riesgo))
    if regla.fam:
        partes.append(FRASE_FAMILIA.get(regla.fam, regla.fam))
    if regla.budget_intent:
        partes.append(FRASE_PRESUPUESTO.get(regla.budget_intent, regla.budget_intent))
    if regla.network_preference:
        partes.append(FRASE_RED.get(regla.network_preference, regla.network_preference))
    if regla.wants_max_protection is True:
        partes.append('pide máxima protección')
    elif regla.wants_max_protection is False:
        partes.append('no pide máxima protección')
    return partes


def frase_regla(regla):
    """«Si el riesgo es alto y el presupuesto es económico» / «Si ninguna otra regla aplica»."""
    if regla.es_default:
        return 'Si ninguna otra regla aplica'
    partes = condiciones_regla(regla)
    if not partes:
        return 'Siempre, sin condiciones'
    if len(partes) == 1:
        return f'Si {partes[0]}'
    return 'Si ' + ', '.join(partes[:-1]) + ' y ' + partes[-1]


def _cubre(general, particular):
    """True si toda situación que cumple `particular` también cumple `general`."""
    for campo in ('riesgo', 'fam', 'budget_intent', 'network_preference'):
        valor = getattr(general, campo)
        if valor and valor != getattr(particular, campo):
            return False
    if general.wants_max_protection is not None and \
            general.wants_max_protection != particular.wants_max_protection:
        return False
    return True


def analizar_reglas(reglas):
    """Para cada regla activa, la que la tapa (si alguna) y si es la default que gana.

    `reglas` son las reglas activas del motor en su orden (prioridad, pk). Se analizan por
    aseguradora: el motor solo pone en juego, para cada bróker, las reglas de los planes
    que tiene habilitados, así que una regla de otra aseguradora no tapa a esta salvo en
    un bróker que tenga las dos. Devuelve `{pk: {'tapada_por': regla|None, 'default_gana': bool}}`.
    """
    resultado = {}
    por_aseguradora = OrderedDict()
    for r in reglas:
        por_aseguradora.setdefault(r.plan.aseguradora_id, []).append(r)
    for grupo in por_aseguradora.values():
        resultado.update(_analizar_grupo(grupo))
    return resultado


def _analizar_grupo(reglas):
    resultado = {}
    anteriores = []
    default_ganadora = None
    for r in reglas:
        tapada = None
        if r.es_default:
            if default_ganadora is None:
                default_ganadora = r
            else:
                tapada = default_ganadora
        else:
            tapada = next((a for a in anteriores if _cubre(a, r)), None)
            anteriores.append(r)
        resultado[r.pk] = {'tapada_por': tapada,
                           'default_gana': r.es_default and default_ganadora is r}
    return resultado


def _coincide(cobertura, termino):
    campos = (cobertura.nombre, cobertura.valor_texto, cobertura.etiqueta_corta,
              fp.TITULO_CATEGORIA.get(cobertura.categoria, cobertura.categoria))
    return any(termino in sin_tildes(c) for c in campos)


def matriz_coberturas(planes, criterio):
    """Las coberturas que mencionan `criterio`, una fila por cobertura y una celda por plan.

    `planes` llega con sus coberturas precargadas. Dos planes comparten fila cuando la
    cobertura se llama igual en la misma categoría.
    """
    termino = sin_tildes(criterio)
    if not termino:
        return []
    filas = OrderedDict()
    for plan in planes:
        for c in plan.coberturas.all():
            if not c.status or not _coincide(c, termino):
                continue
            clave = (c.categoria, sin_tildes(c.nombre))
            fila = filas.setdefault(clave, {
                'orden': (fp.ORDEN_CATEGORIA.get(c.categoria, len(fp.ORDEN_CATEGORIA)), c.orden, c.pk),
                'categoria': fp.TITULO_CATEGORIA.get(c.categoria, c.categoria),
                'nombre': c.nombre.strip(),
                'por_plan': {},
            })
            fila['por_plan'].setdefault(plan.pk, c)
    resultado = []
    for fila in sorted(filas.values(), key=lambda f: f['orden']):
        celdas = []
        for plan in planes:
            c = fila['por_plan'].get(plan.pk)
            celdas.append({'plan': plan, 'cobertura': c,
                           'valor': fp.valor_cobertura(c) if c else '',
                           'no_aplica': bool(c) and fp.es_no_aplica(c.valor_texto)
                           and c.valor_numerico is None})
        resultado.append({'categoria': fila['categoria'], 'nombre': fila['nombre'],
                          'celdas': celdas})
    return resultado
