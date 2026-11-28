# -*- coding: utf-8 -*-
"""¿El asistente del entorno puede atender? Común a todos los agentes: comparten
la misma ConfiguracionIAEmpresa (proveedor, credencial, límites)."""


def _config(request):
    from ia.credencial_prueba import config_ia
    empresa = getattr(request, 'empresa', None)
    return config_ia(empresa, request) if getattr(empresa, 'pk', None) else None


def ia_activa(request):
    """True si el entorno tiene el asistente activo y con credencial completa."""
    config = _config(request)
    return bool(config and config.activo and config.credenciales_completas())


def servicio_bloqueado(request, exigir_activo=True):
    """True si no se debe gastar: sin configuración o credencial, apagado, o con
    el tope diario o el presupuesto mensual agotado. El laboratorio de voz prueba
    aunque el asistente esté apagado (`exigir_activo=False`)."""
    config = _config(request)
    if config is None or not config.credenciales_completas():
        return True
    if exigir_activo and not config.activo:
        return True
    return config.supera_limite_diario() or config.supera_limite_mensual()
