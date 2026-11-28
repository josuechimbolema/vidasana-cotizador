# -*- coding: utf-8 -*-
"""Correcciones de datos del catálogo AM: textos del dental y reglas del motor.

1. Dental. Los procedimientos vinieron de la planilla en MAYÚSCULAS, sin tildes y con
   erratas («ENDONDONCIA», «BRAKETS», «ABSESO», «EXICIÓN», «REABSORVIBLES»). Quedan en
   tipo oración y con ortografía correcta; las categorías, con mayúscula inicial.
2. Motor de recomendación. Las reglas de riesgo (prioridad 10 y 11) no miran el
   presupuesto, así que a un grupo con alguien mayor que pedía «económico» le
   recomendaban Magno, el más caro. Se agregan reglas de mayor prioridad que respetan
   el presupuesto declarado; Magno queda para quien pide máxima protección o no dice.

Idempotente: se puede correr todas las veces que haga falta.

    .venv/bin/python scripts/corregir_catalogo_am.py
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')

import django
django.setup()

from django.db import transaction

from cotizador_am.models import PlanAM, ProcedimientoDentalAM, ReglaRecomendacionAM

PALABRAS = {
    'clinico': 'clínico', 'clinica': 'clínica', 'diagnostico': 'diagnóstico',
    'restauracion': 'restauración', 'pediatrica': 'pediátrica', 'pediatricas': 'pediátricas',
    'metalicos': 'metálicos', 'brakets': 'brackets', 'braquets': 'brackets',
    'odontologia': 'odontológicas', 'apicectomia': 'apicectomía', 'cirugia': 'cirugía',
    'cirugias': 'cirugías', 'metodo': 'método', 'absceso': 'absceso', 'absesso': 'absceso',
    'abseso': 'absceso', 'exición': 'escisión', 'exicion': 'escisión',
    'extraccion': 'extracción', 'operculotomia': 'operculotomía', 'quirurgica': 'quirúrgica',
    'oseo': 'óseo', 'osteotomia': 'osteotomía', 'reabsorvibles': 'reabsorbibles',
    'gingivectomia': 'gingivectomía', 'desobturacion': 'desobturación',
    'endondoncia': 'endodoncia', 'odontopediatria': 'odontopediatría',
    'prevencion': 'prevención', 'años': 'años', 'remocion': 'remoción',
    'calculos': 'cálculos', 'fluorizacion': 'fluorización', 'aplicacion': 'aplicación',
    'fluor': 'flúor', 'ion': 'ionómero', 'colocacion': 'colocación',
    'raices': 'raíces', 'multiples': 'múltiples',
}

FRASES = (
    (r'\brayos x\b', 'rayos X'),
    (r'\burgencias odontológicas\b', 'urgencias odontológicas'),
    (r'\bion de vidrio\b', 'ionómero de vidrio'),
    (r'\bionómero de vidrio\b', 'ionómero de vidrio'),
    (r'\bx (\d) cuadrante\b', r'por \1 cuadrante'),
    (r'\bpor (\d) cuadrante\b', lambda m: f'por {m.group(1)} cuadrante' + ('' if m.group(1) == '1' else 's')),
    (r'\bsin mem\b', 'sin membrana'),
)

CATEGORIAS = {
    'PREVENCIÓN': 'Prevención', 'PREVENCION': 'Prevención', 'RESTAURACIONES': 'Restauraciones',
    'CIRUGIA': 'Cirugía', 'CIRUGÍA': 'Cirugía', 'PERIODONCIA': 'Periodoncia',
    'ENDODONCIA': 'Endodoncia', 'ODONTOPEDIATRIA': 'Odontopediatría',
    'ODONTOPEDIATRÍA': 'Odontopediatría', 'ORTODONCIA': 'Ortodoncia',
    'ADICIONALES': 'Adicionales', 'SERVICIO': '',
}


def oracion(texto):
    """«ENDONDONCIA EN MOLARES» → «Endodoncia en molares»."""
    t = (texto or '').strip()
    if not t or t != t.upper():
        return t
    palabras = []
    for p in t.lower().split(' '):
        limpio = p.strip('()')
        if limpio in PALABRAS:
            p = p.replace(limpio, PALABRAS[limpio])
        palabras.append(p)
    t = ' '.join(palabras)
    for patron, reemplazo in FRASES:
        t = re.sub(patron, reemplazo, t)
    return t[:1].upper() + t[1:]


REGLAS = (
    {'nombre': 'Riesgo alto con presupuesto económico', 'prioridad': 5, 'riesgo': 'alto',
     'budget_intent': 'economico', 'plan': 'Protección 10.000',
     'razon': 'cuida su presupuesto con red mixta y la cobertura esencial para la edad del grupo'},
    {'nombre': 'Riesgo alto buscando equilibrio', 'prioridad': 6, 'riesgo': 'alto',
     'budget_intent': 'equilibrio', 'plan': 'Predilecto 20.000',
     'razon': 'equilibra costo y respaldo, sin deducible, para la edad del grupo'},
    {'nombre': 'Familia de riesgo medio con presupuesto económico', 'prioridad': 7,
     'riesgo': 'medio', 'fam': 'familia', 'budget_intent': 'economico', 'plan': 'Protección 10.000',
     'razon': 'controla el costo familiar sin perder la red mixta'},
    {'nombre': 'Familia de riesgo medio buscando equilibrio', 'prioridad': 8,
     'riesgo': 'medio', 'fam': 'familia', 'budget_intent': 'equilibrio', 'plan': 'Predilecto 20.000',
     'razon': 'equilibra costo y respaldo para toda la familia'},
    {'nombre': 'Pide alta protección', 'prioridad': 4, 'budget_intent': 'alta_proteccion',
     'plan': 'Magno 30.000',
     'razon': 'es el plan de mayor cobertura, como usted pidió: la suma asegurada más alta de la lista'},
    {'nombre': 'Pareja de riesgo medio con presupuesto económico', 'prioridad': 9,
     'riesgo': 'medio', 'fam': 'titular_mas_uno', 'budget_intent': 'economico', 'plan': 'Protección 10.000',
     'razon': 'controla el costo para dos personas sin perder la red mixta'},
    {'nombre': 'Individual de riesgo bajo con presupuesto económico', 'prioridad': 42,
     'riesgo': 'bajo', 'fam': 'individual', 'budget_intent': 'economico', 'plan': 'Protección 10.000',
     'razon': 'es el menor costo que mantiene la red mixta'},
)


def main():
    with transaction.atomic():
        cambiados = 0
        for p in ProcedimientoDentalAM.objects.filter(status=True):
            nuevo_proc = oracion(p.procedimiento)
            nueva_cat = CATEGORIAS.get((p.categoria or '').strip().upper(), p.categoria)
            if nuevo_proc != p.procedimiento or nueva_cat != p.categoria:
                p.procedimiento = nuevo_proc
                p.categoria = nueva_cat
                p.save(update_fields=['procedimiento', 'categoria'])
                cambiados += 1
        print('Procedimientos dentales corregidos: %d' % cambiados)

        creadas = 0
        for datos in REGLAS:
            plan = PlanAM.objects.filter(nombre=datos['plan'], status=True).first()
            if plan is None:
                print('  ! no existe el plan %s, se salta «%s»' % (datos['plan'], datos['nombre']))
                continue
            _, nueva = ReglaRecomendacionAM.objects.update_or_create(
                nombre=datos['nombre'],
                defaults={
                    'prioridad': datos['prioridad'], 'riesgo': datos.get('riesgo', ''),
                    'fam': datos.get('fam', ''), 'budget_intent': datos['budget_intent'],
                    'network_preference': '', 'wants_max_protection': None,
                    'plan': plan, 'razon': datos['razon'], 'es_default': False, 'status': True,
                },
            )
            creadas += int(nueva)
        print('Reglas que respetan el presupuesto: %d nuevas, %d en total'
              % (creadas, len(REGLAS)))


if __name__ == '__main__':
    main()
