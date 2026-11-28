# -*- coding: utf-8 -*-
"""Correo al cliente cuando su emision queda CREADA en la aseguradora.

Lleva el numero de poliza, el plan, la forma de pago, el total mensual y el boton
"Pagar ahora" con el `payment_link` que devolvio la aseguradora. Copia oculta al
duenio del broker, igual que el correo de la cotizacion.

Nunca lanza: si el correo falla, la emision ya quedo hecha y el error va al log.
"""
import logging
import traceback

logger = logging.getLogger(__name__)


def enviar_correo_emision(request, emision, cp, token=''):
    from django.conf import settings

    from core.custom_middleware import get_empresa_actual
    from core.email_config import send_html_mail
    from cotizador_am.funciones_cotizador_am import (_info_asesor_de_empresa,
                                                      administrador_de_empresa)
    from cotizador_am.view_emitir_cliente import _preview_context

    print(f'[correo_emision] inicio: emision={getattr(emision, "pk", None)}', flush=True)
    try:
        if emision is None or emision.con_error:
            print('[correo_emision] emision con error: no se envia', flush=True)
            return False

        cliente = getattr(cp.cotizacion, 'cliente', None)
        email = (emision.contratante_email or (cliente.email if cliente else '') or '').strip().lower()
        if not email:
            logger.info('correo_emision: emision %s sin correo del cliente', emision.pk)
            print('[correo_emision] sin correo del cliente', flush=True)
            return False
        if not (getattr(settings, 'EMAIL_HOST_PASSWORD', '') or '').strip():
            logger.warning('correo_emision: sin credencial SMTP, no se envia la emision %s', emision.pk)
            print('[correo_emision] EMAIL_HOST_PASSWORD vacio: no se envia', flush=True)
            return False

        enlace = ''
        if token:
            try:
                base = request.build_absolute_uri('/')[:-1]
                enlace = f'{base}/cotizar/emitir/?id={token}&cp={cp.pk}'
            except Exception:
                enlace = ''

        empresa = getattr(cp.cotizacion, 'empresa', None) or get_empresa_actual()
        datos = _preview_context(emision, cp)
        datos.update({
            'enlace_detalle': enlace,
            'asesor_info': _info_asesor_de_empresa(empresa, getattr(cp.cotizacion, 'asesor', None)),
        })

        copias = []
        owner = administrador_de_empresa(empresa)
        if owner and owner.email and owner.email.strip().lower() != email:
            copias.append(owner.email.strip().lower())

        # El contrato personalizado va adjunto: el cliente se queda con lo que aceptó.
        adjuntos = []
        try:
            from cotizador_am.view_contrato import generar_contrato_pdf
            pdf, nombre_pdf = generar_contrato_pdf(request, cp, emision)
            adjuntos.append({'filename': nombre_pdf, 'content': pdf, 'mimetype': 'application/pdf'})
        except Exception:
            logger.exception('correo_emision: no se pudo adjuntar el contrato de la emision %s', emision.pk)
        datos['contrato_adjunto'] = bool(adjuntos)

        numero = emision.policy_number or 'en tramite'
        send_html_mail(
            subject=f'Su poliza {numero} fue emitida · complete su pago',
            html_template='cotizador_am/email/emision.html',
            datos=datos,
            recipient_list=[email],
            recipient_list_cc=copias,
            adjuntosrender=adjuntos or None,
        )
        print(f'[correo_emision] enviado a {email} (copia: {copias})', flush=True)
        return True
    except Exception:
        print('[correo_emision] ERROR:', flush=True)
        traceback.print_exc()
        logger.exception('correo_emision: no se pudo enviar el correo de la emision %s',
                         getattr(emision, 'pk', None))
        return False
