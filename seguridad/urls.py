from django.urls import path, re_path

from .cambiar_sesion_view import cambiarSesionView, regresarSesionView
from .view_arbol_modulogrupo import arbol_modulo_grupo
from .view_auditoria import auditoria
from .view_credenciales_api import credencialesApiView
from .view_configuracion import configuracion
from .view_configuracion_terminos import confiTerminos
from .view_databasebackup import databaseBackupView
from .view_grupo import grupo
from .view_grupourls import grupoUrlsView
from .view_modulo import modulo
from .view_modulogrupo import modulo_grupo
from .view_mientorno import miEntornoView
from .view_modulos_sistema import modulossistemaView
from .view_tenants import tenantsView
from .adm_crons import cronsView
from .view_webpush_broadcast import webpush_broadcast
from .view_grupo_activo import cambiar_grupo_activo_view

seguridad_urls = (
    {
        # La unica pantalla de este modulo pensada para el ASESOR, no para el
        # administrador: edita la marca y el contacto de SU propia empresa.
        "nombre": "Mi entorno",
        "url": 'mientorno/',
        "vista": miEntornoView,
    },
    {
        "nombre": "Administración del Sitio",
        "url": 'configuracion/',
        "vista": configuracion,
    },
    {
        "nombre": "Terminos y Condiciones",
        "url": 'terminosycondiciones/',
        "vista": confiTerminos,
    },
    {
        "nombre": "Tenants",
        "url": 'tenants/',
        "vista": tenantsView,
    },
    {
        "nombre": "Roles de Usuario",
        "url": 'grupo/',
        "vista": grupo,
    },
    {
        "nombre": "Administrar Sidebar",
        "url": 'modulogrupo/',
        "vista": modulo_grupo,
    },
    {
        "nombre": "Árbol de Urls",
        "url": 'arbol-de-url/',
        "vista": modulo,
    },
    {
        "nombre": "Árbol de Grupos",
        "url": 'arbol-de-grupos-url/',
        "vista": arbol_modulo_grupo
    },
    {
        "nombre": "Credenciales de APIs",
        "url": 'credenciales-api/',
        "vista": credencialesApiView,
    },
    {
        "nombre": "Auditoría",
        "url": 'auditoria/',
        "vista": auditoria,
    },
    {
        "nombre": "Mantenimiento Urls",
        "url": 'modulo/urls/',
        "vista": modulossistemaView,
    },
    {
        "nombre": "Database Backup",
        "url": 'databasebackup/',
        "vista": databaseBackupView,
    },
    {
        "nombre": "Tareas programadas",
        "url": 'crons/',
        "vista": cronsView,
    },
    {
        "nombre": "Push broadcast",
        "url": 'webpush-broadcast/',
        "vista": webpush_broadcast,
    },
)

urlpatterns = [
    path('grupo/urls/<int:pk>/<slug:slug_name>/', grupoUrlsView),
    path('cambiar-sesion/', cambiarSesionView),
    path('regresar-sesion/', regresarSesionView),
    path('grupo-activo/<str:grupo_id>/', cambiar_grupo_activo_view),
]

for u in seguridad_urls:
    urlpatterns.append(re_path(r'^{}$'.format(u["url"]), u["vista"]))
