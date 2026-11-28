"""Deja los headers de los modales como el tema original (docs/template/dist/ui-modals.html).

El tema los escribe asi:

    <div class="modal-header">
        <h6 class="modal-title m-0">...</h6>
        <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
    </div>

Dos cosas venian mal de mgaseguros: el `×` literal DENTRO del boton (Bootstrap 5 ya dibuja el
aspa por CSS, asi que se veia doble) y los titulos en h4/h5 con font-size inline.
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

# El aspa literal sobra: Bootstrap 5 la pinta.
BOTON_CON_ASPA = re.compile(
    r'(<button[^>]*class="btn-close"[^>]*>)\s*(?:&times;|×|x|X)?\s*</button>', re.S)

# aria-hidden no corresponde en un boton operable; el tema usa aria-label.
ARIA = re.compile(r'(<button[^>]*class="btn-close"[^>]*?)\s*aria-hidden="true"')

TITULO = re.compile(
    r'<h[45] class="modal-title"((?:(?!>)[^>])*)>', re.S)

ESTILO_INLINE = re.compile(r'\s*style="font-size:\s*\d+px;?"')


def alinear(texto):
    texto = BOTON_CON_ASPA.sub(r'\1</button>', texto)
    texto = ARIA.sub(r'\1', texto)

    def _titulo(m):
        atributos = ESTILO_INLINE.sub('', m.group(1))
        return '<h6 class="modal-title m-0"%s>' % atributos

    texto = TITULO.sub(_titulo, texto)
    texto = re.sub(r'</h[45]>(\s*<button[^>]*class="btn-close")', r'</h6>\1', texto)
    # Y el cierre del titulo cuando el boton no viene pegado.
    texto = re.sub(r'(<h6 class="modal-title m-0"[^>]*>(?:(?!</h[456]>).)*?)</h[45]>',
                   r'\1</h6>', texto, flags=re.S)

    texto = re.sub(r'(<button type="button" class="btn-close" data-bs-dismiss="modal")>',
                   r'\1 aria-label="Close">', texto)
    texto = texto.replace('aria-label="Close" aria-label="Close"', 'aria-label="Close"')
    return texto


def main():
    tocados = 0
    for carpeta in CARPETAS:
        for base, _dirs, archivos in os.walk(carpeta):
            for nombre in sorted(archivos):
                if not nombre.endswith('.html'):
                    continue
                ruta = os.path.join(base, nombre)
                original = io.open(ruta, encoding='utf-8').read()
                if 'modal-title' not in original and 'btn-close' not in original:
                    continue
                texto = alinear(original)
                if texto == original:
                    continue
                io.open(ruta, 'w', encoding='utf-8').write(texto)
                cambios = sum(1 for a, b in zip(original.split('\n'), texto.split('\n')) if a != b)
                tocados += 1
                print('  {:<46} {} lineas'.format(os.path.relpath(ruta, BASE), cambios))
    print('  {} archivo(s)'.format(tocados))
    return 0


if __name__ == '__main__':
    sys.exit(main())
