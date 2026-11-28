import io
import os
import re

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADMIN = os.path.join(BASE, 'templates', 'cotizador_am', 'admin')

ARCHIVOS = (
    'catalogo.html', 'cotizaciones.html', 'trazabilidad.html',
    'detalle_cotizacion.html', 'detalle_emision.html', 'ficha.html',
    'trazabilidad_detalle.html', 'trazabilidad_emision.html', 'emision_form.html',
)

TABLA = 'table table-hover table-striped align-middle'

REGLAS = (
    (r'class="table table-bordered table-striped table-td-valign-middle"', 'class="%s"' % TABLA),
    (r'class="table table-bordered table-striped"', 'class="%s"' % TABLA),
    (r'class="table table-bordered table-td-valign-middle"', 'class="%s"' % TABLA),
    (r'class="table table-bordered"', 'class="%s"' % TABLA),
    (r'class="table table-striped table-td-valign-middle"', 'class="%s"' % TABLA),
    (r'\btable-td-valign-middle\b', 'align-middle'),
    (r'<thead class="thead-dark">', '<thead class="table-light">'),
    (r'<thead class="thead-light">', '<thead class="table-light">'),
    (r'\bbtn-mini\b', 'btn-sm'),
)

FILTRO_VIEJO = re.compile(
    r'<div class="input-group"([^>]*)>\s*'
    r'(<input type="text" name="criterio"[^>]*>)\s*'
    r'<div class="input-group-append"><button class="btn btn-outline-secondary">'
    r'<i class="fa fa-search"></i></button></div>\s*'
    r'</div>', re.S)

FILTRO_NUEVO = ('<div class="input-group"\\1>\n'
                '                <span class="input-group-text border-end-0">'
                '<i class="fa fa-search text-muted"></i></span>\n'
                '                \\2\n'
                '                <button class="btn btn-primary" type="submit">Buscar</button>\n'
                '            </div>')


def alinear(texto):
    for patron, destino in REGLAS:
        texto = re.sub(patron, destino, texto)
    texto = FILTRO_VIEJO.sub(FILTRO_NUEVO, texto)
    texto = texto.replace(
        '<div class="input-group-append">', '<div class="input-group-text">')
    return texto


if __name__ == '__main__':
    total = 0
    for nombre in ARCHIVOS:
        ruta = os.path.join(ADMIN, nombre)
        if not os.path.exists(ruta):
            continue
        original = io.open(ruta, encoding='utf-8').read()
        texto = alinear(original)
        if texto == original:
            continue
        io.open(ruta, 'w', encoding='utf-8').write(texto)
        cambios = sum(1 for a, b in zip(original.split('\n'), texto.split('\n')) if a != b)
        total += cambios
        print('  {:<30} {} lineas'.format(nombre, cambios))
    print('TOTAL lineas alineadas: {}'.format(total))
