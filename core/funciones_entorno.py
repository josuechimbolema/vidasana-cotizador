# -*- coding: utf-8 -*-
"""Qué filas de un modelo ve cada quien, según su entorno (el bróker).

Una sola regla para todos los listados que la usen:

- **Superusuario**: ve todo, de todos los entornos, entre por el dominio que entre. Además
  tiene el filtro por entorno (`?empresa_id=`) y la columna de dónde salió cada fila.
- **Cualquier otro usuario**: solo lo de SU entorno. Es la empresa de la que es dueño
  (`Empresa.usuario`); si no es dueño de ninguna, la del dominio por el que entró.

El usuario manda sobre el host a propósito: el manager `objects` acota por el dominio, así
que el dueño de un bróker que iniciaba sesión en el dominio principal veía los clientes y
las cotizaciones del principal. Por eso acá se parte del `_base_manager`, que no corta por
host, y el corte lo pone esta regla.

El campo de entorno se descubre solo (`campo_entorno`), en este orden:
  1. `CAMPO_ENTORNO` declarado en el modelo, si se quiere forzar.
  2. Su propia FK `empresa` (cotizaciones, emisiones, conversaciones…).
  3. La `empresa` del padre por una FK obligatoria (un hijo no repite la columna:
     `CotizacionPlanAM` → `cotizacion__empresa`).
  4. `tenant_origen` de `ModeloBase` (globales con origen, como los clientes).
"""

PARAMETRO_ENTORNO = 'empresa_id'
_NO_SON_PADRE = ('tenant_origen', 'usuario_creacion', 'usuario_modificacion')


def es_plataforma(request):
    usuario = getattr(request, 'user', None)
    return bool(usuario and usuario.is_authenticated and usuario.is_superuser)


def empresa_del_usuario(request):
    """El entorno de un usuario que no es superusuario, o None si no tiene ninguno."""
    from seguridad.models import Empresa
    usuario = getattr(request, 'user', None)
    if usuario is not None and usuario.is_authenticated:
        propia = Empresa.objects.filter(usuario=usuario, status=True).first()
        if propia is not None:
            return propia
    empresa = getattr(request, 'empresa', None)
    return empresa if getattr(empresa, 'pk', None) else None


def _tiene_empresa(modelo):
    try:
        campo = modelo._meta.get_field('empresa')
    except Exception:
        return False
    return bool(getattr(campo, 'many_to_one', False))


def campo_entorno(modelo):
    """Ruta ORM a la empresa de las filas de `modelo` (ver el orden arriba)."""
    declarado = getattr(modelo, 'CAMPO_ENTORNO', None)
    if declarado:
        return declarado
    if _tiene_empresa(modelo):
        return 'empresa'
    for campo in modelo._meta.get_fields():
        if (getattr(campo, 'many_to_one', False) and campo.concrete and not campo.null
                and campo.name not in _NO_SON_PADRE and _tiene_empresa(campo.related_model)):
            return '%s__empresa' % campo.name
    return 'tenant_origen'


def visibles(request, modelo, campo=None):
    """Queryset de `modelo` acotado al alcance del request (todas las filas, con y sin
    `status`: archivar es asunto de cada listado)."""
    qs = modelo._base_manager.all()
    if es_plataforma(request):
        return qs
    empresa = empresa_del_usuario(request)
    if empresa is None:
        return qs.none()
    return qs.filter(**{campo or campo_entorno(modelo): empresa.pk})


def filtrar_por_entorno(request, qs, data, url_vars='', campo=None):
    """Para el superusuario aplica el filtro `?empresa_id=` y deja en `data` lo que pintan
    `core/_filtro_entorno.html` y la columna de entorno. Devuelve (qs, url_vars)."""
    data['ver_entorno'] = plataforma = es_plataforma(request)
    data['entorno_sel'] = ''
    if not plataforma:
        return qs, url_vars
    from seguridad.models import Empresa
    data['entornos'] = Empresa.objects.filter(status=True).order_by('-es_principal', 'nombre')
    valor = (request.GET.get(PARAMETRO_ENTORNO) or '').strip()
    if valor.isdigit():
        qs = qs.filter(**{campo or campo_entorno(qs.model): int(valor)})
        data['entorno_sel'] = int(valor)
        url_vars += '&%s=%s' % (PARAMETRO_ENTORNO, valor)
    return qs, url_vars


def entorno_de(obj):
    """La empresa de una fila cualquiera, siguiendo `campo_entorno` de su modelo."""
    valor = obj
    for parte in campo_entorno(type(obj)).split('__'):
        valor = getattr(valor, parte, None)
        if valor is None:
            return None
    return valor
