# -*- coding: utf-8 -*-
"""Alertas de presupuesto IA para superusuarios.

`alertas_presupuesto_empresas()` revisa el gasto del mes calendario de cada empresa
con presupuesto configurado y devuelve los que están PAUSADOS (>= 100%) o en
consumo ALTO (>= 80%). Se muestra en el panel y en seguridad/empresa.
"""
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

UMBRAL_ALTO = Decimal('0.80')  # 80% del presupuesto = aviso de consumo alto


def alertas_presupuesto_empresas():
    """Lista de dicts {empresa_nombre, nombre, consumido, limite, porcentaje, estado}
    con estado 'pausado' o 'alto'. Vacía si todo está en orden. Nunca lanza."""
    try:
        from ia.models import ConfiguracionIAEmpresa, ConsumoIA

        configs = list(
            ConfiguracionIAEmpresa.objects.filter(status=True, limite_mensual_usd__gt=0)
            .select_related('empresa')
        )
        if not configs:
            return []

        # USE_TZ desactivado en este proyecto → now() es naive; localtime() solo
        # aplica a datetimes aware (si no, revienta con "naive datetime").
        ahora = timezone.now()
        if timezone.is_aware(ahora):
            ahora = timezone.localtime(ahora)
        inicio_mes = ahora.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        consumos = dict(
            ConsumoIA.objects.filter(
                fecha__gte=inicio_mes, empresa_id__in=[c.empresa_id for c in configs],
            ).order_by().values_list('empresa_id').annotate(total=Sum('costo_usd')).values_list('empresa_id', 'total')
        )

        alertas = []
        for config in configs:
            consumido = consumos.get(config.empresa_id) or Decimal('0')
            limite = config.limite_mensual_usd
            porcentaje = (consumido / limite * 100) if limite else Decimal('0')
            if consumido >= limite:
                estado = 'pausado'
            elif consumido >= limite * UMBRAL_ALTO:
                estado = 'alto'
            else:
                continue
            alertas.append({
                'empresa_pk': config.empresa_id,
                'nombre': config.empresa.nombre,
                'consumido': consumido.quantize(Decimal('0.01')),
                'limite': limite,
                'porcentaje': int(porcentaje),
                'estado': estado,
            })
        alertas.sort(key=lambda a: (a['estado'] != 'pausado', -a['porcentaje']))
        return alertas
    except Exception:
        return []
