# -*- coding: utf-8 -*-
"""Siembra un catalogo DEMO de asistencia medica para probar el cotizador en LOCAL.

NO es data real: sirve para que el cotizador publico muestre aseguradoras y planes
mientras no se carga el export de produccion (seed_catalogo_am.py).

Crea 4 aseguradoras (nombre con prefijo "DEMO"), 2 planes por aseguradora, coberturas,
tarifas por sexo y rango de edad, y las habilita para las empresas activas.

Los campos con opciones (choices) se llenan con una opcion valida que lee del propio
modelo, asi el script no depende de conocer los valores exactos.

Idempotente: reejecutarlo actualiza, no duplica.

Uso:
    python scripts/seed_catalogo_demo.py --dry-run    # prueba y deshace todo
    python scripts/seed_catalogo_demo.py              # crea / actualiza
    python scripts/seed_catalogo_demo.py --borrar     # borra solo lo DEMO
"""
import argparse
import os
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import django

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')
django.setup()

from django.db import models, transaction  # noqa: E402

from cotizador_am.models import (  # noqa: E402
    AseguradoraAM, AseguradoraEmpresaAM, CoberturaPlanAM, PlanAM, PlanDentalAM, TarifaAM,
)
from seguridad.models import Empresa  # noqa: E402

PREFIJO = 'DEMO'
SALTAR = {'id', 'usuario_creacion', 'usuario_modificacion', 'fecha_registro',
          'fecha_modificacion', 'status', 'tenant_origen'}


class DryRun(Exception):
    pass


def opciones(model, campo):
    """Valores validos de un campo con choices (aplana grupos)."""
    f = model._meta.get_field(campo)
    vals = []
    for valor, etiqueta in (f.choices or []):
        if isinstance(etiqueta, (list, tuple)):
            vals += [v for v, _ in etiqueta]
        else:
            vals.append(valor)
    return [v for v in vals if v not in ('', None)]


def completar(model, datos, *lookup):
    """`lookup` son los campos que ya van como filtro en update_or_create: no se tocan."""
    """Llena con un valor valido los campos obligatorios que no vinieron."""
    for f in model._meta.fields:
        if (f.name in SALTAR or f.name in datos or f.name in lookup
                or isinstance(f, models.ForeignKey)):
            continue
        ops = opciones(model, f.name) if f.choices else []
        if ops:
            sin_api = [o for o in ops if 'api' not in str(o).lower()]
            datos[f.name] = (sin_api or ops)[0]
            continue
        if f.null or f.blank or f.has_default():
            continue
        if isinstance(f, models.BooleanField):
            datos[f.name] = False
        elif isinstance(f, models.IntegerField):
            datos[f.name] = 1
        elif isinstance(f, (models.DecimalField, models.FloatField)):
            datos[f.name] = Decimal('0')
        elif isinstance(f, models.DateField):
            datos[f.name] = date.today()
        elif isinstance(f, models.FileField):
            datos[f.name] = ''
        else:
            datos[f.name] = PREFIJO
    return datos


ASEGURADORAS = [
    {
        'nombre': 'DEMO Salud Andina',
        'producto': 'Salud Andina Familiar',
        'color': '#1E5A8C',
        'planes': [
            ('DEMO-SA-BAS', 'Plan Esencial', Decimal('20000'), Decimal('150'), Decimal('1.00')),
            ('DEMO-SA-PLUS', 'Plan Integral', Decimal('50000'), Decimal('100'), Decimal('1.45')),
        ],
    },
    {
        'nombre': 'DEMO Vida Plena',
        'producto': 'Vida Plena Hogar',
        'color': '#E8912D',
        'planes': [
            ('DEMO-VP-BAS', 'Plan Clasico', Decimal('25000'), Decimal('200'), Decimal('1.10')),
            ('DEMO-VP-PLUS', 'Plan Premium', Decimal('80000'), Decimal('75'), Decimal('1.80')),
        ],
    },
    {
        'nombre': 'DEMO Medicuidar',
        'producto': 'Medicuidar Total',
        'color': '#0F8B6E',
        'planes': [
            ('DEMO-MC-BAS', 'Plan Base', Decimal('15000'), Decimal('250'), Decimal('0.90')),
            ('DEMO-MC-PLUS', 'Plan Superior', Decimal('60000'), Decimal('120'), Decimal('1.55')),
        ],
    },
    {
        'nombre': 'DEMO Bienestar Total',
        'producto': 'Bienestar Familia',
        'color': '#7A3E9D',
        'planes': [
            ('DEMO-BT-BAS', 'Plan Joven', Decimal('30000'), Decimal('180'), Decimal('1.05')),
            ('DEMO-BT-PLUS', 'Plan Oro', Decimal('100000'), Decimal('50'), Decimal('2.10')),
        ],
    },
]

# (edad_min, edad_max, prima base mensual)
RANGOS = [
    (0, 17, Decimal('18.00')),
    (18, 29, Decimal('28.00')),
    (30, 39, Decimal('34.00')),
    (40, 49, Decimal('45.00')),
    (50, 59, Decimal('62.00')),
    (60, 69, Decimal('88.00')),
    (70, 80, Decimal('120.00')),
]

COBERTURAS = [
    ('Consulta externa', '80%', 80, 'Consultas', True),
    ('Hospitalizacion', '100%', 100, 'Hospital', True),
    ('Emergencias', '100%', 100, 'Emergencias', True),
    ('Medicinas ambulatorias', '70%', 70, 'Medicinas', False),
    ('Examenes de laboratorio', '80%', 80, 'Laboratorio', False),
    ('Maternidad', 'Hasta $2.000', 2000, 'Maternidad', False),
]


# Cada tarifa es plan medico + plan dental (el modelo exige los dos).
# (sufijo del codigo, nombre, recargo mensual)
DENTALES = [
    ('SD', 'Sin dental', Decimal('0.00')),
    ('DB', 'Dental basico', Decimal('8.50')),
]


def sexos_tarifa():
    ops = opciones(TarifaAM, 'sexo') if TarifaAM._meta.get_field('sexo').choices else []
    return ops or ['M', 'F']


def sembrar():
    anio = date.today().year
    sexos = sexos_tarifa()
    empresas = list(Empresa.objects.filter(activa=True, status=True))
    resumen = {'aseguradoras': 0, 'dentales': 0, 'planes': 0, 'coberturas': 0,
               'tarifas': 0, 'habilitadas': 0}

    for a in ASEGURADORAS:
        aseg, _ = AseguradoraAM.objects.update_or_create(
            nombre=a['nombre'],
            defaults=completar(AseguradoraAM, {
                'status': True,
                'nombre_producto': a['producto'],
                'vigencia_anio': anio,
                'descripcion': 'Aseguradora de prueba para el cotizador local.',
                'color_primario': a['color'],
            }, 'nombre'),
        )
        resumen['aseguradoras'] += 1

        base_codigo = a['planes'][0][0].rsplit('-', 1)[0]  # p. ej. DEMO-SA
        dentales = []
        for sufijo, nombre_d, recargo in DENTALES:
            pd, _ = PlanDentalAM.objects.update_or_create(
                aseguradora=aseg, codigo=f'{base_codigo}-{sufijo}',
                defaults={'status': True, 'nombre': nombre_d, 'recargo_mensual': recargo},
            )
            dentales.append(pd)
            resumen['dentales'] += 1

        for codigo, nombre, monto, deducible, factor in a['planes']:
            plan, _ = PlanAM.objects.update_or_create(
                aseguradora=aseg, codigo=codigo,
                defaults=completar(PlanAM, {
                    'status': True,
                    'nombre': nombre,
                    'monto_cobertura': monto,
                    'deducible_anual': deducible,
                    'periodo_reclamos_dias': 90,
                    'monto_muerte_accidental': Decimal('5000'),
                }, 'codigo'),
            )
            resumen['planes'] += 1

            for orden, (nom, texto, num, corta, destacada) in enumerate(COBERTURAS, start=1):
                CoberturaPlanAM.objects.update_or_create(
                    plan=plan, nombre=nom,
                    defaults=completar(CoberturaPlanAM, {
                        'status': True,
                        'valor_texto': texto,
                        'valor_numerico': Decimal(num),
                        'orden': orden,
                        'destacada': destacada,
                        'etiqueta_corta': corta,
                    }, 'nombre'),
                )
                resumen['coberturas'] += 1

            for pd in dentales:
                for sexo in sexos:
                    for edad_min, edad_max, base in RANGOS:
                        prima = (base * factor).quantize(Decimal('0.01'))
                        TarifaAM.objects.update_or_create(
                            plan=plan, plan_dental=pd, sexo=sexo,
                            edad_min=edad_min, edad_max=edad_max,
                            defaults=completar(TarifaAM, {
                                'status': True,
                                'prima_mensual': prima,
                            }, 'sexo', 'edad_min', 'edad_max'),
                        )
                        resumen['tarifas'] += 1

        for emp in empresas:
            AseguradoraEmpresaAM.objects.update_or_create(
                empresa=emp, aseguradora=aseg,
                defaults=completar(AseguradoraEmpresaAM, {'status': True, 'habilitada': True}),
            )
            resumen['habilitadas'] += 1

    print('Sexos usados en tarifas:', sexos)
    print('Empresas habilitadas   :', [e.nombre for e in empresas])
    for k, v in resumen.items():
        print(f'  {k:<13} {v}')


def borrar():
    asegs = AseguradoraAM.objects.filter(nombre__startswith=PREFIJO)
    planes = PlanAM.objects.filter(aseguradora__in=asegs)
    n = {
        'tarifas': TarifaAM.objects.filter(plan__in=planes).delete()[0],
        'dentales': PlanDentalAM.objects.filter(aseguradora__in=asegs).delete()[0],
        'coberturas': CoberturaPlanAM.objects.filter(plan__in=planes).delete()[0],
        'habilitadas': AseguradoraEmpresaAM.objects.filter(aseguradora__in=asegs).delete()[0],
    }
    n['planes'] = planes.delete()[0]
    n['aseguradoras'] = asegs.delete()[0]
    for k, v in n.items():
        print(f'  borrado {k:<13} {v}')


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
