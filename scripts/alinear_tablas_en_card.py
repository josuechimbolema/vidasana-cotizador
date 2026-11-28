"""Envuelve las tablas en card > card-body > table-responsive, como el resto del panel.

El patron del proyecto (ver templates/area_geografica/pais/listado.html) es:

    <div class="card">
        <div class="card-body">
            <div class="table-responsive">
                <table class="table table-hover table-striped">

Las plantillas traidas de mgaseguros abrian `<div class="card">` y metian la tabla
directo adentro: sin `card-body` la tabla toca los bordes de la tarjeta, y sin
`table-responsive` se desborda en pantallas chicas en vez de hacer scroll propio.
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

APERTURA = re.compile(
    r'( *)<div class="card">\s*<table class="([^"]*)">')
# Solo el cierre pegado en la MISMA linea: `</table></div>`. Un `</table>` suelto
# seguido de un `</div>` en otra linea pertenece a una tabla ya anidada.
CIERRE = re.compile(r'( *)</table></div>')


def envolver(texto):
    def _abre(m):
        sangria, clases = m.group(1), m.group(2)
        return ('{s}<div class="card">\n'
                '{s}    <div class="card-body">\n'
                '{s}        <div class="table-responsive">\n'
                '{s}            <table class="{c}">').format(s=sangria, c=clases)

    def _cierra(m):
        sangria = m.group(1)
        return ('{s}    </table>\n'
                '{s}        </div>\n'
                '{s}    </div>\n'
                '{s}</div>').format(s=sangria)

    nuevo, abiertas = APERTURA.subn(_abre, texto)
    if not abiertas:
        return texto, 0
    nuevo, cerradas = CIERRE.subn(_cierra, nuevo)
    if abiertas != cerradas:
        raise SystemExit(
            'aperturas ({}) y cierres ({}) no coinciden: revisar a mano'.format(
                abiertas, cerradas))
    return nuevo, abiertas


def main():
    total = 0
    for carpeta in CARPETAS:
        for base, _dirs, archivos in os.walk(carpeta):
            for nombre in sorted(archivos):
                if not nombre.endswith('.html'):
                    continue
                ruta = os.path.join(base, nombre)
                original = io.open(ruta, encoding='utf-8').read()
                texto, cuantas = envolver(original)
                if not cuantas or texto == original:
                    continue
                io.open(ruta, 'w', encoding='utf-8').write(texto)
                total += cuantas
                print('  {:<46} {} tabla(s)'.format(
                    os.path.relpath(ruta, BASE), cuantas))
    print('  {} tabla(s) envuelta(s)'.format(total))
    return 0


if __name__ == '__main__':
    sys.exit(main())
