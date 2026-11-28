from django.shortcuts import render

from core.funciones import addData
from seguridad.view_index import index


def landing_view(request):
    data = {
        'titulo': 'Inicio',
        'url_auth': True,
        'equipo': [],
        'sugeridas': [],
    }
    addData(request, data)
    from ia.disponibilidad import ia_activa
    if ia_activa(request):
        from ia.am.prompts import BOT_NOMBRE_DEFAULT
        from ia.credencial_prueba import config_ia
        config = config_ia(request.empresa, request)
        data['nombre_bot'] = (config.nombre_bot if config else '') or BOT_NOMBRE_DEFAULT
    return render(request, 'public/landing/landing.html', data)


def home_view(request):
    """Qué se ve al entrar por la raíz, según por dónde se entró.

    En el dominio de un bróker la raíz ES el cotizador: quien llega ahí es un
    cliente que viene a cotizar, no a entrar al sistema. En el dominio principal
    se mantiene la landing, que es la cara del producto y donde está el acceso.
    """
    if request.user.is_authenticated:
        return index(request)

    empresa = getattr(request, 'empresa', None)
    if empresa is not None and getattr(empresa, 'pk', None) and not empresa.es_principal:
        from cotizador_am.view_cotizar import cotizar_view
        return cotizar_view(request)

    return landing_view(request)
