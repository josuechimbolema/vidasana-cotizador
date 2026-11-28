"""Selector del grupo activo del sidebar.

Reemplaza a `view_perfil_activo`: ya no hay perfiles (administrativo/cliente),
el rol de una persona son sus `Group`. Acá se elige cuál de esos grupos ver en
el menú, o «todos» para no filtrar. Es solo presentación: el permiso por URL
(`core.funciones.secure_module`) sigue mirando todos los grupos del usuario.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect


@login_required
def cambiar_grupo_activo_view(request, grupo_id):
    if str(grupo_id) in ('0', 'todos'):
        request.session['grupo_activo_id'] = None
    elif request.user.groups.filter(pk=grupo_id).exists():
        request.session['grupo_activo_id'] = int(grupo_id)
    else:
        messages.error(request, 'No tienes ese rol.')
    return redirect('/panel/')
