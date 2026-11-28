"""Servicio de emisión Vida Buena: arma el multipart, llama a la API y persiste
la ``EmisionAM`` con su respuesta. Es el punto único que usa la vista de emisión.

``secciones`` es el payload ANIDADO (tal como lo piensa el negocio):

    {
        'contractor': {'identification_type': 'C', 'identification_number': '...', ...},
        'insured':    {'identification_type': 'C', ..., 'preexistences': [{'disease_id': 1869, ...}]},
        'dependents': [{'identification_type': 'C', ..., 'preexistences': [...]}, ...],
        'plan':       {'plan_id': '1701', 'dental_plan': 'B', 'telemedicina': True},
        'payment':    {'payment_type': 'CASH', 'bank_financial': '1', ...},
        'refund_data':{...},
        'accept_terms': True, 'accept_lack': True,
    }

``aplanar_payload`` lo convierte a las claves con corchetes que espera la API
(``contractor[name]``, ``dependents[0][preexistences][0][disease_id]``, …).
"""
import json

from cotizador_am.vidabuena.api_requests import RequestCrearEmisionVB
from cotizador_am.vidabuena.trazabilidad import TrazaEmisionAM


def _flatten(prefix, value, out):
    if isinstance(value, dict):
        for k, v in value.items():
            _flatten('{}[{}]'.format(prefix, k) if prefix else str(k), v, out)
    elif isinstance(value, (list, tuple)):
        for i, v in enumerate(value):
            _flatten('{}[{}]'.format(prefix, i), v, out)
    else:
        if value is None:
            value = ''
        elif isinstance(value, bool):
            value = 'true' if value else 'false'
        out[prefix] = value


def aplanar_payload(secciones):
    """Dict anidado → dict plano con claves ``a[b][0][c]`` (multipart form-data)."""
    out = {}
    _flatten('', secciones or {}, out)
    return out


SIN_RESPUESTA_ASEGURADORA = 'La aseguradora no devolvió ningún detalle del error.'

MAX_DETALLE = 1500


def _detalle_tecnico(cuerpo, resp):
    """Mensaje crudo de la aseguradora: ``[HTTP nnn] message`` + clase y archivo:línea.

    El stack completo (decenas de frames) NO entra acá: sigue entero en
    ``EmisionAM.respuesta_cruda`` y en la traza. Acá va lo que identifica la
    falla para reportársela a la aseguradora.

    Sale en la pantalla del cliente (``/cotizar/emitir/``, pública y sin login):
    es una decisión tomada a propósito para no quedar a ciegas cuando la API de
    ellos falla. El template escapa el HTML antes de pintarlo.
    """
    cuerpo = cuerpo or {}
    resp = resp or {}
    status = resp.get('status_code') or 0
    mensaje = (cuerpo.get('message') or (resp.get('text') or '').strip()
               or SIN_RESPUESTA_ASEGURADORA)
    partes = ['{}{}'.format('[HTTP {}] '.format(status) if status else '',
                            mensaje[:MAX_DETALLE])]
    if cuerpo.get('exception'):
        partes.append(str(cuerpo['exception']))
    if cuerpo.get('file'):
        partes.append('{}:{}'.format(cuerpo.get('file'), cuerpo.get('line') or ''))
    return '\n'.join(partes)


def _detallar_error(cuerpo, resp):
    """Arma un mensaje legible con TODOS los errores de validación de la API.

    La aseguradora (Laravel) responde ``{'message': '...(and N more errors)',
    'errors': {'campo': ['msg', ...], ...}}``. Aquí desplegamos cada campo con
    sus mensajes para no ocultar el "(and 1 more error)".

    Cuando el fallo es interno de ellos (5xx / excepción de Laravel) se devuelve
    el detalle técnico crudo en vez de un texto genérico: sin eso, un 500 de la
    aseguradora es indistinguible de cualquier otra falla desde la pantalla.
    """
    errores = (cuerpo or {}).get('errors')
    if isinstance(errores, dict) and errores:
        partes = []
        for campo, msgs in errores.items():
            if isinstance(msgs, (list, tuple)):
                txt = '; '.join(str(m) for m in msgs)
            else:
                txt = str(msgs)
            partes.append('• {}: {}'.format(campo, txt))
        cab = (cuerpo.get('message') or 'La aseguradora rechazó la emisión').split('(and')[0].strip()
        return '{}\n{}'.format(cab, '\n'.join(partes))
    return _detalle_tecnico(cuerpo, resp)


def _snapshot(emision, secciones):
    """Copia campos clave del contratante/pago al EmisionAM (para listado/búsqueda)."""
    c = (secciones or {}).get('contractor') or {}
    p = (secciones or {}).get('payment') or {}
    plan = (secciones or {}).get('plan') or {}
    emision.contratante_identificacion = str(c.get('identification_number') or '')[:20]
    emision.contratante_nombre = ('{} {}'.format(c.get('name') or '', c.get('lastname') or '')).strip()[:300]
    emision.contratante_email = str(c.get('email') or '')[:200]
    emision.contratante_telefono = str(c.get('phone') or '')[:50]
    emision.payment_type = str(p.get('payment_type') or '')[:20]
    emision.payment_method = str(p.get('payment_method') or '')[:30]
    emision.payment_period = str(p.get('payment_period') or '')[:20]
    emision.bank_financial = str(p.get('bank_financial') or '')[:20]
    emision.plan_id_vidabuena = str(plan.get('plan_id') or '')[:50]


def emitir_vida_buena(*, empresa, secciones, files=None, aseguradora,
                      cotizacion=None, plan_cotizado=None, plan=None, request=None):
    """Crea la emisión en Vida Buena y persiste la ``EmisionAM``.

    Devuelve la ``EmisionAM`` (con ``estado`` CREADA o ERROR y la respuesta cruda).
    Nunca lanza por errores de la API: los deja registrados en la emisión.
    """
    from cotizador_am.models import EmisionAM

    emision = EmisionAM(
        empresa=empresa, aseguradora=aseguradora, cotizacion=cotizacion,
        cliente=getattr(cotizacion, 'cliente', None),
        plan_cotizado=plan_cotizado, plan=plan, estado='PENDIENTE',
    )
    _snapshot(emision, secciones)
    data = aplanar_payload(secciones)
    emision.request_payload = json.dumps(data, ensure_ascii=False, default=str)[:30000]
    emision.save(request=request) if request is not None else emision.save()

    cot_id = getattr(cotizacion, 'pk', None)
    with TrazaEmisionAM(empresa=empresa, cotizacion_am_id=cot_id, emision_id=emision.pk):
        resp = RequestCrearEmisionVB(
            data=data, files=files, empresa=empresa,
            emision_id=emision.pk, cotizacion_am_id=cot_id).crear()

    emision.respuesta_cruda = (resp.get('text') or '')[:30000]
    cuerpo = resp.get('json') or {}
    datos = cuerpo.get('data') or {}
    emision.issuance_id = str(datos.get('issuance_id') or '')[:50]
    emision.quote_id = str(datos.get('quote_id') or '')[:50]
    emision.policy_id = str(datos.get('policy_id') or '')[:50]
    emision.policy_number = str(datos.get('policy_number') or '')[:80]
    emision.payment_link = str(datos.get('payment_link') or '')[:2000]

    if resp.get('ok') and emision.issuance_id:
        emision.estado = 'CREADA'
        emision.con_error = False
    else:
        emision.estado = 'ERROR'
        emision.con_error = True
        emision.mensaje_error = _detallar_error(cuerpo, resp)[:2000]
    emision.save(request=request) if request is not None else emision.save()

    # Al crear la póliza, la cotización de origen pasa a EMITIDA.
    if emision.estado == 'CREADA' and cotizacion is not None and cotizacion.estado != 'EMITIDA':
        cotizacion.estado = 'EMITIDA'
        cotizacion.save(update_fields=['estado'])

    return emision
