# -*- coding: utf-8 -*-
"""Deja una sola pantalla de usuarios en el sidebar.

Habia dos —«Administrativos» (/autenticacion/usuario/) y «Clientes»
(/autenticacion/personas/)— porque el rol vivia en `PerfilAdministrativo` /
`PerfilCliente`. Sin perfiles esa division no significa nada: quien entra al
sistema es un `Usuario` y lo que puede hacer lo dicen sus grupos.

Este script:
  1. renombra /autenticacion/usuario/ a «Usuarios»,
  2. le pasa los roles que tenia la pantalla de clientes (para no dejar sin
     acceso a quien solo entraba por ahi),
  3. da de baja el modulo /autenticacion/personas/ y lo saca de las secciones,
     los permisos por grupo y los favoritos.

La URL vieja sigue respondiendo: `autenticacion/urls.py` la redirige.

Idempotente.

Uso:
    python scripts/unificar_modulo_usuarios.py --dry-run
    python scripts/unificar_modulo_usuarios.py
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

from django.db import transaction

from seguridad.models import GroupModulo, Modulo, ModuloFavorito, ModuloGrupo

URL_VIVA = '/autenticacion/usuario/'
URL_VIEJA = '/autenticacion/personas/'

parser = argparse.ArgumentParser()
parser.add_argument('--dry-run', action='store_true', help='solo informa, no escribe')
args = parser.parse_args()

with transaction.atomic():
    viva = Modulo.objects.filter(url=URL_VIVA).first()
    vieja = Modulo.objects.filter(url=URL_VIEJA).first()

    if viva is None:
        print('  [!] No existe %s' % URL_VIVA)
    else:
        viva.nombre = 'Usuarios'
        viva.icono = viva.icono or 'fas fa-users'
        viva.status = True
        viva.save()
        print('  %-40s -> «Usuarios»' % URL_VIVA)

    if vieja is None:
        print('  %s ya no esta en el sidebar.' % URL_VIEJA)
    elif viva is not None:
        for permisos in GroupModulo.objects.filter(modulos=vieja):
            permisos.modulos.add(viva)
            permisos.modulos.remove(vieja)
            print('  rol %-16s -> conserva el acceso por «Usuarios»' % permisos.group.name)

        for seccion in ModuloGrupo.objects.filter(modulos=vieja):
            seccion.modulos.add(viva)
            seccion.modulos.remove(vieja)
            print('  seccion %-28s -> queda solo «Usuarios»' % seccion.nombre)

        for favorito in ModuloFavorito.objects.filter(modulos=vieja):
            favorito.modulos.remove(vieja)
            print('  favorito de %s limpiado' % favorito.usuario)

        vieja.status = False
        vieja.save()
        print('  %-40s dado de baja' % URL_VIEJA)

    if args.dry_run:
        transaction.set_rollback(True)
        print('Simulacion: nada se guardo.')
    else:
        print('Listo.')
