"""Duplicación completa de una AseguradoraAM del cotizador AM.

Clona en cascada TODO el catálogo de una aseguradora:
    AseguradoraAM
      ├── PlanDentalAM  ──► ProcedimientoDentalAM
      ├── PlanAM        ──► CoberturaPlanAM
      │                  └► TarifaAM (remapeando plan y plan_dental clonados)
      └── ReglaRecomendacionAM (apuntando a los planes clonados)

Los ImageField (logos/fotos) NO se copian físicamente — el registro nuevo
referencia el mismo archivo en media (el borrado es soft-delete, no hay riesgo
de dejar la copia sin imagen).
"""
from django.db import transaction

from cotizador_am.models import (
    AseguradoraAM, PlanAM, PlanDentalAM, ReglaRecomendacionAM,
)


def _nombre_regla_unico(nombre_base):
    """ReglaRecomendacionAM.nombre es unique global — genera un nombre libre."""
    nombre = nombre_base[:200]
    contador = 2
    while ReglaRecomendacionAM.objects.filter(nombre=nombre).exists():
        sufijo = f' ({contador})'
        nombre = nombre_base[:200 - len(sufijo)] + sufijo
        contador += 1
    return nombre


def duplicar_aseguradora(origen, nuevo_nombre, nuevo_producto='', nueva_vigencia=None):
    """Clona `origen` con todo su árbol. Devuelve (nueva, contadores).

    Lanza ValueError si ya existe una aseguradora con (nombre, vigencia) destino.
    """
    nueva_vigencia = nueva_vigencia or origen.vigencia_anio
    if AseguradoraAM.objects.filter(nombre=nuevo_nombre, vigencia_anio=nueva_vigencia).exists():
        raise ValueError(
            f'Ya existe una aseguradora "{nuevo_nombre}" con vigencia {nueva_vigencia}.'
        )

    contadores = {
        'planes': 0, 'coberturas': 0, 'tarifas': 0,
        'dentales': 0, 'procedimientos': 0, 'reglas': 0,
    }

    with transaction.atomic():
        nueva = AseguradoraAM.objects.get(pk=origen.pk)
        nueva.pk = None
        nueva.nombre = nuevo_nombre
        nueva.vigencia_anio = nueva_vigencia
        if nuevo_producto:
            nueva.nombre_producto = nuevo_producto
        nueva.save()

        # 1) Planes dentales + procedimientos (mapa pk viejo → instancia nueva,
        #    necesario para remapear las tarifas)
        mapa_dentales = {}
        for pd in PlanDentalAM.objects.filter(aseguradora=origen):
            procedimientos = list(pd.procedimientos.all())
            pk_viejo = pd.pk
            pd.pk = None
            pd.aseguradora = nueva
            pd.save()
            mapa_dentales[pk_viejo] = pd
            contadores['dentales'] += 1
            for proc in procedimientos:
                proc.pk = None
                proc.plan_dental = pd
                proc.save()
                contadores['procedimientos'] += 1

        # 2) Planes + coberturas + tarifas
        mapa_planes = {}
        for plan in PlanAM.objects.filter(aseguradora=origen):
            coberturas = list(plan.coberturas.all())
            tarifas = list(plan.tarifas.select_related('plan_dental'))
            pk_viejo = plan.pk
            plan.pk = None
            plan.aseguradora = nueva
            plan.save()
            mapa_planes[pk_viejo] = plan
            contadores['planes'] += 1

            for cob in coberturas:
                cob.pk = None
                cob.plan = plan
                cob.save()
                contadores['coberturas'] += 1

            for tar in tarifas:
                # Dental clonado si pertenecía a la aseguradora; si era un dental
                # global (aseguradora null) se mantiene la referencia original.
                dental = mapa_dentales.get(tar.plan_dental_id, tar.plan_dental)
                tar.pk = None
                tar.plan = plan
                tar.plan_dental = dental
                tar.save()
                contadores['tarifas'] += 1

        # 3) Reglas del decision engine (nombre unique global → sufijo)
        for regla in ReglaRecomendacionAM.objects.filter(plan__aseguradora=origen):
            plan_nuevo = mapa_planes.get(regla.plan_id)
            if not plan_nuevo:
                continue
            regla.pk = None
            regla.plan = plan_nuevo
            regla.nombre = _nombre_regla_unico(f'{regla.nombre} · {nuevo_nombre}')
            regla.save()
            contadores['reglas'] += 1

    return nueva, contadores
