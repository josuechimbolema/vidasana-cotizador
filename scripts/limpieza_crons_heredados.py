# -*- coding: utf-8 -*-
"""Deja en /seguridad/crons/ solo las tareas que este repo puede ejecutar.

De las 11 filas heredadas, 10 apuntan a `cron_jobs/*.py` o a comandos de manage.py que
NO existen en el proyecto (el directorio `cron_jobs/` se fue con las apps de IA). Un cron
que no puede ejecutarse solo llena el historial de fallos y confunde el panel.

Se conserva la unica tarea con respaldo real en el repo:
`seguridad/management/commands/backup_bd.py`.

Respalda lo retirado en backups/crons_heredados_<ts>.json (recargable con loaddata).
Idempotente: reejecutarlo no cambia nada.

Uso:
    python scripts/limpieza_crons_heredados.py --dry-run
    python scripts/limpieza_crons_heredados.py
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
from django.db import transaction

from seguridad.models import CronLogEjecucion, TareaCron

COMANDOS_QUE_SE_QUEDAN = ['backup_bd']

parser = argparse.ArgumentParser()
parser.add_argument('--dry-run', action='store_true', help='solo informa, no modifica')
args = parser.parse_args()

vivos = set()
for comando in COMANDOS_QUE_SE_QUEDAN:
    vivos.update(TareaCron.objects.filter(comando__icontains=comando)
                 .values_list('pk', flat=True))

sobran = TareaCron.objects.exclude(pk__in=vivos)
# CronLogEjecucion no tiene FK a TareaCron: se relaciona por el texto `proceso`, que guarda
# el nombre (o la clave) de la tarea. Se retira el historial de todo lo que no sea backup.
nombres_vivos = list(TareaCron.objects.filter(pk__in=vivos).values_list('nombre', flat=True))
claves_vivas = list(TareaCron.objects.filter(pk__in=vivos).values_list('clave', flat=True))
historial = CronLogEjecucion.objects.exclude(proceso__in=nombres_vivos + claves_vivas)

print('Se conservan:')
for t in TareaCron.objects.filter(pk__in=vivos):
    print('   ', t.pk, t.nombre, '->', t.comando)
print('Se retiran (%d tareas, %d ejecuciones registradas):' % (sobran.count(), historial.count()))
for t in sobran:
    print('   ', t.pk, t.nombre, '->', t.comando)

if args.dry_run:
    print('\n--dry-run: no se modifico nada.')
    raise SystemExit(0)

if not sobran.exists() and not historial.exists():
    print('Nada que retirar.')
    raise SystemExit(0)

ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
ruta = BASE_DIR / 'backups' / ('crons_heredados_%s.json' % ts)
objs = list(sobran) + list(historial)
ruta.write_text(serializers.serialize('json', objs, indent=1), encoding='utf-8')
print('Respaldo ->', ruta.name, '(%d objetos)' % len(objs))

with transaction.atomic():
    print('  historial retirado:', historial.delete())
    print('  tareas retiradas:', sobran.delete())

print('OK - quedan %d tareas programadas' % TareaCron.objects.count())
