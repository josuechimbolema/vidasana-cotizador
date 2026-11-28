"""Pasa las llamadas a modales de la API de jQuery (Bootstrap 4) a la de Bootstrap 5.

Bootstrap 5 **elimino el plugin de jQuery**: `$('#x').modal('show')` no hace nada y
no tira error, asi que la pantalla se queda como estaba. Sintoma tipico: se hace clic
en Editar, el servidor devuelve el formulario en 200 y no pasa nada — parece que el
registro estuviera bloqueado.

    $('#x').modal({backdrop:'static'}).modal('show')
    -> new bootstrap.Modal(document.getElementById('x'), {backdrop:'static'}).show()

    $('.modal').modal('hide')
    -> se cierra la instancia de cada modal abierto
"""
import io
import os
import re
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CARPETAS = (
    os.path.join(BASE, 'templates'),
    os.path.join(BASE, 'static'),
)

REGLAS = (
    # Con opciones y show encadenado.
    (re.compile(r"\$\(['\"]#([\w-]+)['\"]\)\.modal\(\{([^}]*)\}\)\.modal\(['\"]show['\"]\)"),
     r"new bootstrap.Modal(document.getElementById('\1'), {\2}).show()"),
    # Solo show.
    (re.compile(r"\$\(['\"]#([\w-]+)['\"]\)\.modal\(['\"]show['\"]\)"),
     r"new bootstrap.Modal(document.getElementById('\1')).show()"),
    # Solo hide, por id.
    (re.compile(r"\$\(['\"]#([\w-]+)['\"]\)\.modal\(['\"]hide['\"]\)"),
     r"bootstrap.Modal.getInstance(document.getElementById('\1'))?.hide()"),
    # hide sobre todos los modales abiertos.
    (re.compile(r"\$\(['\"]\.modal['\"]\)\.modal\(['\"]hide['\"]\)"),
     r"document.querySelectorAll('.modal.show').forEach("
     r"function (m) { bootstrap.Modal.getInstance(m)?.hide(); })"),
)


def main():
    total, tocados = 0, 0
    for carpeta in CARPETAS:
        for base, _dirs, archivos in os.walk(carpeta):
            for nombre in sorted(archivos):
                if not nombre.endswith(('.html', '.js')):
                    continue
                ruta = os.path.join(base, nombre)
                original = io.open(ruta, encoding='utf-8', errors='ignore').read()
                if '.modal(' not in original:
                    continue
                texto, cuantas = original, 0
                for patron, destino in REGLAS:
                    texto, n = patron.subn(destino, texto)
                    cuantas += n
                if not cuantas:
                    continue
                io.open(ruta, 'w', encoding='utf-8').write(texto)
                total += cuantas
                tocados += 1
                print('  {:<50} {} llamada(s)'.format(
                    os.path.relpath(ruta, BASE), cuantas))
    print('  {} archivo(s), {} llamada(s) convertida(s)'.format(tocados, total))
    return 0


if __name__ == '__main__':
    sys.exit(main())
