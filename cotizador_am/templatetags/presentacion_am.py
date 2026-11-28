# -*- coding: utf-8 -*-
"""Filtros de presentación del cotizador: `{% load presentacion_am %}`.

    {{ total|dinero }}          $1.234,56
    {{ plan.monto_cobertura|dinero0 }}   $30.000
    {{ plan.deducible_anual|deducible }} Sin deducible
    {{ cobertura|valor_cobertura }}      80% · $1.200 · «Hasta el monto máximo contratado»

Las reglas viven en `cotizador_am/funciones_presentacion.py`.
"""
from django import template

from cotizador_am import funciones_presentacion as fp

register = template.Library()


@register.filter
def dinero(valor):
    return fp.dinero(valor, 2)


@register.filter
def dinero0(valor):
    return fp.dinero(valor, 0)


@register.filter
def numero0(valor):
    return fp.numero(valor, 0)


@register.filter
def deducible(valor):
    return fp.deducible(valor)


@register.filter
def valor_cobertura(cobertura):
    return fp.valor_cobertura(cobertura)


@register.filter
def no_aplica(texto):
    return fp.es_no_aplica(texto)
