"""Lleva las plantillas traidas de mgaseguros al Bootstrap 5 y al patron del proyecto.

Solo toca idioms de Bootstrap 4 y clases que aca no existen. Las clases propias
(badge-top, badge-elegido, badge-vb, badge-selected) se dejan: son del diseno del
cotizador, no de Bootstrap.
"""
import io
import os
import re
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CARPETAS = (
    os.path.join(BASE, 'templates', 'cotizador_am'),
    os.path.join(BASE, 'templates', 'ia'),
)

PROPIAS = ('badge-top', 'badge-elegido', 'badge-vb', 'badge-selected')

COLORES_CLARO = ('warning', 'light', 'info')

REGLAS = [
    # `panel` es de Bootstrap 3: en BS5 no pinta nada y la tarjeta desaparece.
    (r'class="panel panel-default([^"]*)"', r'class="card\1"'),
    (r'class="panel-body([^"]*)"', r'class="card-body\1"'),
    (r'class="panel-heading([^"]*)"', r'class="card-header bg-white\1"'),
    (r'class="panel-footer([^"]*)"', r'class="card-footer bg-white\1"'),
    (r'\bpanel-title\b', 'card-title'),
    # `form-row` es de Bootstrap 4; en BS5 el equivalente es `row g-3`.
    (r'class="form-row([^"]*)"', r'class="row g-3\1"'),
    (r'\bdata-toggle=', 'data-bs-toggle='),
    (r'\bdata-dismiss=', 'data-bs-dismiss='),
    (r'\bdata-target=', 'data-bs-target='),
    (r'class="close"', 'class="btn-close"'),
    (r"class='close'", "class='btn-close'"),
    (r'\bml-(\d|auto)\b', r'ms-\1'),
    (r'\bmr-(\d|auto)\b', r'me-\1'),
    (r'\bpl-(\d)\b', r'ps-\1'),
    (r'\bpr-(\d)\b', r'pe-\1'),
    (r'\btext-left\b', 'text-start'),
    (r'\btext-right\b', 'text-end'),
    (r'\bfloat-left\b', 'float-start'),
    (r'\bfloat-right\b', 'float-end'),
    (r'\bfont-weight-bold\b', 'fw-bold'),
    (r'\bfont-weight-normal\b', 'fw-normal'),
    (r'\bfont-weight-light\b', 'fw-light'),
    (r'\bsr-only\b', 'visually-hidden'),
    (r'\bcustom-select\b', 'form-select'),
    (r'\bcustom-control-input\b', 'form-check-input'),
    (r'\bcustom-control-label\b', 'form-check-label'),
    (r'\bcustom-control custom-checkbox\b', 'form-check'),
    (r'\bcustom-control custom-switch\b', 'form-check form-switch'),
    (r'\bform-group\b', 'mb-3'),
    (r'\bbtn-mini\b', 'btn-sm'),
    (r'\bbadge-pill\b', 'rounded-pill'),
    (r'\bthead-dark\b', 'table-light'),
    (r'\bthead-light\b', 'table-light'),
    (r'class="table table-bordered table-striped table-td-valign-middle"',
     'class="table table-hover table-striped align-middle"'),
    (r'class="table table-bordered table-striped"',
     'class="table table-hover table-striped align-middle"'),
    (r'class="table table-bordered"', 'class="table table-hover align-middle"'),
    (r'\btable-td-valign-middle\b', 'align-middle'),
    (r'\btable-bordered\b', 'table-hover'),
]

for color in ('primary', 'secondary', 'success', 'danger', 'warning', 'info', 'light', 'dark'):
    destino = 'bg-%s text-dark' % color if color in COLORES_CLARO else 'bg-%s' % color
    REGLAS.append((r'\bbadge-%s\b' % color, destino))

APERTURA_GRUPO = re.compile(
    r'<div class="input-group-(?:append|prepend)">(.*?)</div>', re.S)


def alinear(texto):
    for patron, destino in REGLAS:
        texto = re.sub(patron, destino, texto)
    # En BS5 el input-group no lleva envoltorio: los hijos van directos.
    texto = APERTURA_GRUPO.sub(lambda m: m.group(1), texto)
    # `btn-close` no lleva contenido: el aspa la pinta Bootstrap.
    texto = re.sub(r'(<button[^>]*class="btn-close"[^>]*>)\s*<span[^>]*>.*?</span>\s*(</button>)',
                   r'\1\2', texto, flags=re.S)
    return texto


def main():
    total, tocados = 0, 0
    for carpeta in CARPETAS:
        for base, _dirs, archivos in os.walk(carpeta):
            for nombre in sorted(archivos):
                if not nombre.endswith('.html'):
                    continue
                ruta = os.path.join(base, nombre)
                original = io.open(ruta, encoding='utf-8').read()
                texto = alinear(original)
                if texto == original:
                    continue
                for propia in PROPIAS:
                    if propia in original and propia not in texto:
                        print('  OJO: se perdio la clase propia {} en {}'.format(propia, nombre))
                        return 1
                io.open(ruta, 'w', encoding='utf-8').write(texto)
                cambios = sum(1 for a, b in zip(original.split('\n'), texto.split('\n')) if a != b)
                total += cambios
                tocados += 1
                print('  {:<44} {} lineas'.format(os.path.relpath(ruta, BASE), cambios))
    print('  {} archivo(s), {} linea(s)'.format(tocados, total))
    return 0


if __name__ == '__main__':
    sys.exit(main())
