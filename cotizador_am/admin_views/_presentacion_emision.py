"""Traduce el payload/respuesta crudos de la API de emisión AM a tablas legibles.

La API Vida Buena recibe el formulario aplanado (``contractor[name]``,
``payment[bank_financial]``, …) y responde JSON. El back-office no debe mostrar
ese JSON en bruto: aquí se agrupa por sección, se traducen etiquetas y códigos
al español y se entrega listo para pintar en tablas.
"""
import json
import re

# ── Secciones del payload, en el orden en que se muestran ────────────────────
_SECCIONES = (
    ('contractor',  'Contratante',            'fa-user-tie'),
    ('insured',     'Asegurado',              'fa-user-shield'),
    ('dependents',  'Dependientes',           'fa-user-friends'),
    ('plan',        'Plan contratado',        'fa-notes-medical'),
    ('payment',     'Forma de pago',          'fa-credit-card'),
    ('refund_data', 'Datos de reembolso',     'fa-money-check-dollar'),
    ('_otros',      'Otros datos',            'fa-list'),
)

_ETIQUETAS = {
    'identification_type':          'Tipo de identificación',
    'identification_number':        'Identificación',
    'name':                         'Nombres',
    'lastname':                     'Apellidos',
    'gender':                       'Sexo',
    'civil_status':                 'Estado civil',
    'birthdate':                    'Fecha de nacimiento',
    'email':                        'Email',
    'phone':                        'Teléfono',
    'address':                      'Dirección',
    'city':                         'Ciudad',
    'sector':                       'Sector',
    'relationship':                 'Parentesco',
    'had_insurance_last_30_days':   '¿Tuvo seguro en los últimos 30 días?',
    'relationship_with_agent':      'Relación con el asesor',
    'business_group':               'Grupo empresarial',
    'no_benefits':                  'Sin beneficios',
    'plan_id':                      'Plan (código API)',
    'dental_plan':                  'Plan dental',
    'telemedicina':                 'Telemedicina',
    'payment_type':                 'Tipo de pago',
    'payment_method':               'Método de pago',
    'payment_period':               'Período de pago',
    'collection_date':              'Fecha de cobro',
    'bank_financial':               'Entidad financiera',
    'account_card':                 'Cuenta / tarjeta',
    'account_type':                 'Tipo de cuenta',
    'card_expiration':              'Vencimiento de la tarjeta',
    'issuance_comment':             'Comentario de emisión',
    'accept_terms':                 'Acepta términos y condiciones',
    'accept_lack':                  'Acepta períodos de carencia',
    'diseases':                     'Enfermedades declaradas',
    # Respuesta de la API
    'issuance_id':                  'Issuance ID',
    'quote_id':                     'Quote ID',
    'policy_id':                    'Policy ID',
    'policy_number':                'Nº de póliza',
    'status':                       'Estado',
    'message':                      'Mensaje',
    'payment_link':                 'Link de pago',
}

# Códigos de la API → texto en español, por campo.
_VALORES = {
    'identification_type': {'C': 'Cédula', 'R': 'RUC', 'P': 'Pasaporte'},
    'gender':              {'M': 'Masculino', 'F': 'Femenino'},
    'civil_status':        {'S': 'Soltero/a', 'M': 'Casado/a', 'FU': 'Unión libre',
                            'D': 'Divorciado/a', 'W': 'Viudo/a'},
    'dental_plan':         {'B': 'Básico', 'P': 'Plus'},
    'payment_type':        {'CREDIT_CARD': 'Tarjeta de crédito',
                            'DEBIT_CARD': 'Tarjeta de débito',
                            'BANK_ACCOUNT': 'Débito bancario',
                            'CASH': 'Efectivo'},
    'payment_period':      {'MONTHLY': 'Mensual', 'QUARTERLY': 'Trimestral',
                            'SEMESTRAL': 'Semestral', 'SEMIANNUAL': 'Semestral',
                            'ANNUAL': 'Anual', 'YEARLY': 'Anual'},
    'account_type':        {'SAVINGS_ACCOUNT': 'Cuenta de ahorros',
                            'CURRENT_ACCOUNT': 'Cuenta corriente'},
}

# Campos "sí/no" que llegan como "1"/"0".
_BOOLEANOS = {
    'had_insurance_last_30_days', 'no_benefits', 'telemedicina',
    'accept_terms', 'accept_lack',
}

_RE_CLAVE = re.compile(r'^([^\[\]]+)((?:\[[^\[\]]*\])*)$')
_RE_PARTES = re.compile(r'\[([^\[\]]*)\]')


def _etiqueta(campo):
    return _ETIQUETAS.get(campo, campo.replace('_', ' ').capitalize())


def _valor(campo, valor):
    """Formatea el valor de un campo: booleanos, catálogos y vacíos."""
    if isinstance(valor, bool):
        return 'Sí' if valor else 'No'
    if valor is None or valor == '':
        return '—'
    if isinstance(valor, (list, dict)):
        return json.dumps(valor, ensure_ascii=False)
    txt = str(valor)
    if campo in _BOOLEANOS:
        return {'1': 'Sí', '0': 'No', 'true': 'Sí', 'false': 'No'}.get(txt.lower(), txt)
    return _VALORES.get(campo, {}).get(txt, txt)


def _partes_clave(clave):
    """``contractor[address]`` → ('contractor', ['address']); ``accept_terms`` →
    ('_otros', ['accept_terms'])."""
    m = _RE_CLAVE.match(clave)
    if not m:
        return '_otros', [clave]
    raiz, resto = m.group(1), m.group(2)
    sub = [p for p in _RE_PARTES.findall(resto or '')]
    if not sub:
        return '_otros', [raiz]
    return raiz, sub


def secciones_desde_payload(payload_txt):
    """Payload plano de la API → lista de secciones listas para tabla.

    Devuelve ``[{'titulo', 'icono', 'grupos': [{'subtitulo', 'campos': [...]}]}]``
    donde cada campo es ``{'label', 'valor'}``. Si el payload no es JSON válido
    devuelve ``[]`` (la vista cae al JSON crudo).
    """
    try:
        datos = json.loads(payload_txt or '{}')
    except (ValueError, TypeError):
        return []
    if not isinstance(datos, dict):
        return []

    # raiz → {subgrupo|'' : [(label, valor), ...]}
    acumulado = {}
    for clave, valor in datos.items():
        raiz, sub = _partes_clave(clave)
        if len(sub) >= 2 and sub[0].isdigit():
            subgrupo, campo = '#{}'.format(int(sub[0]) + 1), sub[-1]
        else:
            subgrupo, campo = '', sub[-1]
        acumulado.setdefault(raiz, {}).setdefault(subgrupo, []).append(
            {'label': _etiqueta(campo), 'valor': _valor(campo, valor)})

    orden = {raiz: i for i, (raiz, _, _) in enumerate(_SECCIONES)}
    titulos = {raiz: (tit, ico) for raiz, tit, ico in _SECCIONES}

    secciones = []
    for raiz in sorted(acumulado, key=lambda r: orden.get(r, 99)):
        titulo, icono = titulos.get(raiz, (_etiqueta(raiz), 'fa-list'))
        grupos = [{'subtitulo': sub, 'campos': campos}
                  for sub, campos in sorted(acumulado[raiz].items())]
        secciones.append({'titulo': titulo, 'icono': icono, 'grupos': grupos})
    return secciones


def resumen_respuesta(respuesta_txt):
    """Respuesta cruda de la API → ``{'mensaje', 'campos', 'errores', 'crudo'}``.

    ``errores`` es la lista ``[(campo, mensaje), ...]`` que la API devuelve en
    ``errors`` cuando rechaza la emisión (HTTP 422).
    """
    crudo = (respuesta_txt or '').strip()
    # Las trazas guardan "[HTTP 422] {...}" — el prefijo se conserva aparte.
    http = ''
    m = re.match(r'^\[HTTP\s+(\d+)\]\s*(.*)$', crudo, re.S)
    if m:
        http, crudo = m.group(1), m.group(2)
    try:
        datos = json.loads(crudo or '{}')
    except (ValueError, TypeError):
        return {'mensaje': '', 'http': http, 'campos': [], 'errores': [],
                'crudo': respuesta_txt or ''}
    if not isinstance(datos, dict):
        return {'mensaje': '', 'http': http, 'campos': [], 'errores': [],
                'crudo': respuesta_txt or ''}

    mensaje = datos.get('message') or ''
    cuerpo = datos.get('data') if isinstance(datos.get('data'), dict) else {}
    campos = [{'label': _etiqueta(k), 'valor': _valor(k, v)}
              for k, v in cuerpo.items()]
    if not campos:
        campos = [{'label': _etiqueta(k), 'valor': _valor(k, v)}
                  for k, v in datos.items() if k not in ('message', 'errors')]

    errores = []
    for campo, msgs in (datos.get('errors') or {}).items():
        if isinstance(msgs, (list, tuple)):
            for msg in msgs:
                errores.append({'campo': campo, 'mensaje': msg})
        else:
            errores.append({'campo': campo, 'mensaje': msgs})

    return {'mensaje': mensaje, 'http': http, 'campos': campos,
            'errores': errores, 'crudo': json.dumps(datos, indent=2, ensure_ascii=False)}
