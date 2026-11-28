from django.shortcuts import redirect
from django.urls import re_path

from public.view_login import login_tienda
from .view_login import logout_user
from .view_usuarios import usuariosView

# Una sola pantalla de usuarios. Habia dos —«Administrativos» y «Clientes»— porque el
# rol vivia en `PerfilAdministrativo` / `PerfilCliente`; sin perfiles, la division no
# significaba nada y la mitad de las funciones (carga masiva, generar tenant) vivia en
# una sola de ellas.
autenticacion_urls = (
    {
        "nombre": "Usuarios",
        "url": 'usuario/',
        "vista": usuariosView,
    },
)

urlpatterns = [
    re_path(r'^login/', login_tienda, name='login_url'),
    re_path(r'^logout/', logout_user, name='logout_url'),
    # El enlace viejo sigue vivo: hay favoritos y modulos apuntando ahi.
    re_path(r'^personas/$', lambda request: redirect('/autenticacion/usuario/', permanent=True)),
]

for u in autenticacion_urls:
    urlpatterns.append(re_path(r'^{}$'.format(u["url"]), u["vista"]))
