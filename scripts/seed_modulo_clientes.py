# -*- coding: utf-8 -*-
"""Registra en el sidebar el mantenimiento de clientes de asistencia medica.

Crea (o actualiza) el `Modulo` de /cotimedica/admin/clientes/, lo mete en la
seccion «Asistencia Medica» y se lo asigna a los roles que ya manejan
cotizaciones. El asesor entra tambien: dentro de su dominio la vista se acota
sola por `tenant_origen`, asi que ve unicamente a los clientes que entraron por
su portal.

Idempotente: se identifica por `url`, reejecutarlo no duplica nada.

Uso:
    python scripts/seed_modulo_clientes.py --dry-run
    python scripts/seed_modulo_clientes.py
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
URL = '/cotimedica/admin/clientes/'
NOMBRE = 'Clientes'
ICONO = 'fas fa-address-book'
ORDEN = 6
ROLES_CON_ACCESO = ['Administrador', 'Asesor']

parser = argparse.ArgumentParser()
parser.add_argument('--dry-run', action='store_true', help='solo informa, no escribe')
args = parser.parse_args()

with transaction.atomic():
    modulo, creado = Modulo.objects.update_or_create(
        url=URL,
        defaults={'nombre': NOMBRE, 'icono': ICONO, 'orden': ORDEN, 'status': True},
    )
    print('  %-6s %-40s %s' % ('nuevo' if creado else 'ok', URL, NOMBRE))

    seccion = ModuloGrupo.objects.filter(nombre=SECCION).first()
    if seccion is None:
        print('  [!] No existe la seccion %s — corra antes scripts/seed_modulos_am.py' % SECCION)
    else:
        seccion.modulos.add(modulo)
        print('  seccion %s -> %d urls' % (SECCION, seccion.modulos.count()))

    for nombre_rol in ROLES_CON_ACCESO:
        grupo = Group.objects.filter(name=nombre_rol).first()
        if grupo is None:
            print('  [!] No existe el rol %s' % nombre_rol)
            continue
        permisos, _ = GroupModulo.objects.get_or_create(group=grupo)
        permisos.modulos.add(modulo)
        print('  rol %-16s -> %d urls' % (nombre_rol, permisos.modulos.count()))

    if args.dry_run:
        transaction.set_rollback(True)
        print('Simulacion: nada se guardo.')
    else:
        print('Listo.')
