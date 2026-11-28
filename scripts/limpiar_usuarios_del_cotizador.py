# -*- coding: utf-8 -*-
"""Borra los `Usuario` que el cotizador viejo creaba para cada persona que cotizaba.

Hasta la tabla `cotizador_am.Cliente`, quien pedia una cotizacion en el portal
quedaba dado de alta como `Usuario` con `set_unusable_password()`. Ya no: el
cliente es una tabla propia, y esas cuentas no representan a nadie que entre al
sistema.

Candidato = usuario NO superusuario, NO staff, SIN grupos, con contrasena
inutilizable (habilitado o no) y sin nada colgando (se verifica con el `Collector` de Django antes
de tocar la fila: si arrastrara cualquier otro registro, se salta).

Idempotente: la segunda corrida no encuentra candidatos.

Uso:
    python scripts/limpiar_usuarios_del_cotizador.py --dry-run
    python scripts/limpiar_usuarios_del_cotizador.py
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

from django.db import router, transaction
from django.db.models.deletion import Collector

from autenticacion.models import Usuario


def candidatos():
    # Sin filtrar por `status`: los que ya estaban inhabilitados son igual de
    # fantasmas, y dejarlos solo conserva la cedula ocupando el `username`.
    qs = Usuario.objects.filter(
        is_superuser=False, is_staff=False, groups__isnull=True,
    ).distinct().order_by('pk')
    return [u for u in qs if not u.has_usable_password()]


def arrastra(usuario):
    """Modelos y cantidades que se borrarian junto al usuario (sin contarlo a el)."""
    collector = Collector(using=router.db_for_write(Usuario))
    collector.collect([usuario])
    otros = []
    for modelo, objetos in collector.data.items():
        cantidad = len(objetos) - (1 if modelo is Usuario else 0)
        if cantidad > 0:
            otros.append('{} x{}'.format(modelo.__name__, cantidad))
    return otros


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()

    encontrados = candidatos()
    if not encontrados:
        print('No hay usuarios del cotizador viejo para borrar.')
        return

    borrados = saltados = 0
    with transaction.atomic():
        for usuario in encontrados:
            otros = arrastra(usuario)
            etiqueta = '{} · {} · {}'.format(
                usuario.pk, usuario.documento or 's/documento',
                usuario.get_full_name() or usuario.username)
            if otros:
                print('  [saltado] {} — arrastraria {}'.format(etiqueta, ', '.join(otros)))
                saltados += 1
                continue
            if args.dry_run:
                print('  [dry-run] borraria {}'.format(etiqueta))
            else:
                usuario.delete()
                print('  borrado {}'.format(etiqueta))
            borrados += 1
        if args.dry_run:
            transaction.set_rollback(True)

    print('{}: {} usuario(s), {} saltado(s).'.format(
        'Simulacion' if args.dry_run else 'Listo', borrados, saltados))


if __name__ == '__main__':
    main()
