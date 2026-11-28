# -*- coding: utf-8 -*-
"""Descarga las imagenes del catalogo AM desde el media de produccion y las asigna.

`seed_catalogo_am.py` trae las FILAS del catalogo pero no los archivos: logos de
aseguradora y fotos de plan viven en el disco del servidor, no en la base. Este script
los baja por HTTP a `media/` respetando la misma ruta relativa y deja el campo apuntando
ahi, de modo que las pantallas los muestren igual que en produccion.

Es idempotente: si el archivo ya esta en media y el campo apunta a el, no vuelve a bajarlo.
Si una imagen no esta en produccion (404) se informa y se sigue: la fila queda sin imagen,
que es exactamente como estaba antes.

Uso:
    python scripts/descargar_imagenes_catalogo_am.py --dry-run
    python scripts/descargar_imagenes_catalogo_am.py
    python scripts/descargar_imagenes_catalogo_am.py --base https://otro-dominio/media/
"""
import argparse
import os
import sys
from pathlib import Path
from urllib.parse import quote

import django
import requests

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')
django.setup()

from cotizador_am.models import AseguradoraAM, PlanAM

# Rutas tal como las tiene produccion, sacadas del export del catalogo.
IMAGENES = {
    (AseguradoraAM, 1, 'logo'): 'cotizador_am/aseguradoras/lg_vida_1.png',
    (AseguradoraAM, 1, 'logo_blanco'): 'cotizador_am/aseguradoras/lg_vida_1_GxHEcLT.png',
    (AseguradoraAM, 2, 'logo'): 'cotizador_am/aseguradoras/logo-privilegio.png',
    (PlanAM, 1, 'foto'): 'cotizador_am/planes/proteccion10000_1.png',
    (PlanAM, 2, 'foto'): 'cotizador_am/planes/Unico10000_1_7gFnl0Y.png',
    (PlanAM, 3, 'foto'): 'cotizador_am/planes/Predilecto20000_1_sox56sh.png',
    (PlanAM, 4, 'foto'): 'cotizador_am/planes/Magno30000_1.png',
    (PlanAM, 5, 'foto'): 'cotizador_am/planes/amimg_2317258290516013333.jpg',
    (PlanAM, 6, 'foto'): 'cotizador_am/planes/watermarked_img_5964073532808048524.png',
    (PlanAM, 7, 'foto'): 'cotizador_am/planes/am_50k.jpg',
    (PlanAM, 8, 'foto'): 'cotizador_am/planes/Magno30000_1.png',
}

parser = argparse.ArgumentParser()
parser.add_argument('--base', default='https://broktech.com.ec/media/',
                    help='URL base del media de produccion')
parser.add_argument('--dry-run', action='store_true', help='solo informa, no escribe')
args = parser.parse_args()

MEDIA = BASE_DIR / 'media'
base_url = args.base.rstrip('/') + '/'

bajados = reusados = fallidos = 0

for (Modelo, pk, campo), relativa in IMAGENES.items():
    obj = Modelo.objects.filter(pk=pk).first()
    if obj is None:
        print('  %-16s #%s no existe, se salta' % (Modelo.__name__, pk))
        continue

    destino = MEDIA / relativa
    url = base_url + quote(relativa)

    if destino.exists() and destino.stat().st_size > 0:
        estado = 'ya estaba'
        reusados += 1
    else:
        if args.dry_run:
            print('  %-16s #%s %-12s bajaria %s' % (Modelo.__name__, pk, campo, url))
            continue
        try:
            r = requests.get(url, timeout=30)
            r.raise_for_status()
        except Exception as e:
            print('  %-16s #%s %-12s FALLO %s -> %s'
                  % (Modelo.__name__, pk, campo, url, str(e)[:80]))
            fallidos += 1
            continue
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(r.content)
        estado = 'bajado %.1f KB' % (len(r.content) / 1024.0)
        bajados += 1

    if args.dry_run:
        continue

    if str(getattr(obj, campo) or '') != relativa:
        setattr(obj, campo, relativa)
        obj.save()
        estado += ', campo asignado'
    print('  %-16s #%s %-12s %s' % (Modelo.__name__, pk, campo, estado))

if args.dry_run:
    print('\n--dry-run: no se descargo ni se guardo nada.')
else:
    print('\nOK - %d bajadas, %d ya estaban, %d fallidas' % (bajados, reusados, fallidos))
