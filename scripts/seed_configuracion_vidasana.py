# -*- coding: utf-8 -*-
"""Deja la Configuracion del sitio con la identidad de VidaSana.

La fila venia del producto anterior ("MOODLE ASSISTANT AI" / Exducere). VidaSana es un
sistema para brokers de asistencia medica: cotizacion, emision y seguimiento de cartera.

Los textos alimentan el <title>, las meta del sitio publico, la marca del panel y el pie de
los correos. Solo pisa los campos de identidad; no toca logos, favicon ni parametros tecnicos.

Idempotente. Uso:
    python scripts/seed_configuracion_vidasana.py --dry-run
    python scripts/seed_configuracion_vidasana.py
"""
import argparse
import os
import sys
from pathlib import Path

import django

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')
django.setup()

from seguridad.models import Configuracion

# Solo identidad y textos. Los datos de contacto (email, web, telefono, direccion) NO se tocan:
# siguen siendo los del producto anterior y hay que cargarlos a mano en /seguridad/configuracion/
# con los reales de VidaSana. Inventarlos seria peor que dejarlos visiblemente viejos.
TEXTOS = {
    'nombre_empresa': 'VidaSana',
    'alias': 'VidaSana',
    'titulo': 'VidaSana — Portal de cotizacion y emision',
    'descripcion': 'Portal para brokers de asistencia medica: cotiza planes, emite en linea y '
                   'gestiona tu cartera con tarifas siempre vigentes.',
}

parser = argparse.ArgumentParser()
parser.add_argument('--dry-run', action='store_true', help='solo informa, no modifica')
args = parser.parse_args()

confi = Configuracion.get_instancia()
if not confi.pk:
    print('No hay fila de Configuracion. Crearla primero desde /admin/seguridad/configuracion/add/')
    raise SystemExit(1)

cambios = []
for campo, valor in TEXTOS.items():
    actual = getattr(confi, campo)
    if actual != valor:
        cambios.append((campo, actual, valor))

if not cambios:
    print('Sin cambios: la configuracion ya dice VidaSana.')
    raise SystemExit(0)

for campo, actual, valor in cambios:
    print('  %-20s %r -> %r' % (campo, actual, valor))

if args.dry_run:
    print('\n--dry-run: no se modifico nada.')
    raise SystemExit(0)

for campo, _, valor in cambios:
    setattr(confi, campo, valor)
confi.save()
print('OK - %d campos actualizados' % len(cambios))
