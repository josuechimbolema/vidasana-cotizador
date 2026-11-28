# -*- coding: utf-8 -*-
"""«Mi entorno»: el asesor edita la marca y el contacto de SU bróker.

Es la misma fila de `Empresa` que el administrador toca desde Tenants —una sola
verdad, tres puertas— pero recortada a lo que le corresponde: nombre, logos,
colores, correo, teléfono y dirección. El subdominio y el dominio propio no se
tocan desde acá.

Importa más de lo que parece: de estos campos salen el botón de WhatsApp del
cotizador y el contacto que el asistente le entrega al cliente cuando pide hablar
con alguien. Mientras estén vacíos, el portal cae al teléfono del usuario dueño
—el respaldo del tenant recién creado— y si ese también falta, no hay botón.

La empresa NO se elige por parámetro: es la del host. Entrar por el dominio de un
bróker es entrar a su entorno, así que no hay forma de editar el de otro desde
acá ni equivocándose de URL.
"""
import sys
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import redirect, render

from core.custom_models import FormError
from core.funciones import addData, log, secure_module
from core.funciones_adicionales import salva_logs
from seguridad.forms import MiEntornoForm


@login_required
@secure_module
def miEntornoView(request):
    empresa = getattr(request, 'empresa', None)
    if empresa is None or not getattr(empresa, 'pk', None):
        messages.error(request, 'Esta pantalla se abre desde el dominio de tu cotizador.')
        return redirect('/panel/')

    data = {
        'titulo': 'Mi entorno',
        'descripcion': 'La marca y el contacto que ven tus clientes en el cotizador.',
        'modulo': 'Mi cotizador',
        'ruta': request.path,
        'fecha': str(date.today()),
    }
    addData(request, data)

    if request.method == 'POST':
        res_json = []
        action = request.POST.get('action', '')
        try:
            with transaction.atomic():
                if action == 'change':
                    form = MiEntornoForm(request.POST, request.FILES,
                                         instance=empresa, request=request)
                    if form.is_valid():
                        form.save()
                        log('Modifico los datos de su entorno', request, 'change',
                            obj=empresa.pk)
                        messages.success(request, 'Datos de tu entorno actualizados.')
                        res_json.append({'error': False, 'to': request.path})
                    else:
                        raise FormError(form)
                else:
                    res_json.append({'error': True, 'message': 'Acción no reconocida.'})
        except ValueError as ex:
            res_json.append({'error': True, 'message': str(ex)})
        except FormError as ex:
            res_json.append(ex.dict_error)
        except Exception as ex:
            salva_logs(request, __file__, request.method, action, type(ex).__name__,
                       'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
            res_json.append({'error': True, 'message': 'Intente nuevamente'})
        return JsonResponse(res_json, safe=False)

    data['form'] = MiEntornoForm(instance=empresa)
    data['empresa_actual'] = empresa
    data['pk'] = empresa.pk
    return render(request, 'seguridad/mi_entorno/form.html', data)
