# -*- coding: utf-8 -*-
"""Registra en el sidebar las URLs de asistencia medica.

Crea (o actualiza) los `Modulo` de /cotizador-am/, los agrupa en una seccion propia
`ModuloGrupo` y se los asigna al rol Administrador. Idempotente: se identifica por `url`,
asi que reejecutarlo no duplica nada.

Uso:
    python scripts/seed_modulos_am.py --dry-run
    python scripts/seed_modulos_am.py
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

from django.contrib.auth.models import Group
from django.db import transaction

from seguridad.models import GroupModulo, Modulo, ModuloGrupo

SECCION = 'Asistencia Medica'
ICONO_SECCION = 'fas fa-notes-medical'

MODULOS = [
    ('/cotizador-am/aseguradoras/', 'Aseguradoras', 'fas fa-building-shield', 10),
    ('/cotizador-am/planes/', 'Planes', 'fas fa-clipboard-list', 20),
    ('/cotizador-am/coberturas/', 'Coberturas', 'fas fa-table-list', 30),
    ('/cotizador-am/tarifas/', 'Tarifas', 'fas fa-dollar-sign', 40),
    ('/cotizador-am/dental/', 'Planes dentales', 'fas fa-tooth', 50),
    ('/cotizador-am/reglas/', 'Reglas de recomendacion', 'fas fa-diagram-project', 60),
]

ROLES_CON_ACCESO = ['Administrador']

parser = argparse.ArgumentParser()
parser.add_argument('--dry-run', action='store_true', help='solo informa, no escribe')
args = parser.parse_args()

with transaction.atomic():
    modulos = []
    for url, nombre, icono, orden in MODULOS:
        modulo, creado = Modulo.objects.update_or_create(
            url=url,
            defaults={'nombre': nombre, 'icono': icono, 'orden': orden,
                      'status': True},
        )
        modulos.append(modulo)
        print('  %-6s %-40s %s' % ('nuevo' if creado else 'ok', url, nombre))

    prioridad = (ModuloGrupo.objects.exclude(nombre=SECCION)
                 .order_by('-prioridad').values_list('prioridad', flat=True).first() or 0) + 1
    seccion = ModuloGrupo.objects.filter(nombre=SECCION).first()
    if seccion is None:
        seccion = ModuloGrupo(nombre=SECCION, icono=ICONO_SECCION, prioridad=prioridad)
    seccion.icono = ICONO_SECCION
    seccion.status = True
    seccion.save()
    seccion.modulos.set(modulos)
    print('  seccion %s -> prioridad %s, %d urls' % (SECCION, seccion.prioridad, seccion.modulos.count()))

    for nombre_rol in ROLES_CON_ACCESO:
        grupo = Group.objects.filter(name=nombre_rol).first()
        if grupo is None:
            print('  rol %s no existe, se salta' % nombre_rol)
            continue
        gm = GroupModulo.objects.filter(group=grupo).first() or GroupModulo(group=grupo)
        gm.save()
        gm.modulos.add(*modulos)
        print('  rol %-16s -> %d urls en total' % (nombre_rol, gm.modulos.count()))

    if args.dry_run:
        print('\n--dry-run: se revierte todo.')
        transaction.set_rollback(True)

print('\nOK' if not args.dry_run else '\nOK (simulacion)')
