# -*- coding: utf-8 -*-
"""«¿Perdió su cotización?» — el cliente recupera sus cotizaciones con su cédula.

URL: /cotizar/mis-cotizaciones/

Flujo:
  1. Escribe su cédula.
  2. Le llega un código de 6 dígitos al CORREO REGISTRADO (no al que escriba ahora).
  3. Con el código correcto ve sus cotizaciones y pólizas de ESTE bróker, con los mismos
     enlaces firmados que recibió por correo (y desde ahí ALMA sabe qué cotización es).

Seguridad:
  * Con solo la cédula no se muestra nada: hace falta el acceso al correo registrado.
  * El código vive 10 minutos en la caché (sin tablas nuevas), guardado como hash.
  * Máximo 5 intentos por código y 3 envíos cada 15 minutos por cédula.
  * La sesión verificada dura 30 minutos y se acota a la empresa del dominio.
"""
import hashlib
import hmac
import logging
import secrets
import time
from datetime import date

from django.core.cache import caches
from django.http import HttpResponseRedirect
from django.shortcuts import render

from core.funciones import addData
from cotizador_am.funciones_cotizador_am import cotimedica_habilitado_required

logger = logging.getLogger(__name__)

TTL_CODIGO = 10 * 60          # el código vence a los 10 minutos
MAX_INTENTOS = 5              # intentos por código
MAX_ENVIOS = 3                # envíos por ventana
VENTANA_ENVIOS = 15 * 60      # ventana de 15 minutos
TTL_SESION = 30 * 60          # la consulta verificada dura 30 minutos
CLAVE_SESION = 'mis_cotizaciones'


def _cache():
    try:
        return caches['general']
    except Exception:
        return caches['default']


def _empresa_id(request):
    return getattr(getattr(request, 'empresa', None), 'pk', None) or 0


def _k(request, cedula, sufijo):
    return f'miscot:{_empresa_id(request)}:{cedula}:{sufijo}'


def _hash(codigo):
    return hashlib.sha256(codigo.encode('utf-8')).hexdigest()


def _enmascarar(email):
    usuario, _, dominio = (email or '').partition('@')
    if not dominio:
        return ''
    visible = usuario[:1] + '***' + (usuario[-1:] if len(usuario) > 2 else '')
    return f'{visible}@{dominio}'


def _cliente(cedula):
    from cotizador_am.models import Cliente
    manager = getattr(Cliente, 'todos', Cliente.objects)
    return manager.filter(documento=cedula, status=True).order_by('-pk').first()


def _sesion_valida(request):
    s = request.session.get(CLAVE_SESION) or {}
    if not s or s.get('empresa') != _empresa_id(request) or time.time() > s.get('vence', 0):
        request.session.pop(CLAVE_SESION, None)
        return None
    return s.get('cedula')


def _enviar_codigo(request, cedula):
    """Genera y envía el código. Devuelve (ok, mensaje, correo_enmascarado)."""
    from django.conf import settings

    from core.email_config import send_html_mail

    cache = _cache()
    envios = cache.get(_k(request, cedula, 'envios')) or 0
    if envios >= MAX_ENVIOS:
        return False, 'Ya enviamos varios códigos. Espere unos minutos e intente de nuevo.', ''

    cliente = _cliente(cedula)
    email = ((cliente.email if cliente else '') or '').strip().lower()
    if not email:
        # Mismo mensaje haya o no haya cliente: no se revela si la cédula está registrada.
        return True, 'Si la cédula tiene cotizaciones con nosotros, le enviamos un código a su correo registrado.', ''

    codigo = f'{secrets.randbelow(1_000_000):06d}'
    cache.set(_k(request, cedula, 'codigo'), {'hash': _hash(codigo), 'intentos': 0}, TTL_CODIGO)
    cache.set(_k(request, cedula, 'envios'), envios + 1, VENTANA_ENVIOS)

    if getattr(settings, 'DEBUG', False):
        print(f'[mis_cotizaciones] codigo para {cedula}: {codigo} (solo se muestra con DEBUG)', flush=True)

    if (getattr(settings, 'EMAIL_HOST_PASSWORD', '') or '').strip():
        send_html_mail(
            subject=f'Su código de verificación: {codigo}',
            html_template='cotizador_am/email/codigo_verificacion.html',
            datos={'codigo': codigo, 'nombre': ((cliente.nombres or '') if cliente else '').title(),
                   'minutos': TTL_CODIGO // 60},
            recipient_list=[email],
            recipient_list_cc=[],
        )
    else:
        logger.warning('mis_cotizaciones: sin SMTP, el código no se envió por correo')
    return True, 'Le enviamos un código de 6 dígitos a su correo registrado.', _enmascarar(email)


def _verificar(request, cedula, codigo):
    cache = _cache()
    clave = _k(request, cedula, 'codigo')
    guardado = cache.get(clave)
    if not guardado:
        return False, 'El código venció o no se solicitó. Pida uno nuevo.'
    if guardado['intentos'] >= MAX_INTENTOS:
        cache.delete(clave)
        return False, 'Demasiados intentos. Pida un código nuevo.'
    if not hmac.compare_digest(guardado['hash'], _hash((codigo or '').strip())):
        guardado['intentos'] += 1
        cache.set(clave, guardado, TTL_CODIGO)
        restantes = MAX_INTENTOS - guardado['intentos']
        return False, f'El código no es correcto. Le quedan {restantes} intento{"s" if restantes != 1 else ""}.'
    cache.delete(clave)
    request.session[CLAVE_SESION] = {'cedula': cedula, 'empresa': _empresa_id(request),
                                     'vence': time.time() + TTL_SESION}
    return True, ''


def _listado(request, cedula):
    """Cotizaciones y pólizas de esta cédula EN ESTE bróker, con enlaces firmados."""
    from core.funciones import get_encrypt
    from cotizador_am.models import CotizacionAM

    filas = []
    qs = (CotizacionAM.objects
          .filter(cliente__documento=cedula, empresa=request.empresa, status=True)
          .exclude(estado='BORRADOR')
          .select_related('cliente')
          .order_by('-pk')[:20])
    for cot in qs:
        ok, token = get_encrypt({'pk': cot.pk})
        comun = cot.plan_grupo_comun()
        emision = cot.emision_vigente()
        pagada = bool(emision and (emision.status_api or '').upper() == 'PAID')
        filas.append({
            'cotizacion': cot,
            'plan': comun.plan if comun else None,
            'aseguradora': comun.aseguradora if comun else None,
            'total': cot.total_mensual_seleccionado,
            'emision': emision,
            'pagada': pagada,
            'por_pagar': bool(emision and emision.estado == 'CREADA' and not pagada and emision.payment_link),
            'enlace': f'/cotizar/cotienviada/?id={token}' if ok else '',
        })
    return filas


@cotimedica_habilitado_required
def mis_cotizaciones_view(request):
    data = {'titulo': 'Mis cotizaciones', 'modulo': 'Cotizador', 'ruta': request.path,
            'fecha': str(date.today())}
    addData(request, data)

    if request.method == 'POST':
        from core.validadores import es_cedula, es_ruc

        accion = request.POST.get('accion')
        cedula = (request.POST.get('cedula') or '').strip()
        if accion == 'salir':
            request.session.pop(CLAVE_SESION, None)
            return HttpResponseRedirect(request.path)
        if not (es_cedula(cedula) or es_ruc(cedula)):
            data.update({'paso': 'cedula', 'error': 'Ingrese una cédula (10 dígitos) o RUC (13) válido.',
                         'cedula': cedula})
            return render(request, 'cotizador_am/mis_cotizaciones.html', data)
        if accion == 'enviar':
            ok, mensaje, correo = _enviar_codigo(request, cedula)
            data.update({'paso': 'codigo' if ok else 'cedula', 'cedula': cedula,
                         'mensaje' if ok else 'error': mensaje, 'correo': correo})
            return render(request, 'cotizador_am/mis_cotizaciones.html', data)
        if accion == 'verificar':
            ok, error = _verificar(request, cedula, request.POST.get('codigo'))
            if ok:
                return HttpResponseRedirect(request.path)
            data.update({'paso': 'codigo', 'cedula': cedula, 'error': error})
            return render(request, 'cotizador_am/mis_cotizaciones.html', data)
        return HttpResponseRedirect(request.path)

    cedula = _sesion_valida(request)
    if cedula:
        data.update({'paso': 'listado', 'cedula': cedula, 'filas': _listado(request, cedula)})
    else:
        data['paso'] = 'cedula'
    return render(request, 'cotizador_am/mis_cotizaciones.html', data)
