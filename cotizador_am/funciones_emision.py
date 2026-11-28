"""Piezas compartidas de la emisión en línea AM (Vida Buena).

Acá viven el armado del payload desde el POST, los adjuntos y los proxies de
catálogo (CIE10 y bancos) que alimentan los Select2 del formulario.

Quien emite es el cliente, en el dominio de su asesor: ``/cotizar/emitir/``
(``view_emitir_cliente.py``). El formulario de emisión del back-office se eliminó
—emitir por el cliente y por el administrador eran dos caminos para lo mismo, y
el del back-office no pasaba por el enlace firmado de la cotización.
"""
import logging
import re
from datetime import date

from django.http import JsonResponse

from cotizador_am.models import CotizacionAM, AseguradoraAM, CotizacionPlanAM

logger = logging.getLogger('django.request')


def _err(msg, status=400):
    return JsonResponse({'ok': False, 'error': msg}, status=status)


def _empresa(request):
    return getattr(request, 'empresa', None)


def _lista(post, name):
    return post.getlist(name)


def _secciones_desde_post(post):
    """Construye el payload ANIDADO que espera ``servicio_emision`` a partir de
    los campos del form (nombres planos + arrays para preexistencias/dependientes).
    """
    def g(k, default=''):
        return (post.get(k) or default).strip()

    def g_texto(k, default=''):
        """Igual que ``g`` pero para los campos que la API valida con
        «solo letras, números, espacios, puntos y guiones» (dirección, ciudad,
        sector): las comas, #, / y demás símbolos devuelven un 422, así que se
        reemplazan por espacio en vez de dejar caer la emisión.
        """
        return re.sub(r'\s{2,}', ' ', re.sub(
            r'[^A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9 .\-]+', ' ', g(k, default))).strip()

    contractor = {
        'identification_type': g('contractor_identification_type', 'C'),
        'identification_number': g('contractor_identification_number'),
        'had_insurance_last_30_days': '1' if post.get('contractor_had_insurance_last_30_days') else '0',
        'name': g('contractor_name'),
        'lastname': g('contractor_lastname'),
        'gender': g('contractor_gender'),
        'civil_status': g('contractor_civil_status'),
        'relationship_with_agent': g('contractor_relationship_with_agent'),
        'business_group': g('contractor_business_group'),
        'birthdate': g('contractor_birthdate'),
        'email': g('contractor_email'),
        'phone': g('contractor_phone'),
        'address': g_texto('contractor_address'),
        'city': g_texto('contractor_city'),
        'sector': g_texto('contractor_sector'),
    }

    mismo = bool(post.get('insured_same_as_contractor'))
    if mismo:
        insured = {k: contractor[k] for k in (
            'identification_type', 'identification_number', 'name', 'lastname',
            'gender', 'civil_status', 'birthdate')}
    else:
        insured = {
            'identification_type': g('insured_identification_type', 'C'),
            'identification_number': g('insured_identification_number'),
            'name': g('insured_name'),
            'lastname': g('insured_lastname'),
            'gender': g('insured_gender'),
            'civil_status': g('insured_civil_status'),
            'birthdate': g('insured_birthdate'),
        }
    insured['no_benefits'] = '1' if post.get('insured_no_benefits') else '0'

    # Preexistencias del asegurado (arrays paralelos).
    pre = []
    ids = _lista(post, 'insured_pre_disease[]')
    regs = _lista(post, 'insured_pre_register[]')
    diags = _lista(post, 'insured_pre_diagnostic[]')
    for i, did in enumerate(ids):
        if not (did or '').strip():
            continue
        registro = (regs[i] if i < len(regs) else '') or ''
        diagnostico = (diags[i] if i < len(diags) else '') or ''
        # La API exige diagnostic_date siempre que se declare una enfermedad; si
        # el usuario solo llenó una de las dos fechas, se usa esa para ambas.
        diagnostico = diagnostico or registro
        registro = registro or diagnostico
        pre.append({
            'disease_id': did,
            'register_date': registro,
            'diagnostic_date': diagnostico,
        })
    if pre:
        insured['preexistences'] = pre

    # Dependientes (arrays paralelos).
    dependents = []
    d_id = _lista(post, 'dep_idnum[]')
    d_type = _lista(post, 'dep_idtype[]')
    d_name = _lista(post, 'dep_name[]')
    d_last = _lista(post, 'dep_lastname[]')
    d_gen = _lista(post, 'dep_gender[]')
    d_civ = _lista(post, 'dep_civil[]')
    d_birth = _lista(post, 'dep_birthdate[]')
    d_rel = _lista(post, 'dep_relationship[]')
    for i in range(len(d_name)):
        if not (d_name[i] or '').strip():
            continue
        dependents.append({
            'identification_type': d_type[i] if i < len(d_type) else 'C',
            'identification_number': d_id[i] if i < len(d_id) else '',
            'name': d_name[i],
            'lastname': d_last[i] if i < len(d_last) else '',
            'gender': d_gen[i] if i < len(d_gen) else '',
            'civil_status': d_civ[i] if i < len(d_civ) else '',
            'birthdate': d_birth[i] if i < len(d_birth) else '',
            'relationship': d_rel[i] if i < len(d_rel) else '',
        })

    plan = {
        'plan_id': g('plan_id'),
        'dental_plan': g('plan_dental_plan', 'B'),
        # Booleanos como 1/0 (la API los valida con la regla boolean de Laravel,
        # que NO acepta las cadenas "true"/"false", solo true/false/1/0/"1"/"0").
        'telemedicina': '1' if post.get('plan_telemedicina') else '0',
    }

    payment = {
        'payment_type': g('payment_type', 'CASH'),
        'identification_type': g('payment_identification_type', 'C'),
        'identification_number': g('payment_identification_number'),
        'name': g('payment_name'),
        'lastname': g('payment_lastname'),
        'email': g('payment_email'),
        'phone': g('payment_phone'),
        'address': g('payment_address'),
        'payment_method': g('payment_method'),
        'payment_period': g('payment_period', 'MONTHLY'),
        'collection_date': g('payment_collection_date'),
        'bank_financial': g('payment_bank_financial'),
        'account_card': g('payment_account_card'),
        'card_expiration': g('payment_card_expiration'),
    }

    # refund_data (datos de reembolso) — OBLIGATORIO según la API.
    refund = {
        'identification_type': g('refund_identification_type', 'C'),
        'identification_number': g('refund_identification_number'),
        'name': g('refund_name'),
        'lastname': g('refund_lastname'),
        'email': g('refund_email'),
        'phone': g('refund_phone'),
        'bank_financial': g('refund_bank_financial'),
        'account_card': g('refund_account_card'),
        'account_type': g('refund_account_type', 'SAVINGS_ACCOUNT'),
        'issuance_comment': g('refund_issuance_comment'),
    }

    secciones = {
        'contractor': contractor,
        'insured': insured,
        'plan': plan,
        'payment': payment,
        'refund_data': refund,
        'accept_terms': '1' if post.get('accept_terms') else '0',
        'accept_lack': '1' if post.get('accept_lack') else '0',
    }
    if dependents:
        secciones['dependents'] = dependents
    return secciones


def _files_desde_request(request):
    """Archivos → lista de tuplas (clave_API, (nombre, contenido, mime)) para requests."""
    files = []
    mapa = {
        'contractor_certificate': 'contractor[certificate]',
        'payment_first_payment_receipt': 'payment[first_payment_receipt]',
    }
    for campo_form, clave_api in mapa.items():
        f = request.FILES.get(campo_form)
        if f:
            files.append((clave_api, (f.name, f.read(), f.content_type or 'application/octet-stream')))
    for f in request.FILES.getlist('refund_support_documents'):
        files.append(('refund_data[support_documents][]',
                      (f.name, f.read(), f.content_type or 'application/octet-stream')))
    return files


def responder_proxy_catalogo(request, empresa):
    """Proxies Select2 en vivo (catálogos Vida Buena) COMPARTIDOS por la emisión
    de back-office y la pública del cotizador.

    Devuelve un ``JsonResponse`` si ``?action`` es uno de los proxies conocidos
    (disease/banks/plans/consulta_cedula); ``None`` si la petición no es un proxy
    (para que la vista siga con su render/POST normal).
    """
    action = (request.GET.get('action') or '').strip().lower()
    if action == 'disease':
        from cotizador_am.vidabuena.api_requests import RequestEnfermedadesVB
        q = request.GET.get('q') or request.GET.get('term') or ''
        items = RequestEnfermedadesVB(q, empresa=empresa).get()
        return JsonResponse({'results': [e.as_select2() for e in items]})
    if action == 'banks':
        from cotizador_am.vidabuena.api_requests import RequestBancosVB
        q = (request.GET.get('q') or request.GET.get('term') or '').strip().upper()
        items = RequestBancosVB(empresa=empresa).get()
        if q:
            items = [b for b in items if q in (b.text or '').upper()]
        return JsonResponse({'results': [b.as_select2() for b in items[:100]]})
    if action == 'plans':
        # Todos los planes de la API con su código: "1701 · MAGNO 30.000".
        from cotizador_am.vidabuena.api_requests import RequestPlanesVB
        q = (request.GET.get('q') or request.GET.get('term') or '').strip().upper()
        items = RequestPlanesVB(empresa=empresa).get()
        if q:
            items = [p for p in items if q in ('{} {}'.format(p.id, p.text)).upper()]
        return JsonResponse({'results': [
            {'id': p.id, 'text': ('{} · {}'.format(p.id, p.text) if p.text else p.id)}
            for p in items if p.id]})
    if action == 'consulta_cedula':
        # Autollenado por cédula (registro civil): nombres/apellidos/sexo/
        # nacimiento y ESTADO CIVIL.
        ced = (request.GET.get('cedula') or '').strip()
        # El largo por sí solo dejaba pasar cédulas inexistentes (dígito
        # verificador malo) que después reventaban en la emisión de Vida Buena.
        from core.validadores import es_cedula, es_ruc
        if not (es_cedula(ced) or es_ruc(ced)):
            return JsonResponse({'ok': False, 'error': 'Ingrese una cédula (10) o RUC (13) válido.'})
        from cotizador_am.consulta_cedula import consultar_cedula
        datos = consultar_cedula(ced)
        if not datos['ok']:
            return JsonResponse({'ok': False, 'error': datos['error']})
        return JsonResponse({'ok': True,
                             'name': datos['nombres'], 'lastname': datos['apellidos'],
                             'gender': datos['sexo'], 'birthdate': datos['fecha_nacimiento'],
                             'civil': datos['estado_civil']})
    return None
