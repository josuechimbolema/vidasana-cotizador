# -*- coding: utf-8 -*-
"""Cómo se le muestra un plan a una persona: dinero, coberturas, miembros y opciones.

Es la única fuente de esas reglas. El paso 2, el paso 3, la emisión, los PDF, el correo y
el panel las toman de acá, para que un mismo dato se lea igual en todos lados:

- Dinero: «$1.234,56» y, sin decimales, «$30.000». No depende del locale: `es-ec` en
  Django separa los miles con un espacio y `intcomma` los rompía («$1,680,84»).
- Cobertura: un número ≤ 1 es un porcentaje («80%»), uno mayor es dinero («$1.200»), un
  texto se respeta.
- Miembros: «Titular», «Cónyuge», «Hijo/a 1», «Hijo/a 2», «Acompañante 1». Un parentesco
  que se repite se numera; uno solo, no.
- Opciones: una cotización se agrupa por producto (plan + dental), con el total del grupo
  y la prima de cada persona, en vez de repetir el mismo plan por cada miembro.
"""
from collections import OrderedDict
from decimal import Decimal, InvalidOperation

from .models import CATEGORIA_COBERTURA_CHOICES

ETIQUETA_PARENTESCO = {
    'TITULAR': 'Titular',
    'CONYUGE': 'Cónyuge',
    'HIJO': 'Hijo/a',
    'PADRE': 'Padre',
    'MADRE': 'Madre',
    'OTRO': 'Acompañante',
}

ORDEN_CATEGORIA = {clave: i for i, (clave, _) in enumerate(CATEGORIA_COBERTURA_CHOICES)}
TITULO_CATEGORIA = dict(CATEGORIA_COBERTURA_CHOICES)

CATEGORIAS_DESTACABLES = ('HOSPITALARIA', 'AMBULATORIA', 'PREHOSPITALARIA', 'MATERNIDAD',
                          'ADICIONALES')

VALORES_NO_APLICA = ('no aplica', 'n/a', 'na', 'no', 'no cubre', 'no incluye', '-', '—', '')


def _decimal(valor):
    if valor is None or valor == '':
        return None
    try:
        return Decimal(str(valor))
    except (InvalidOperation, ValueError, TypeError):
        return None


def numero(valor, decimales=2):
    """«1.234,56» con punto de miles y coma decimal."""
    d = _decimal(valor)
    if d is None:
        return ''
    texto = f'{abs(d):,.{decimales}f}'.replace(',', '§').replace('.', ',').replace('§', '.')
    return ('-' if d < 0 else '') + texto


def dinero(valor, decimales=2):
    """«$1.234,56». Con `decimales=0`, «$30.000»."""
    texto = numero(valor, decimales)
    if not texto:
        return ''
    if texto.startswith('-'):
        return '-$' + texto[1:]
    return '$' + texto


def deducible(valor):
    """«Sin deducible» cuando es 0; si no, el monto sin decimales."""
    d = _decimal(valor)
    if not d:
        return 'Sin deducible'
    return dinero(d, 0)


def es_no_aplica(texto):
    return str(texto or '').strip().lower() in VALORES_NO_APLICA


def valor_cobertura(cobertura):
    """El valor de una fila del cuadro, con su unidad."""
    texto = str(getattr(cobertura, 'valor_texto', '') or '').strip()
    num = getattr(cobertura, 'valor_numerico', None)
    if num is None:
        d = _decimal(texto.replace(',', '.')) if texto else None
        if d is None:
            return texto
        num = d
    num = Decimal(num)
    if 0 < num <= 1:
        porcentaje = (num * 100).normalize()
        return f'{numero(porcentaje, 0 if porcentaje == porcentaje.to_integral() else 1)}%'
    return dinero(num, 0 if num == num.to_integral() else 2)


def etiquetar_parentescos(parentescos):
    """Etiqueta legible de cada miembro, en el mismo orden. Numera los parentescos repetidos.

    `parentescos` es una lista de códigos (TITULAR, CONYUGE, HIJO, PADRE, MADRE, OTRO).
    «OTRO» siempre se numera: «Acompañante» a secas no dice de quién se habla.
    """
    codigos = [str(p or 'OTRO').upper() for p in parentescos]
    totales = {}
    for c in codigos:
        totales[c] = totales.get(c, 0) + 1
    vistos = {}
    etiquetas = []
    for c in codigos:
        vistos[c] = vistos.get(c, 0) + 1
        base = ETIQUETA_PARENTESCO.get(c, c.title())
        if c != 'TITULAR' and (totales[c] > 1 or c == 'OTRO'):
            etiquetas.append(f'{base} {vistos[c]}')
        else:
            etiquetas.append(base)
    return etiquetas


def nombre_real(asegurado, etiqueta=''):
    """El nombre de la persona, o '' si es el que el sistema puso por no tener uno."""
    nombre = f"{getattr(asegurado, 'nombres', '') or ''} {getattr(asegurado, 'apellidos', '') or ''}".strip()
    if not nombre:
        return ''
    generico = {v.lower() for v in ETIQUETA_PARENTESCO.values()}
    base = nombre.lower().rstrip('0123456789 ').strip()
    if base in generico or nombre.lower() == (etiqueta or '').lower():
        return ''
    return nombre


def miembros_ordenados(cotizacion):
    """Los asegurados de la cotización, el titular primero, con `.etiqueta` y `.nombre_real`."""
    asegurados = sorted(
        cotizacion.asegurados.all(),
        key=lambda a: (a.parentesco != 'TITULAR', a.indice_miembro or 0, a.pk),
    )
    for a, etiqueta in zip(asegurados, etiquetar_parentescos([a.parentesco for a in asegurados])):
        a.etiqueta = etiqueta
        a.nombre_real = nombre_real(a, etiqueta)
    return asegurados


def coberturas_agrupadas(plan, dental=None):
    """El cuadro de cobertura del plan, por categoría y en orden de lectura.

    Devuelve una lista de `{'clave', 'titulo', 'items': [{'nombre', 'valor', 'no_aplica'}]}`.
    La fila «Plan Dental» de los beneficios adicionales dice siempre «Básico Incluido»: si se
    conoce el dental cotizado (`dental`), se muestra ese; si no, la fila se omite.
    """
    filas = sorted(
        (c for c in plan.coberturas.all() if c.status),
        key=lambda c: (ORDEN_CATEGORIA.get(c.categoria, len(ORDEN_CATEGORIA)), c.orden, c.pk),
    )
    grupos = OrderedDict()
    for c in filas:
        valor = valor_cobertura(c)
        if c.categoria == 'ADICIONALES' and c.nombre.strip().lower().startswith('plan dental'):
            if dental is None:
                continue
            valor = getattr(dental, 'nombre', str(dental))
        grupos.setdefault(c.categoria, []).append({
            'nombre': c.nombre.strip(),
            'valor': valor,
            'no_aplica': es_no_aplica(c.valor_texto) and c.valor_numerico is None,
        })
    return [{'clave': k, 'titulo': TITULO_CATEGORIA.get(k, k.replace('_', ' ').title()), 'items': v}
            for k, v in grupos.items()]


def coberturas_destacadas(plan, limite=5):
    """Lo que va en la tarjeta del plan para comparar de un vistazo.

    Primero las marcadas como destacadas en el catálogo (con su etiqueta corta). Una marcada
    que el plan no cubre («No aplica») sale como «No cubre»: así todas las tarjetas muestran
    las mismas filas y se comparan lado a lado. Si el plan no tiene ninguna marcada, la
    primera fila con valor de cada categoría de cobertura, sin las «No aplica».
    """
    filas = sorted(
        (c for c in plan.coberturas.all() if c.status),
        key=lambda c: (ORDEN_CATEGORIA.get(c.categoria, len(ORDEN_CATEGORIA)), c.orden, c.pk),
    )
    marcadas = [c for c in filas if c.destacada]
    if not marcadas:
        vistas = set()
        for c in filas:
            if c.categoria in CATEGORIAS_DESTACABLES and c.categoria not in vistas \
                    and not es_no_aplica(c.valor_texto):
                vistas.add(c.categoria)
                marcadas.append(c)
    resultado = []
    for c in marcadas[:limite]:
        cubre = not (es_no_aplica(c.valor_texto) and c.valor_numerico is None)
        resultado.append({'nombre': (c.etiqueta_corta or c.nombre).strip(),
                          'valor': valor_cobertura(c) if cubre else 'No cubre', 'cubre': cubre})
    return resultado


def opciones_por_producto(cotizacion):
    """Las opciones de la cotización agrupadas por producto (plan + dental).

    Cada opción: `{'plan', 'aseguradora', 'plan_dental', 'plan_cotizado', 'total_mensual',
    'total_anual', 'personas': [{'asegurado', 'etiqueta', 'nombre_real', 'prima_mensual',
    'plan_cotizado'}], 'completa', 'elegida'}`. `completa` dice si el producto cubre a todo
    el grupo (solo esas tienen un total que se pueda contratar). La elegida va primero; el
    resto, de la más barata a la más cara.
    """
    miembros = miembros_ordenados(cotizacion)
    por_id = {a.pk: a for a in miembros}
    opciones = OrderedDict()
    for cp in sorted(cotizacion.planes_cotizados.all(), key=lambda x: x.pk):
        if not cp.status or cp.asegurado_id not in por_id:
            continue
        clave = (cp.plan_id, cp.plan_dental_id)
        op = opciones.setdefault(clave, {
            'plan': cp.plan, 'aseguradora': cp.aseguradora, 'plan_dental': cp.plan_dental,
            'plan_cotizado': cp, 'personas': {}, 'seleccionados': 0,
        })
        op['personas'][cp.asegurado_id] = cp
        if cp.seleccionado:
            op['seleccionados'] += 1

    resultado = []
    for op in opciones.values():
        personas = []
        total = Decimal('0')
        for a in miembros:
            cp = op['personas'].get(a.pk)
            if cp is None:
                continue
            total += cp.prima_mensual or Decimal('0')
            personas.append({'asegurado': a, 'etiqueta': a.etiqueta, 'nombre_real': a.nombre_real,
                             'prima_mensual': cp.prima_mensual, 'plan_cotizado': cp})
        titular = next((p['plan_cotizado'] for p in personas if p['asegurado'].parentesco == 'TITULAR'),
                       op['plan_cotizado'])
        completa = len(personas) == len(miembros)
        resultado.append({
            'plan': op['plan'], 'aseguradora': op['aseguradora'], 'plan_dental': op['plan_dental'],
            'plan_cotizado': titular, 'personas': personas,
            'total_mensual': total, 'total_anual': total * 12,
            'completa': completa,
            'elegida': completa and op['seleccionados'] == len(personas),
        })
    resultado.sort(key=lambda o: (not o['elegida'], not o['completa'], o['total_mensual']))
    return resultado


def desde_mensual(cotizacion, opciones=None):
    """El total más barato que el grupo puede contratar con un solo producto."""
    opciones = opciones if opciones is not None else opciones_por_producto(cotizacion)
    totales = [o['total_mensual'] for o in opciones if o['completa']]
    return min(totales) if totales else Decimal('0')
