# -*- coding: utf-8 -*-
"""Menú y permisos del ASESOR (el usuario dueño de un bróker).

El grupo `Asesor` ya existía pero estaba vacío y nadie asignado, así que el dueño
de un tenant entraba al panel y no veía absolutamente nada.

No se crean pantallas nuevas para él: las de Cotizaciones y Emisiones AM ya se
acotan solas por tenant (`cotizador_am/admin_views/_alcance.py`, que devuelve el
manager por empresa para todo el que no sea superusuario). Lo que faltaba era
dejarlas entrar:

  1. Un `ModuloGrupo` propio, «Mi cotizador», para que le aparezcan en SU menú y
     no colgando del árbol administrativo. Los `Modulo` son los mismos objetos:
     `ModuloGrupo.modulos` es M2M, así que una pantalla puede vivir en los dos
     menús sin duplicarse.
  2. El `GroupModulo` del grupo `Asesor` recibe esos módulos (es lo que mira
     `secure_module` para autorizar la URL).
  3. Los usuarios dueños de tenants NO principales entran al grupo.

Idempotente: se puede correr todas las veces que haga falta.

    .venv/Scripts/python.exe scripts/seed_modulos_asesor.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')

import django
django.setup()

from django.contrib.auth.models import Group

from autenticacion.models import Usuario
from seguridad.models import Empresa, GroupModulo, Modulo, ModuloGrupo

NOMBRE_GRUPO_MENU = 'Mi cotizador'
NOMBRE_GRUPO_PERMISOS = 'Asesor'

# URLs que el asesor puede usar tal cual: ya filtran por su empresa.
URLS_DEL_ASESOR = (
    '/cotimedica/admin/cotizaciones/',
    '/cotimedica/admin/emisiones/',
)

# Pantalla propia del asesor: no existe en el menú administrativo, así que si no
# está cargada se crea.
MODULO_PROPIO = {
    'url': '/seguridad/mientorno/',
    'nombre': 'Mi entorno',
    'icono': 'fas fa-store',
    'orden': 1,
}


def modulos_del_asesor():
    """Los `Modulo` existentes de esas URLs. El acceso lo da el Group, no el modulo."""
    encontrados = []
    for url in URLS_DEL_ASESOR:
        modulo = Modulo.objects.filter(url=url, status=True).first()
        if modulo is None:
            print('  [!] No existe el modulo %s — corra antes seed_modulos_am.py' % url)
            continue
        encontrados.append(modulo)

    propio, creado = Modulo.objects.get_or_create(
        url=MODULO_PROPIO['url'], defaults=MODULO_PROPIO)
    if creado:
        print('  modulo %s creado' % propio.url)
    elif not propio.status:
        propio.status = True
        propio.save()
    encontrados.append(propio)
    return encontrados


def grupo_de_menu(modulos):
    grupo, creado = ModuloGrupo.objects.get_or_create(
        nombre=NOMBRE_GRUPO_MENU,
        defaults={'icono': 'fas fa-briefcase', 'prioridad': 1},
    )
    if not creado:
        grupo.status = True
        grupo.save()
    print('  grupo de menu "%s" %s' % (NOMBRE_GRUPO_MENU, 'creado' if creado else 'actualizado'))
    for modulo in modulos:
        if not grupo.modulos.filter(pk=modulo.pk).exists():
            grupo.modulos.add(modulo)
            print('    + %s' % modulo.url)
    return grupo


def permisos_del_grupo(modulos):
    grupo = Group.objects.filter(name=NOMBRE_GRUPO_PERMISOS).first()
    if grupo is None:
        grupo = Group.objects.create(name=NOMBRE_GRUPO_PERMISOS)
        print('  grupo "%s" creado' % NOMBRE_GRUPO_PERMISOS)
    permisos, creado = GroupModulo.objects.get_or_create(group=grupo)
    if not creado and not permisos.status:
        permisos.status = True
        permisos.save()
    for modulo in modulos:
        if not permisos.modulos.filter(pk=modulo.pk).exists():
            permisos.modulos.add(modulo)
            print('    permiso + %s' % modulo.url)
    return grupo


def asignar_duenios(grupo):
    """Todo dueño de un tenant que no sea el principal es asesor."""
    empresas = Empresa._default_manager.filter(
        status=True, es_principal=False, usuario__isnull=False).select_related('usuario')
    for empresa in empresas:
        usuario = empresa.usuario
        if usuario.groups.filter(pk=grupo.pk).exists():
            continue
        usuario.groups.add(grupo)
        print('    %s (%s) -> grupo %s' % (usuario.username, empresa.nombre, grupo.name))


def main():
    print('Modulos del asesor:')
    modulos = modulos_del_asesor()
    if not modulos:
        print('Nada que asignar.')
        return
    print('Menu:')
    grupo_de_menu(modulos)
    print('Permisos:')
    grupo = permisos_del_grupo(modulos)
    print('Duenios de tenants:')
    asignar_duenios(grupo)
    print('Listo.')


if __name__ == '__main__':
    main()
