# -*- coding: utf-8 -*-
"""Ordena el cuadro de cobertura de los planes AM para que se lea bien.

1. Tiempos de espera a su categoría. Las filas con un plazo («30 días», «24 horas»,
   «30 días ambulatorio 90 días hospitalario») estaban cargadas dentro de Ambulatoria,
   Maternidad, Preexistencias y Prohibiciones, y se leían como coberturas duplicadas
   («Medicamentos ambulatorios: 60%» y, más abajo, «Medicamentos ambulatorios: 30 días»).
   Van a CARENCIAS.
2. Erratas del catálogo de origen en los nombres («Coberura»).
3. Destacadas: las filas que se muestran en la tarjeta del plan, con una etiqueta corta.
   Solo se marcan si el plan todavía no tiene ninguna, así no se pisa lo que alguien
   haya elegido a mano desde el catálogo.
4. Dental: la primera fila de los procedimientos es el encabezado de la planilla
   («PROCEDIMIENTO / SERVICIO $0,00») cargado como dato. Se archiva.

Idempotente: se puede correr todas las veces que haga falta.

    .venv/bin/python scripts/ordenar_cuadro_cobertura_am.py
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')

import django
django.setup()

from django.db import transaction

from cotizador_am.models import CoberturaPlanAM, ProcedimientoDentalAM

PLAZO = re.compile(r'^\s*\d+\s*(d[ií]as?|horas?|mes(es)?)\b(\s+\w+\s+\d+\s*(d[ií]as?|horas?|mes(es)?)\s*\w*)?\s*$',
                   re.IGNORECASE)

ERRATAS = (
    ('Coberura', 'Cobertura'),
    ('cesaria', 'cesárea'),
    ('recien nacido', 'recién nacido'),
    ('matenidad', 'maternidad'),
    ('eldiagnostico', 'el diagnóstico'),
    ('Metodos anticonceptivos', 'Métodos anticonceptivos'),
    ('Inclusion intrautero', 'Inclusión intraútero'),
)

DESTACADAS = (
    ('Cobertura Hospitalaria en la Red Cerrada', 'Hospitalización en red cerrada'),
    ('Consultas generales', 'Consultas médicas'),
    ('Medicamentos ambulatorios', 'Medicamentos'),
    ('Ambulancia terrestre', 'Ambulancia terrestre'),
    ('Maternidad, parto', 'Maternidad'),
    ('Seguro por muerte accidental', 'Muerte accidental (solo titular)'),
    ('Telemedicina', 'Telemedicina'),
)


def main():
    with transaction.atomic():
        movidas = 0
        for c in (CoberturaPlanAM.objects.filter(status=True)
                  .exclude(categoria__in=('CARENCIAS', 'CONDICIONES_GENERALES'))):
            if PLAZO.match(c.valor_texto or '') and c.valor_numerico is None:
                c.categoria = 'CARENCIAS'
                c.save(update_fields=['categoria'])
                movidas += 1
        print('Tiempos de espera movidos a Carencias: %d' % movidas)

        corregidas = 0
        for c in CoberturaPlanAM.objects.filter(status=True):
            nombre = c.nombre
            for mal, bien in ERRATAS:
                nombre = nombre.replace(mal, bien)
            if nombre != c.nombre:
                c.nombre = nombre
                c.save(update_fields=['nombre'])
                corregidas += 1
        print('Nombres corregidos: %d' % corregidas)

        marcadas = 0
        planes = (CoberturaPlanAM.objects.filter(status=True)
                  .order_by('plan_id').values_list('plan_id', flat=True).distinct())
        for plan_id in planes:
            filas = CoberturaPlanAM.objects.filter(plan_id=plan_id, status=True)
            if filas.filter(destacada=True).exists():
                print('  = plan %s: ya tiene destacadas, se respeta' % plan_id)
                continue
            for prefijo, etiqueta in DESTACADAS:
                c = (filas.exclude(categoria='CARENCIAS')
                     .filter(nombre__istartswith=prefijo).order_by('orden').first())
                if c is None:
                    continue
                c.destacada = True
                c.etiqueta_corta = c.etiqueta_corta or etiqueta
                c.save(update_fields=['destacada', 'etiqueta_corta'])
                marcadas += 1
        print('Coberturas destacadas: %d' % marcadas)

        encabezados = ProcedimientoDentalAM.objects.filter(
            status=True, procedimiento__iexact='PROCEDIMIENTO')
        archivados = encabezados.update(status=False)
        print('Encabezados de planilla dental archivados: %d' % archivados)


if __name__ == '__main__':
    main()
