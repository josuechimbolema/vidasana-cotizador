# -*- coding: utf-8 -*-
"""Baja en cascada del catálogo AM.

Aquí nada se borra de verdad: se apaga `status`. El catálogo está referenciado por
las cotizaciones ya emitidas —cada `CotizacionPlanAM` apunta a su plan y su tarifa—,
así que un `DELETE` rompería el histórico. Apagar deja el registro fuera del
cotizador y conserva lo que ya se vendió.

`arbol_de_borrado` arma lo que se va a apagar para poder mostrárselo a quien
elimina ANTES de hacerlo: borrar una aseguradora se lleva por delante sus planes,
sus coberturas y sus tarifas, y eso no se adivina desde el listado.
"""
from django.db import transaction

from .models import (AseguradoraAM, CoberturaPlanAM, PlanAM, PlanDentalAM,
                     ProcedimientoDentalAM, ReglaRecomendacionAM, TarifaAM)


def _activos(consulta):
    return consulta.filter(status=True)


def arbol_de_borrado(recurso, instancia):
    """Devuelve ``(nombre, [{'etiqueta', 'cantidad', 'ejemplos'}, ...])``.

    La lista viene vacía cuando el registro no arrastra nada: la pantalla entonces
    solo pide la confirmación de siempre.
    """
    if recurso == 'aseguradoras':
        planes = _activos(instancia.planes)
        dentales = _activos(instancia.planes_dentales)
        return str(instancia), [
            _rama('Planes', planes, lambda p: p.nombre),
            _rama('Coberturas de esos planes',
                  _activos(CoberturaPlanAM.objects.filter(plan__in=planes)),
                  lambda c: c.nombre),
            _rama('Tarifas de esos planes',
                  _activos(TarifaAM.objects.filter(plan__in=planes)),
                  lambda t: '{}–{} {}'.format(t.edad_min, t.edad_max, t.sexo)),
            _rama('Planes dentales', dentales, lambda d: d.nombre),
            _rama('Procedimientos dentales',
                  _activos(ProcedimientoDentalAM.objects.filter(plan_dental__in=dentales)),
                  lambda p: p.procedimiento),
            _rama('Reglas de recomendación',
                  _activos(ReglaRecomendacionAM.objects.filter(plan__in=planes)),
                  lambda r: r.nombre),
        ]

    if recurso == 'planes':
        return str(instancia), [
            _rama('Coberturas', _activos(instancia.coberturas), lambda c: c.nombre),
            _rama('Tarifas', _activos(instancia.tarifas),
                  lambda t: '{}–{} {}'.format(t.edad_min, t.edad_max, t.sexo)),
            _rama('Reglas de recomendación',
                  _activos(ReglaRecomendacionAM.objects.filter(plan=instancia)),
                  lambda r: r.nombre),
        ]

    if recurso == 'planes_dentales':
        return str(instancia), [
            _rama('Procedimientos', _activos(instancia.procedimientos),
                  lambda p: p.procedimiento),
            _rama('Tarifas que lo usan',
                  _activos(TarifaAM.objects.filter(plan_dental=instancia)),
                  lambda t: '{} · {}–{}'.format(t.plan.nombre, t.edad_min, t.edad_max)),
        ]

    return str(instancia), []


def _rama(etiqueta, consulta, describir, tope=5):
    filas = list(consulta[:tope])
    return {
        'etiqueta': etiqueta,
        'cantidad': consulta.count(),
        'ejemplos': [describir(f) for f in filas],
    }


@transaction.atomic
def apagar_en_cascada(recurso, instancia):
    """Apaga el registro y todo lo que cuelga de él. Devuelve cuántos por rama."""
    contador = {}

    def apagar(etiqueta, consulta):
        cuantos = _activos(consulta).update(status=False)
        if cuantos:
            contador[etiqueta] = cuantos

    if recurso == 'aseguradoras':
        planes = PlanAM.objects.filter(aseguradora=instancia)
        dentales = PlanDentalAM.objects.filter(aseguradora=instancia)
        apagar('coberturas', CoberturaPlanAM.objects.filter(plan__in=planes))
        apagar('tarifas', TarifaAM.objects.filter(plan__in=planes))
        apagar('procedimientos',
               ProcedimientoDentalAM.objects.filter(plan_dental__in=dentales))
        apagar('reglas', ReglaRecomendacionAM.objects.filter(plan__in=planes))
        apagar('planes dentales', dentales)
        apagar('planes', planes)

    elif recurso == 'planes':
        apagar('coberturas', instancia.coberturas.all())
        apagar('tarifas', instancia.tarifas.all())
        apagar('reglas', ReglaRecomendacionAM.objects.filter(plan=instancia))

    elif recurso == 'planes_dentales':
        apagar('procedimientos', instancia.procedimientos.all())
        apagar('tarifas', TarifaAM.objects.filter(plan_dental=instancia))

    instancia.status = False
    instancia.save()
    return contador


def resumen(contador):
    if not contador:
        return ''
    return ', '.join('{} {}'.format(v, k) for k, v in contador.items())
