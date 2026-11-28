# -*- coding: utf-8 -*-
"""Los grupos del sistema, resueltos por NOMBRE y no por id.

`credenciales.json` traía `ID_GRUPO_ADMINISTRADOR` e `ID_GRUPO_CLIENTE`: números de
fila. Un id no es un identificador estable — depende del orden en que se sembró cada
base, así que el mismo código apuntaba a grupos distintos en desarrollo y en
producción, y los tests tenían que crear el Group con ese pk exacto para no romperse.

El nombre sí es estable: es lo que el administrador ve y lo que el seeder escribe.
Acá se resuelve por nombre, con el id de `settings` como último recurso para las
bases viejas donde alguien renombró un grupo.

Se cachea el id resuelto por proceso: son tres filas que no cambian, y esto corre en
cada alta de usuario.
"""
import logging

logger = logging.getLogger(__name__)

GRUPO_ADMINISTRADOR = 'Administrador'
GRUPO_CLIENTE = 'Cliente'
GRUPO_ASESOR = 'Asesor'

# Nombre → nombre del setting con el id heredado, para el respaldo.
_SETTING_DE_RESPALDO = {
    GRUPO_ADMINISTRADOR: 'ID_GRUPO_ADMINISTRADOR',
    GRUPO_CLIENTE: 'ID_GRUPO_CLIENTE',
}

_cache = {}


def limpiar_cache_grupos():
    _cache.clear()


def grupo(nombre):
    """El `Group` con ese nombre. Si no existe, cae al id de settings; si tampoco,
    lo crea. Nunca devuelve None: quedarse sin grupo deja al usuario sin permisos y
    eso es peor que crear la fila que faltaba."""
    from django.contrib.auth.models import Group

    if nombre in _cache:
        encontrado = Group.objects.filter(pk=_cache[nombre]).first()
        if encontrado is not None:
            return encontrado
        _cache.pop(nombre, None)

    encontrado = Group.objects.filter(name__iexact=nombre).first()

    if encontrado is None:
        clave = _SETTING_DE_RESPALDO.get(nombre)
        if clave:
            from django.conf import settings
            pk = getattr(settings, clave, None)
            if pk:
                encontrado = Group.objects.filter(pk=pk).first()
                if encontrado is not None:
                    logger.warning(
                        'El grupo "%s" no existe por nombre; se usó el id %s de %s. '
                        'Renombralo para no depender del número.', nombre, pk, clave)

    if encontrado is None:
        encontrado = Group.objects.create(name=nombre)
        logger.warning('Se creó el grupo "%s": no existía ni por nombre ni por id.', nombre)

    _cache[nombre] = encontrado.pk
    return encontrado


def es_administrador(usuario):
    """True si el usuario pertenece al grupo de administración."""
    if usuario is None or not getattr(usuario, 'is_authenticated', False):
        return False
    return usuario.groups.filter(name__iexact=GRUPO_ADMINISTRADOR).exists()
