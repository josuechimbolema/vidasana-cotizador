"""Qué cotizaciones, emisiones y clientes ve cada quien en el panel.

La regla vive en `core/funciones_entorno.py` y es la misma para todo el sistema: el
superusuario ve todos los entornos (con filtro y columna de origen); cualquier otro
usuario, solo el suyo —la empresa de la que es dueño o, si no es dueño de ninguna, la
del dominio por el que entró—. Acá quedan los nombres que ya usaban las vistas del
cotizador.
"""
from core.funciones_entorno import es_plataforma, visibles


def alcance_total(request):
    """¿Este request puede ver TODOS los entornos? Es también la condición para mostrar
    el filtro por entorno."""
    return es_plataforma(request)


def cotizaciones_visibles(request, modelo):
    """Queryset de `modelo` acotado al entorno del request. Sirve igual para los hijos
    (`CotizacionPlanAM` se acota por la empresa de su cotización)."""
    return visibles(request, modelo)
