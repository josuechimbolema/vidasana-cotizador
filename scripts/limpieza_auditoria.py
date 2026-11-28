# -*- coding: utf-8 -*-
"""Vacia la auditoria y los logs de la base, y trunca los archivos de logs/.

Pensado para dejar el entorno de desarrollo limpio antes de empezar a probar en serio:
la auditoria heredada es del producto anterior y solo estorba al revisar.

NO toca usuarios, ni catalogo, ni configuracion.

Uso:
    python scripts/limpieza_auditoria.py --dry-run
    python scripts/limpieza_auditoria.py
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

from django.contrib.admin.models import LogEntry

from seguridad.models import AudiUsuarioTabla, CronLogEjecucion, ErrorLog, SessionUser

MODELOS = [
    ('Auditoría de usuarios', AudiUsuarioTabla),
    ('Log de errores', ErrorLog),
    ('Log de ejecución de crons', CronLogEjecucion),
    ('Sesiones de usuario', SessionUser),
    ('Historial del admin de Django', LogEntry),
]

parser = argparse.ArgumentParser()
parser.add_argument('--dry-run', action='store_true', help='solo informa, no borra')
parser.add_argument('--conservar-archivos', action='store_true',
                    help='no truncar los .log de la carpeta logs/')
args = parser.parse_args()

for etiqueta, Modelo in MODELOS:
    cuantas = Modelo.objects.count()
    if args.dry_run:
        print('  %-34s %d filas' % (etiqueta, cuantas))
        continue
    Modelo.objects.all().delete()
    print('  %-34s %d borradas -> %d' % (etiqueta, cuantas, Modelo.objects.count()))

if not args.conservar_archivos:
    carpeta = BASE_DIR / 'logs'
    if carpeta.exists():
        for archivo in sorted(carpeta.glob('*.log')):
            tam = archivo.stat().st_size
            if args.dry_run:
                print('  archivo %-26s %.1f KB' % (archivo.name, tam / 1024.0))
                continue
            archivo.write_text('', encoding='utf-8')
            print('  archivo %-26s vaciado (tenia %.1f KB)' % (archivo.name, tam / 1024.0))

print('\nOK' if not args.dry_run else '\n--dry-run: no se modifico nada.')
