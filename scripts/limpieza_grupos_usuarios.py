# -*- coding: utf-8 -*-
"""Limpieza de grupos, usuarios y sidebar heredados de backmanageria.

Deja: 3 roles (Administrador / Asesor / Cliente), 1 usuario (admin),
las 17 URLs de sidebar que resuelven y 4 secciones consolidadas.
Script de un solo uso; el respaldo previo esta en backups/.
"""
import os

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')
django.setup()

from django.apps import apps
from django.contrib.auth.models import Group
from django.db import connection, transaction
from django.urls import get_resolver
from django.urls.exceptions import Resolver404

from autenticacion.models import Usuario
from seguridad.models import GroupModulo, Modulo, ModuloGrupo

SECCIONES_VIVAS = {
    'Administracion de usuarios': ['/autenticacion/usuario/', '/autenticacion/personas/'],
    'Areas geograficas': ['/area-geografica/pais/', '/area-geografica/provincia/',
                          '/area-geografica/ciudad/'],
    'Configuracion': ['/seguridad/configuracion/', '/seguridad/terminosycondiciones/',
                      '/seguridad/administracion-mails/', '/seguridad/webpush-broadcast/',
                      '/seguridad/crons/'],
    'Sistemas': ['/seguridad/grupo/', '/seguridad/modulogrupo/', '/seguridad/arbol-de-url/',
                 '/seguridad/arbol-de-grupos-url/', '/seguridad/modulo/urls/',
                 '/seguridad/auditoria/', '/seguridad/databasebackup/'],
}

AUDIT = ('usuario_creacion', 'usuario_modificacion')

_resolver = get_resolver()


def resuelve(url):
    try:
        _resolver.resolve(url)
        return True
    except Resolver404:
        return False


def filas_huerfanas_de(ids):
    """Filas que apuntan al usuario desde tablas sin modelo Django (apps borradas).

    Son restos de agents_ai / crm: la tabla sigue en Postgres con su FK, asi que
    bloquean el DELETE del usuario aunque Django ya no las conozca.
    """
    with connection.cursor() as c:
        c.execute("""SELECT c.table_name, c.column_name
                     FROM information_schema.key_column_usage c
                     JOIN information_schema.referential_constraints r
                       ON r.constraint_name = c.constraint_name
                     JOIN information_schema.constraint_column_usage u
                       ON u.constraint_name = r.unique_constraint_name
                     WHERE u.table_name = 'autenticacion_usuario'
                       AND c.table_schema = 'public'""")
        refs = c.fetchall()
    modeladas = {m._meta.db_table for m in apps.get_models()}
    for tabla, col in refs:
        if tabla in modeladas:
            continue
        with connection.cursor() as c:
            c.execute('DELETE FROM "%s" WHERE %s = ANY(%%s)' % (tabla, col), [ids])
            print('  huerfana limpiada: {}.{} ({} filas)'.format(tabla, col, c.rowcount))


with transaction.atomic():
    admin = Usuario.objects.get(username='admin')

    # ---------- 1. USUARIOS ----------
    a_borrar = Usuario.objects.exclude(pk=admin.pk)
    ids = list(a_borrar.values_list('pk', flat=True))

    for modelo in apps.get_models():
        for f in modelo._meta.get_fields():
            if not getattr(f, 'many_to_one', False) or getattr(f, 'related_model', None) is not Usuario:
                continue
            qs = modelo.objects.filter(**{f.name + '_id__in': ids})
            n = qs.count()
            if not n:
                continue
            if f.name in AUDIT:
                qs.update(**{f.name + '_id': admin.pk})
                print('  reapuntado a admin: {}.{} ({})'.format(modelo.__name__, f.name, n))
            else:
                qs.delete()
                print('  borrado: {}.{} ({} filas)'.format(modelo.__name__, f.name, n))

    filas_huerfanas_de(ids)
    print('USUARIOS borrados:', a_borrar.delete())

    # ---------- 2. GRUPOS ----------
    Group.objects.filter(name='Agentes IA').delete()
    g_staff = Group.objects.filter(pk=2).first()
    if g_staff:
        g_staff.name = 'Asesor'
        g_staff.save()
    print('GRUPOS:', list(Group.objects.values_list('pk', 'name')))

    # ---------- 3. MODULOS (urls del sidebar) ----------
    rotos = [m.pk for m in Modulo.objects.all() if not resuelve(m.url)]
    Modulo.objects.filter(pk__in=rotos).delete()
    print('MODULOS rotos borrados:', len(rotos), '| quedan:', Modulo.objects.count())

    # ---------- 4. SECCIONES ----------
    ModuloGrupo.objects.exclude(nombre__in=SECCIONES_VIVAS.keys()).delete()
    for prioridad, (nombre, urls) in enumerate(SECCIONES_VIVAS.items(), start=1):
        sec = ModuloGrupo.objects.filter(nombre=nombre).first() or ModuloGrupo(nombre=nombre,
                                                                              icono='fas fa-cog')
        sec.prioridad = prioridad
        sec.status = True
        sec.save()
        sec.modulos.set(Modulo.objects.filter(url__in=urls))
        print('  seccion {} -> {} urls'.format(nombre, sec.modulos.count()))

    # ---------- 5. GroupModulo (urls por rol) ----------
    todas = list(Modulo.objects.all())
    reparto = {
        'Administrador': todas,
        'Asesor': list(Modulo.objects.filter(url='/autenticacion/personas/')),
        'Cliente': [],
    }
    GroupModulo.objects.exclude(group__name__in=reparto.keys()).delete()
    for nombre, mods in reparto.items():
        g = Group.objects.filter(name=nombre).first()
        if not g:
            continue
        gm = GroupModulo.objects.filter(group=g).first() or GroupModulo(group=g)
        gm.save()
        gm.modulos.set(mods)
        print('  rol {} -> {} urls'.format(nombre, gm.modulos.count()))

print('LIMPIEZA OK')
