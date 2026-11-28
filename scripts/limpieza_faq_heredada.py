# -*- coding: utf-8 -*-
"""Vacia el contenido de /faq/ heredado del producto anterior.

`public.ConocimientoProducto` alimenta la pagina publica de preguntas frecuentes. El modelo
y la pagina se quedan --sirven igual para el cotizador--, pero las 77 filas cargadas
describen la plataforma de IA para Moodle ("como potencia a mis docentes", planes de
creditos, aulas): nada de eso aplica y publicarlo confunde al visitante.

Respalda lo retirado en backups/faq_producto_anterior_<ts>.json (recargable con loaddata).
Idempotente.

Uso:
    python scripts/limpieza_faq_heredada.py --dry-run
    python scripts/limpieza_faq_heredada.py
"""
import argparse
import datetime
import os
import sys
from pathlib import Path

import django

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')
django.setup()

from django.core import serializers

from public.models import ConocimientoProducto

parser = argparse.ArgumentParser()
parser.add_argument('--dry-run', action='store_true', help='solo informa, no modifica')
args = parser.parse_args()

qs = ConocimientoProducto.objects.all()
print('FAQ cargadas: %d' % qs.count())
for fila in qs[:5]:
    print('   -', fila.pregunta)
if qs.count() > 5:
    print('   ... y %d mas' % (qs.count() - 5))

if args.dry_run:
    print('\n--dry-run: no se modifico nada.')
    raise SystemExit(0)

if not qs.exists():
    print('Nada que retirar.')
    raise SystemExit(0)

ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
ruta = BASE_DIR / 'backups' / ('faq_producto_anterior_%s.json' % ts)
ruta.write_text(serializers.serialize('json', qs, indent=1), encoding='utf-8')
print('Respaldo ->', ruta.name)

print('Retiradas:', qs.delete())
print('OK - /faq/ queda vacia, lista para cargar las preguntas del cotizador')
