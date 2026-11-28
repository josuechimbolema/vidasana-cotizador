# -*- coding: utf-8 -*-
"""Registra /seguridad/tenants/ en el sidebar, junto a Empresas.

Idempotente: se identifica por `url`, asi que reejecutarlo no duplica nada.
"""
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

URL = '/seguridad/tenants/'
SECCION = 'Sistemas'

with transaction.atomic():
    modulo, creado = Modulo.objects.update_or_create(
        url=URL,
        defaults={'nombre': 'Tenants', 'icono': 'fas fa-sitemap', 'orden': 6,
                  'status': True},
    )
    print('  %-6s %-30s Tenants' % ('nuevo' if creado else 'ok', URL))

    seccion = ModuloGrupo.objects.filter(nombre=SECCION).first()
    if seccion is None:
        print('  no existe la seccion %s' % SECCION)
    else:
        seccion.modulos.add(modulo)
        print('  seccion %s -> %d urls' % (SECCION, seccion.modulos.count()))

    grupo = Group.objects.filter(name='Administrador').first()
    if grupo is not None:
        gm = GroupModulo.objects.filter(group=grupo).first() or GroupModulo(group=grupo)
        gm.save()
        gm.modulos.add(modulo)
        print('  rol Administrador -> %d urls' % gm.modulos.count())
