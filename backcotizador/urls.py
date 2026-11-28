"""
   Django 4.1
"""
from django.contrib import admin
from django.urls import path

from area_geografica.urls import area_geografica_urls
from core.funciones import db_table_exists
from django.contrib import admin
from django.urls import path, include, re_path
from django.views.generic import RedirectView
from django.views.static import serve

from autenticacion.urls import autenticacion_urls
from cotizador_am.admin_urls import cotizador_am_urls
from ia.urls_admin import ia_urls
from autenticacion.view_perfil import perfilView
from core.ajax import ConsultasAjax
from backcotizador.view_clearsitedata import clearSiteDataView
from backcotizador.view_health import health_view
from backcotizador import settings
from backcotizador.view_redirect import redirectView, redirectToUrlView
from seguridad.models import Configuracion, Modulo
from seguridad.urls import seguridad_urls
from seguridad.view_index import index
from public.view_landing import home_view
from django.conf.urls.static import static
from core.consultas import consultas
from seguridad.view_notificaciones import notificacionesView

confi = Configuracion.get_instancia()
icon_url = confi.ico.url if confi.ico else ""
favicon_view = RedirectView.as_view(url=icon_url, permanent=True)
urls_sistema = (
    {
        "nombre": "Áreas Geográficas",
        "url": "area-geografica/",
        "sub_urls": area_geografica_urls,
        "include": include('area_geografica.urls'),
        "name": None,
        "vista": None
    },
    {
        "nombre": "Autenticación",
        "url": 'autenticacion/',
        "sub_urls": autenticacion_urls,
        "include": include('autenticacion.urls'),
        "name": None,
        "vista": None
    },
    {
        "nombre": "Seguridad",
        "url": 'seguridad/',
        "sub_urls": seguridad_urls,
        "include": include('seguridad.urls'),
        "name": None,
        "vista": None
    },
    {
        "nombre": "Asistencia Médica",
        "url": 'cotimedica/admin/',
        "sub_urls": cotizador_am_urls,
        "include": include('cotizador_am.admin_urls'),
        "name": None,
        "vista": None
    },
    {
        "nombre": "Asistente IA",
        "url": 'ia/admin/',
        "sub_urls": ia_urls,
        "include": include('ia.urls_admin'),
        "name": None,
        "vista": None
    },
)

urlpatterns = [
    path('admin/', admin.site.urls),
    path('health/', health_view, name='health_check'),
    path('', home_view),
    path('panel/', index),
    path('notificaciones/', notificacionesView),
    path('perfilpanel/', perfilView),
    path('consultas/', consultas, name='Consultas API'),
    path('ajaxrequest/', ConsultasAjax.as_view(), name='Ajax Consultas v1'),
    path('ajaxrequest/<slug:accion>', ConsultasAjax.as_view(), name='Ajax Consultas v1'),
    path('ajaxrequest/<slug:accion>/<str:pk>', ConsultasAjax.as_view(), name='Ajax Consultas v1'),
    path('redirect-to-url/<int:pk>/', redirectToUrlView),
    # urls apache
    re_path(r'^favicon\.ico', favicon_view),
    path('clear-site-data/', clearSiteDataView),
    # select2
    path("select2/", include("django_select2.urls")),
    # Cotizador publico: fuera de urls_sistema porque no va al sidebar ni pide login.
    path('cotizar/', include('cotizador_am.urls_publicas')),
    # Chat del asistente: lo llama el widget del cotizador publico, sin login.
    path('cotimedica-ia/', include('ia.urls')),
    path('', include('public.urls')),
    #webpush
    path('webpush/', include('webpush.urls')),
    # pwa
    path('', include('pwa.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
else:
    urlpatterns += [re_path(r'^static/(?P<path>.*)$', serve, {'document_root': settings.STATIC_ROOT}),
                    re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}), ]

for u in urls_sistema:
    if u["vista"] and not u["include"]:
        if u["name"]:
            urlpatterns.append(path('{}'.format(u["url"]), u["vista"], name=u["name"]))
        else:
            urlpatterns.append(path('{}'.format(u["url"]), u["vista"]))
    elif not u["vista"] and u["include"]:
        if u["name"]:
            urlpatterns.append(path('{}'.format(u["url"]), u["include"], name=u["name"]))
        else:
            urlpatterns.append(path('{}'.format(u["url"]), u["include"]))

if db_table_exists(Modulo._meta.db_table):
    qs_modulos = Modulo.objects.filter(status=True)
    for u in urls_sistema:
        url = "/{}".format(u["url"])
        modulos = qs_modulos.filter(url__startswith=url)
        if u["sub_urls"]:
            for su in u["sub_urls"]:
                mod_url = "/{}{}".format(u["url"], su["url"])

admin.site.site_header = "{} {}".format("Administración", "backcotizador")
admin.site.site_title = "{} {}".format("Administración", "backcotizador")
