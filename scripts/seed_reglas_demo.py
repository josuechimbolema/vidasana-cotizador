# -*- coding: utf-8 -*-
"""Reglas de recomendacion para los planes DEMO.

El motor (`recomendar_plan` en funciones_cotizador_am.py) recorre `ReglaRecomendacionAM`
por prioridad: gana la primera regla que coincide con el grupo (riesgo por edad, tipo de
familia, presupuesto, red, maxima proteccion). Si ninguna coincide, usa la `es_default`.
Sin ninguna regla, la cotizacion de grupo falla con "No hay reglas de recomendacion activas".

Reglas que se crean (un campo vacio = "cualquiera"):
  10  presupuesto economico            -> DEMO Medicuidar   . Plan Base
  20  quiere maxima proteccion         -> DEMO Bienestar Total . Plan Oro
  30  riesgo alto (mayor >50 anios)    -> DEMO Vida Plena   . Plan Premium
  40  familia (3 o mas)                -> DEMO Salud Andina . Plan Integral
  50  titular + 1                      -> DEMO Vida Plena   . Plan Clasico
  99  DEFAULT                          -> DEMO Salud Andina . Plan Integral

Idempotente (por nombre de la regla). Uso:
    python scripts/seed_reglas_demo.py --dry-run
    python scripts/seed_reglas_demo.py
    python scripts/seed_reglas_demo.py --borrar
"""
import argparse
import os
import sys
from decimal import Decimal
from pathlib import Path

import django

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')
django.setup()

from django.db import models, transaction  # noqa: E402

from cotizador_am.models import PlanAM, ReglaRecomendacionAM as Regla  # noqa: E402

SALTAR = {'id', 'usuario_creacion', 'usuario_modificacion', 'fecha_registro',
          'fecha_modificacion', 'status', 'tenant_origen'}

# (nombre unico, prioridad, codigo de plan, filtros, razon)
REGLAS = [
    ('DEMO Presupuesto economico', 10, 'DEMO-MC-BAS', {'budget_intent': 'economico'},
     'Buscas cuidar el presupuesto: el Plan Base de Medicuidar tiene la prima mas baja del catalogo.'),
    ('DEMO Maxima proteccion', 20, 'DEMO-BT-PLUS', {'wants_max_protection': True},
     'Quieres la maxima proteccion: el Plan Oro tiene la mayor suma asegurada y el menor deducible.'),
    ('DEMO Riesgo alto', 30, 'DEMO-VP-PLUS', {'riesgo': 'alto'},
     'En el grupo hay mayores de 50 anios: conviene la cobertura mas amplia del Plan Premium.'),
    ('DEMO Familia', 40, 'DEMO-SA-PLUS', {'fam': 'familia'},
     'Para una familia, el Plan Integral equilibra precio y cobertura para todos.'),
    ('DEMO Titular mas uno', 50, 'DEMO-VP-BAS', {'fam': 'titular_mas_uno'},
     'Para dos personas, el Plan Clasico da buena cobertura a un precio razonable.'),
    ('DEMO Por defecto', 99, 'DEMO-SA-PLUS', {'es_default': True},
     'Recomendacion general: el Plan Integral es el mas equilibrado del catalogo.'),
]


class DryRun(Exception):
    pass


def opciones(campo):
    f = Regla._meta.get_field(campo)
    vals = []
    for valor, etiqueta in (f.choices or []):
        if isinstance(etiqueta, (list, tuple)):
            vals += [v for v, _ in etiqueta]
        else:
            vals.append(valor)
    return vals


def validar(filtros):
    """Avisa si un valor no esta entre las opciones del campo (evita reglas que nunca matchean)."""
    for campo, valor in filtros.items():
        f = Regla._meta.get_field(campo)
        if f.choices and valor not in opciones(campo):
            raise SystemExit(f'El valor {valor!r} no es valido para {campo}. Opciones: {opciones(campo)}')


def completar(datos):
    """Campos de filtro no usados = vacio ('cualquiera'); obligatorios restantes con un valor valido."""
    vacios = {'riesgo': '', 'fam': '', 'budget_intent': '', 'network_preference': '',
              'wants_max_protection': None, 'es_default': False}
    for campo, valor in vacios.items():
        if campo in {f.name for f in Regla._meta.fields}:
            datos.setdefault(campo, valor)
    for f in Regla._meta.fields:
        if f.name in SALTAR or f.name in datos or isinstance(f, models.ForeignKey):
            continue
        if f.null or f.blank or f.has_default():
            continue
        if f.choices:
            datos[f.name] = opciones(f.name)[0]
        elif isinstance(f, models.BooleanField):
            datos[f.name] = False
        elif isinstance(f, models.IntegerField):
            datos[f.name] = 1
        elif isinstance(f, (models.DecimalField, models.FloatField)):
            datos[f.name] = Decimal('0')
        else:
            datos[f.name] = 'DEMO'
    return datos


def sembrar():
    for nombre, prioridad, codigo, filtros, razon in REGLAS:
        validar({k: v for k, v in filtros.items() if not isinstance(v, bool)})
        plan = PlanAM.objects.filter(codigo=codigo, status=True).first()
        if plan is None:
            print(f'  [!] no existe el plan {codigo}: corra antes seed_catalogo_demo.py')
            continue
        datos = completar({'nombre': nombre, 'plan': plan, 'razon': razon, 'prioridad': prioridad,
                           'status': True, **filtros})
        _, creada = Regla.objects.update_or_create(nombre=nombre, defaults=datos)
        etiqueta = ', '.join(f'{k}={v}' for k, v in filtros.items())
        print(f"  {'creada' if creada else 'ok    '}  p{prioridad:<3} {etiqueta:<28} -> {plan.nombre}")


def borrar():
    n = Regla.objects.filter(nombre__in=[r[0] for r in REGLAS]).delete()[0]
    n += Regla.objects.filter(plan__codigo__startswith='DEMO-').delete()[0]
    print(f'  reglas DEMO borradas: {n}')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--dry-run', action='store_true')
    p.add_argument('--borrar', action='store_true')
    args = p.parse_args()
    try:
        with transaction.atomic():
            borrar() if args.borrar else sembrar()
            if args.dry_run:
                raise DryRun()
    except DryRun:
        print('\n--dry-run: todo funciono, pero no se guardo nada.')
        return
    print('\nOK')


if __name__ == '__main__':
    main()
