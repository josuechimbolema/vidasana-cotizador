# -*- coding: utf-8 -*-
"""Siembra el catalogo de asistencia medica desde el export de produccion.

Origen: seed_data/catalogo_am_produccion.json, sacado en modo solo-lectura de la base
`broktech` (esquema public). Solo trae CATALOGO: aseguradoras, planes, coberturas,
tarifas, plan dental, procedimientos y reglas del motor. Las cotizaciones y emisiones NO
se traen: de esas se porto el modelo, no los datos.

Conserva los ids de origen, asi que las FKs entre tablas del catalogo se resuelven solas y
el archivo se puede reejecutar sin duplicar.

Columnas que se descartan a proposito:
  - schema_origen_id: era la FK al `tenant.Schema` de mgaseguros. El catalogo es GLOBAL,
    asi que aca no corresponde a ninguna empresa.
  - usuario_creacion_id / usuario_modificacion_id: apuntan a usuarios de la otra base.
  - hora_registro: en este repo `fecha_registro` ya es DateTimeField.
  - logo / logo_blanco / foto: son rutas a archivos que viven en el media de produccion.
    Se informan al final para que se suban a mano.

Uso:
    python scripts/seed_catalogo_am.py --dry-run
    python scripts/seed_catalogo_am.py
"""
import argparse
import json
import os
import sys
from pathlib import Path

import django

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')
django.setup()

from django.db import transaction

from cotizador_am.models import (AseguradoraAM, CoberturaPlanAM, PlanAM, PlanDentalAM,
                                 ProcedimientoDentalAM, ReglaRecomendacionAM, TarifaAM)

DESCARTAR = {'schema_origen_id', 'usuario_creacion_id', 'usuario_modificacion_id',
             'hora_registro', 'fecha_registro', 'fecha_modificacion'}

ARCHIVOS = {'logo', 'logo_blanco', 'foto'}

# Orden de carga: cada tabla solo depende de las anteriores.
PLAN = [
    ('cotizador_am_aseguradoraam', AseguradoraAM),
    ('cotizador_am_plandentalam', PlanDentalAM),
    ('cotizador_am_planam', PlanAM),
    ('cotizador_am_coberturaplanam', CoberturaPlanAM),
    ('cotizador_am_tarifaam', TarifaAM),
    ('cotizador_am_procedimientodentalam', ProcedimientoDentalAM),
    ('cotizador_am_reglarecomendacionam', ReglaRecomendacionAM),
]

parser = argparse.ArgumentParser()
parser.add_argument('--dry-run', action='store_true', help='solo informa, no escribe')
parser.add_argument('--origen', default=str(BASE_DIR / 'seed_data' / 'catalogo_am_produccion.json'))
args = parser.parse_args()

ruta = Path(args.origen)
if not ruta.exists():
    print('No existe el export:', ruta)
    raise SystemExit(1)

datos = json.loads(ruta.read_text(encoding='utf-8'))
print('Export generado el', datos.get('generado'), '|', datos.get('origen'))

archivos_pendientes = []
resumen = []

with transaction.atomic():
    for tabla, Modelo in PLAN:
        bloque = datos['catalogo'].get(tabla)
        if not bloque:
            print('  %-42s NO viene en el export' % tabla)
            continue

        campos_modelo = {f.attname for f in Modelo._meta.fields}
        creados = actualizados = 0

        for fila in bloque['filas']:
            valores = {}
            for clave, valor in fila.items():
                if clave in DESCARTAR or clave == 'id':
                    continue
                if clave not in campos_modelo:
                    continue
                if clave in ARCHIVOS and valor:
                    archivos_pendientes.append('%s #%s %s = %s' % (tabla, fila['id'], clave, valor))
                    continue
                valores[clave] = valor

            obj, creado = Modelo.objects.update_or_create(pk=fila['id'], defaults=valores)
            creados += 1 if creado else 0
            actualizados += 0 if creado else 1

        resumen.append((Modelo.__name__, creados, actualizados, Modelo.objects.count()))
        print('  %-30s creados=%-5d actualizados=%-5d total=%d'
              % (Modelo.__name__, creados, actualizados, Modelo.objects.count()))

    if args.dry_run:
        print('\n--dry-run: se revierte todo.')
        transaction.set_rollback(True)

if archivos_pendientes:
    print('\nImagenes que quedaron sin traer (viven en el media de produccion):')
    for linea in archivos_pendientes:
        print('  ', linea)
    print('  -> subirlas desde el panel cuando exista el CRUD del catalogo.')

print('\nOK' if not args.dry_run else '\nOK (simulacion)')
