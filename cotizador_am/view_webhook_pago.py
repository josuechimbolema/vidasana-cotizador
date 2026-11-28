# -*- coding: utf-8 -*-
"""Webhook de pago de Vida Buena: la aseguradora avisa que el cliente pago su poliza.

    POST /cotizar/webhook/pago/
    Authorization: Bearer <VIDA_BUENA_AM.Token>
    {"issuance_id": "...", "policy_number": "...", "status": "PAID", "paid_at": "..."}

Busca la EmisionAM por `issuance_id` y deja `status_api = PAID`. No hace falta
migracion: el campo ya existe y el detalle de la emision ya lo muestra.

Seguridad: el aviso llega sin sesion (lo manda un servidor, no un navegador), asi que se
exime de CSRF y se valida con el token de la integracion, comparado en tiempo constante.
Es idempotente: si la aseguradora repite el aviso, la respuesta es la misma.
"""
import hmac
import json
import logging

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

logger = logging.getLogger('django.request')


def _token_recibido(request):
    cabecera = (request.headers.get('Authorization') or '').strip()
    if cabecera.lower().startswith('bearer '):
        return cabecera[7:].strip()
    return (request.headers.get('X-Webhook-Token') or '').strip()


@csrf_exempt
@require_POST
def webhook_pago_view(request):
    from cotizador_am.models import EmisionAM
    from cotizador_am.vidabuena.trazabilidad import TrazaEmisionAM, registrar_traza_emision_am
    from seguridad.funciones_credenciales_api import get_credencial

    try:
        datos = json.loads((request.body or b'{}').decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({'ok': False, 'error': 'JSON invalido'}, status=400)

    issuance_id = str(datos.get('issuance_id') or '').strip()
    if not issuance_id:
        return JsonResponse({'ok': False, 'error': 'Falta issuance_id'}, status=400)

    manager = getattr(EmisionAM, 'todos', EmisionAM.objects)
    emision = (manager.filter(issuance_id=issuance_id, status=True)
               .select_related('empresa').order_by('-pk').first())
    if emision is None:
        return JsonResponse({'ok': False, 'error': 'Emision no encontrada'}, status=404)

    esperado = (get_credencial('VIDA_BUENA_AM.Token', None, empresa=emision.empresa) or '').strip()
    if not esperado or not hmac.compare_digest(_token_recibido(request), esperado):
        logger.warning('webhook_pago: token invalido para la emision %s', emision.pk)
        return JsonResponse({'ok': False, 'error': 'No autorizado'}, status=401)

    estado = str(datos.get('status') or 'PAID').strip().upper()[:80]
    ya_estaba = emision.status_api == estado
    if not ya_estaba:
        emision.status_api = estado
        emision.save(update_fields=['status_api'])

    with TrazaEmisionAM(empresa=emision.empresa, cotizacion_am_id=emision.cotizacion_id,
                        emision_id=emision.pk):
        registrar_traza_emision_am(
            url=request.build_absolute_uri(), accion='WEBHOOK PAGO', datos=datos,
            respuesta='[HTTP 200] status_api={}{}'.format(estado, ' (repetido)' if ya_estaba else ''),
            empresa=emision.empresa, emision_id=emision.pk,
            cotizacion_am_id=emision.cotizacion_id)

    if estado == 'PAID' and not ya_estaba:
        enviar_correo_pago(emision, datos.get('paid_at'))

    return JsonResponse({'ok': True, 'emision_id': emision.pk,
                         'policy_number': emision.policy_number, 'status_api': estado})


def enviar_correo_pago(emision, fecha_pago=None):
    """Comprobante al cliente cuando la aseguradora confirma el pago. Nunca lanza."""
    try:
        from django.conf import settings

        from core.email_config import send_html_mail
        from cotizador_am.view_emitir_cliente import _presentacion_plan

        email = (emision.contratante_email or '').strip().lower()
        if not email or not (getattr(settings, 'EMAIL_HOST_PASSWORD', '') or '').strip():
            print(f'[correo_pago] emision {emision.pk}: sin correo o sin SMTP, no se envia', flush=True)
            return False
        total = None
        if emision.plan_cotizado_id:
            total = _presentacion_plan(emision.plan_cotizado)['total_mensual']
        send_html_mail(
            subject=f'Pago recibido · póliza {emision.policy_number}',
            html_template='cotizador_am/email/pago.html',
            datos={'emision': emision, 'fecha_pago': fecha_pago or '', 'total_mensual': total},
            recipient_list=[email],
            recipient_list_cc=[],
        )
        print(f'[correo_pago] comprobante enviado a {email}', flush=True)
        return True
    except Exception:
        logger.exception('webhook_pago: no se pudo enviar el comprobante de la emision %s', emision.pk)
        return False
