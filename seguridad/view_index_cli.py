from datetime import datetime

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render

from core.funciones import addData, secure_module


@login_required
@secure_module
def index_cli(request):
    data = {
        'titulo': 'Panel',
        'descripcion': 'Tu resumen.',
        'modulo': 'Menu',
        'ruta': '/',
        'fecha': datetime.now(),
    }
    addData(request, data)

    if request.method == 'POST' and request.POST.get('action') == 'bienvenida_vista':
        request.user.es_nuevo = False
        request.user.save(update_fields=['es_nuevo'])
        return JsonResponse({'error': False})

    return render(request, 'seguridad/index_cli.html', data)
