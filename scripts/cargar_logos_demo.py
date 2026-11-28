# -*- coding: utf-8 -*-
"""Carga los logos de las aseguradoras DEMO.

Los logos son ficticios (no son marcas reales) y están en scripts/logos_demo/.
Se guardan en el campo `logo` de cada aseguradora, igual que si se subieran desde
el catálogo del administrador. Después salen en el cotizador, en la emisión y en
la portada y los títulos del contrato.

Uso:
    python scripts/cargar_logos_demo.py            # carga solo a las que no tienen logo
    python scripts/cargar_logos_demo.py --forzar   # reemplaza los logos existentes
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

from django.core.cache import caches  # noqa: E402
from django.core.files import File  # noqa: E402

from cotizador_am.models import AseguradoraAM  # noqa: E402

CARPETA = Path(__file__).resolve().parent / 'logos_demo'

LOGOS = {
    'DEMO Salud Andina': 'salud_andina.png',
    'DEMO Vida Plena': 'vida_plena.png',
    'DEMO Medicuidar': 'medicuidar.png',
    'DEMO Bienestar Total': 'bienestar_total.png',
}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--forzar', action='store_true', help='reemplaza los logos que ya existen')
    args = parser.parse_args()

    campo = AseguradoraAM._meta.get_field('logo')
    cargados = 0
    for nombre, archivo in LOGOS.items():
        aseg = AseguradoraAM.objects.filter(nombre=nombre).first()
        if aseg is None:
            print(f'  [!] no existe la aseguradora "{nombre}": corra antes seed_catalogo_demo.py')
            continue
        if aseg.logo and not args.forzar:
            print(f'  ok      {nombre}: ya tiene logo ({aseg.logo.name})')
            continue
        ruta = CARPETA / archivo
        if not ruta.exists():
            print(f'  [!] falta el archivo {ruta}')
            continue
        with open(ruta, 'rb') as f:
            destino = campo.generate_filename(aseg, archivo)
            guardado = campo.storage.save(destino, File(f))
        # update() en vez de save(): no pasa por la lógica de auditoría del modelo.
        AseguradoraAM.objects.filter(pk=aseg.pk).update(logo=guardado)
        cargados += 1
        print(f'  cargado {nombre} -> {guardado}')

    try:
        caches['catalogos'].clear()
        print('  cache de catalogos limpia')
    except Exception:
        pass
    print(f'Listo: {cargados} logo(s) cargado(s).')


if __name__ == '__main__':
    main()
