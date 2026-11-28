"""Parte `backcotizador/settings.py` en un paquete de modulos, sin cambiar una linea.

El archivo pasaba de 400 lineas y habia que buscar cada cosa a ojo. Se corta por
temas y `settings/__init__.py` los importa EN EL MISMO ORDEN en que estaban, que es
lo unico que importa: `credenciales.json` se lee antes que el bloque de seguridad,
y `DEBUG` tiene que existir antes de STATIC y del endurecimiento.

El contenido se mueve tal cual: este script no reescribe nada, solo reparte.
"""
import io
import os
import shutil
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORIGEN = os.path.join(BASE, 'backcotizador', 'settings.py')
DESTINO = os.path.join(BASE, 'backcotizador', 'settings')

# (archivo, titulo, primera linea, ultima linea) — 1-indexado, ambas inclusive.
PARTES = (
    ('base.py', 'Rutas, credenciales.json y banderas del entorno', 1, 128),
    ('aplicaciones.py', 'Apps instaladas y middlewares', 129, 154),
    ('plantillas.py', 'Templates, WSGI y archivos estaticos', 155, 174),
    ('base_datos.py', 'Base de datos', 175, 192),
    ('autenticacion.py', 'Contrasenas, sesion, idioma y usuario', 193, 224),
    ('estaticos.py', 'Estaticos, media y varios de Django', 225, 261),
    ('cors.py', 'CORS, CSRF y cabeceras', 262, 320),
    ('cache.py', 'Cache', 321, 339),
    ('registro.py', 'Logging', 340, None),
)

CABECERA = '''"""{titulo}.

Parte de `backcotizador/settings/`. El orden de importacion lo fija `__init__.py`.
"""
'''

INIT = '''"""Configuracion del proyecto, repartida por temas.

El orden de los imports NO es decorativo: `base` lee credenciales.json y define
DEBUG y WINDOWS, de los que dependen el resto. Cambiarlo rompe el arranque.

    base           rutas, credenciales.json, DEBUG, correo, endurecimiento
    aplicaciones   INSTALLED_APPS (ver core/apps_instaladas.py) y MIDDLEWARE
    plantillas     TEMPLATES y WSGI
    base_datos     DATABASES
    autenticacion  validadores de clave, sesion, idioma, AUTH_USER_MODEL
    estaticos      STATIC, MEDIA y varios de Django
    cors           CORS, CSRF y cabeceras
    cache          CACHES
    registro       LOGGING
"""
from .base import *          # noqa: F401,F403
from .aplicaciones import *  # noqa: F401,F403
from .plantillas import *    # noqa: F401,F403
from .base_datos import *    # noqa: F401,F403
from .autenticacion import * # noqa: F401,F403
from .estaticos import *     # noqa: F401,F403
from .cors import *          # noqa: F401,F403
from .cache import *         # noqa: F401,F403
from .registro import *      # noqa: F401,F403
'''

# Cada modulo necesita lo que su bloque usa y ya no hereda por estar en el mismo archivo.
IMPORTS_EXTRA = {
    'aplicaciones.py': '',
    'plantillas.py': 'import os\n\nfrom .base import BASE_DIR\n',
    'base_datos.py': 'from .base import BD_HOST, BD_NOMBRE, BD_PASS, BD_PORT, BD_USER\n',
    'autenticacion.py': '',
    'estaticos.py': 'import os\nfrom pathlib import Path\n\nfrom .base import BASE_DIR, DEBUG\n',
    'cors.py': '',
    'cache.py': '',
    'registro.py': 'import os\n\nfrom .base import BASE_DIR\n',
}


def main():
    if not os.path.exists(ORIGEN):
        raise SystemExit('ya esta separado: no existe settings.py')

    lineas = io.open(ORIGEN, encoding='utf-8').read().split('\n')
    os.makedirs(DESTINO, exist_ok=True)

    for archivo, titulo, desde, hasta in PARTES:
        fin = len(lineas) if hasta is None else hasta
        cuerpo = '\n'.join(lineas[desde - 1:fin]).strip('\n')
        texto = CABECERA.format(titulo=titulo)
        extra = IMPORTS_EXTRA.get(archivo, '')
        if extra:
            texto += extra
        texto += '\n' + cuerpo + '\n'
        io.open(os.path.join(DESTINO, archivo), 'w', encoding='utf-8').write(texto)
        print('  {:<20} lineas {}-{}'.format(archivo, desde, fin))

    io.open(os.path.join(DESTINO, '__init__.py'), 'w', encoding='utf-8').write(INIT)
    shutil.move(ORIGEN, ORIGEN + '.bak')
    print('  settings.py -> settings/ ({} modulos). El original queda como .bak'.format(
        len(PARTES)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
