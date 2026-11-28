# -*- coding: utf-8 -*-
"""Crea (o actualiza) un usuario ADMINISTRADOR y un usuario ASESOR para probar los roles.

  * Administrador: usuario normal (NO superusuario) en el grupo Administrador.
  * Asesor: en el grupo Asesor y duenio de la empresa elegida (por defecto la principal),
    asi en local (127.0.0.1) ve las cotizaciones y emisiones de esa empresa.

Pide los datos por teclado; la contrasena no se muestra al escribir.
Idempotente: si el usuario ya existe, actualiza sus datos y su contrasena.

Uso:
    python scripts/crear_usuarios_demo.py
"""
import getpass
import os
import sys
from pathlib import Path

import django

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')
django.setup()

from django.contrib.auth import get_user_model  # noqa: E402
from django.contrib.auth.models import Group  # noqa: E402
from django.db import transaction  # noqa: E402

from seguridad.models import Empresa  # noqa: E402

Usuario = get_user_model()
CAMPOS = {f.name for f in Usuario._meta.fields}


def pedir(texto, defecto=''):
    extra = f' [{defecto}]' if defecto else ''
    valor = input(f'  {texto}{extra}: ').strip()
    return valor or defecto


def pedir_clave():
    while True:
        c1 = getpass.getpass('  Contrasena (no se ve al escribir): ')
        c2 = getpass.getpass('  Repita la contrasena: ')
        if not c1:
            print('  La contrasena no puede estar vacia.')
        elif c1 != c2:
            print('  No coinciden, intente de nuevo.')
        elif len(c1) < 6:
            print('  Use al menos 6 caracteres.')
        else:
            return c1


def datos_usuario(rol, sugerido):
    print(f'\n=== {rol} ===')
    d = {
        'username': pedir('Usuario', sugerido),
        'first_name': pedir('Nombres'),
        'last_name': pedir('Apellidos'),
        'email': pedir('Correo'),
        'direccion': pedir('Direccion', 'Milagro'),
    }
    if 'documento' in CAMPOS:
        d['documento'] = pedir('Cedula (opcional)')
    d['password'] = pedir_clave()
    return d


def guardar(d, grupo, es_staff):
    clave = d.pop('password')
    username = d.pop('username')
    datos = {k: v for k, v in d.items() if k in CAMPOS and v != ''}
    u = Usuario.objects.filter(username=username).first()
    creado = u is None
    if creado:
        u = Usuario(username=username)
    for k, v in datos.items():
        setattr(u, k, v)
    u.is_active = True
    u.is_superuser = False
    u.is_staff = es_staff
    if 'status' in CAMPOS:
        u.status = True
    u.set_password(clave)
    u.save()
    g, _ = Group.objects.get_or_create(name=grupo)
    u.groups.add(g)
    print(f"  {'Creado' if creado else 'Actualizado'}: {username} -> grupo {grupo}")
    return u


def main():
    print('Crea un Administrador y un Asesor para probar los roles en local.')
    admin = datos_usuario('ADMINISTRADOR', 'administrador')
    asesor = datos_usuario('ASESOR', 'asesor')

    empresas = list(Empresa.objects.filter(status=True).order_by('id'))
    print('\nEmpresas (brokers):')
    for e in empresas:
        duenio = e.usuario.username if e.usuario_id else 'sin duenio'
        print(f'  {e.id}. {e.nombre} ({duenio})')
    principal = next((e for e in empresas if getattr(e, 'es_principal', False)), empresas[0])
    elegida = pedir('Id de la empresa que tendra al asesor como duenio', str(principal.id))
    empresa = next(e for e in empresas if str(e.id) == elegida)

    with transaction.atomic():
        guardar(admin, 'Administrador', es_staff=True)
        u_asesor = guardar(asesor, 'Asesor', es_staff=False)
        Empresa.objects.filter(pk=empresa.pk).update(usuario=u_asesor)
    print(f'  {u_asesor.username} queda como duenio de: {empresa.nombre}')
    print('\nOK. Entre en http://127.0.0.1:8000 con cada usuario para ver su menu.')


if __name__ == '__main__':
    main()
