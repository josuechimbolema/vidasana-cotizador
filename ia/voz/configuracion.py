# -*- coding: utf-8 -*-
"""La configuración de voz de todos los agentes (`ia.ConfiguracionVoz`):
una sola fila, editada desde el Laboratorio de voz."""


def config_voz():
    from ia.models import ConfiguracionVoz
    return ConfiguracionVoz.get_solo()
