import unicodedata

import openpyxl
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from core.funciones_carga_excel_comun import (
    escribir_cabeceras, agregar_hoja_instrucciones, agregar_hoja_referencia,
    fila_vacia, split_multi,
)

from .models import Usuario

NOMBRE_HOJA = 'Usuarios'

# Los dos perfiles comparten TODO menos dos cosas: el cliente (asesor) lleva la
# columna USA COTIZADOR, que le genera su entorno, y termina con perfil de cliente
# en vez de administrativo. Se parametriza en lugar de duplicar el modulo.
PERFIL_ADMINISTRATIVO = 'administrativo'
PERFIL_CLIENTE = 'cliente'

COLUMNA_COTIZADOR = ('USA COTIZADOR', 'usa_cotizador', False)

COLUMNAS = (
    ('USERNAME',            'username',         True),
    ('CONTRASENA',          'password',         True),
    ('TIPO DOCUMENTO',      'tipo_documento',   True),
    ('DOCUMENTO',           'documento',        True),
    ('NOMBRES',             'first_name',       True),
    ('APELLIDOS',           'last_name',        True),
    ('EMAIL',               'email',            True),
    ('TELEFONO',            'telefono',         False),
    ('DIRECCION',           'direccion',        False),
    ('SEXO',                'sexo',             False),
    ('ROLES',               'groups',           False),
    ('CAMBIO CLAVE',        'cambio_clave',     False),
)

def columnas(perfil=PERFIL_ADMINISTRATIVO):
    return COLUMNAS + (COLUMNA_COTIZADOR,) if perfil == PERFIL_CLIENTE else COLUMNAS


def cabeceras(perfil=PERFIL_ADMINISTRATIVO):
    return [c[0] for c in columnas(perfil)]


def nombre_hoja(perfil=PERFIL_ADMINISTRATIVO):
    return 'Clientes' if perfil == PERFIL_CLIENTE else 'Usuarios'


CABECERAS = [c[0] for c in COLUMNAS]

CAMPOS_BOOLEANOS = ('cambio_clave', 'usa_cotizador')

CAMPOS_LISTA = ('groups',)

VERDADEROS = ('SI', 'S', 'X', '1', 'TRUE', 'VERDADERO')
FALSOS = ('', 'NO', 'N', '0', 'FALSE', 'FALSO')

FILA_EJEMPLO = [
    'jperez', 'Clave.2026', 'Cédula', '1712345678', 'JUAN CARLOS', 'PEREZ GOMEZ',
    'jperez@correo.com', '022345678', 'Av. Amazonas y Naciones Unidas', 'Masculino',
    '', 'SI',
]

PASSWORD_EJEMPLO = 'Clave.2026'


def _norm(texto):
    s = str(texto or '').strip().lower()
    s = unicodedata.normalize('NFKD', s)
    return ''.join(c for c in s if not unicodedata.combining(c))


def _texto(valor):
    if valor is None:
        return ''
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


def _si_no(valor):
    return 'SI' if valor else 'NO'


def fila_ejemplo(perfil=PERFIL_ADMINISTRATIVO):
    fila = list(FILA_EJEMPLO)
    grupo = Group.objects.order_by('name').first()
    if grupo:
        fila[10] = grupo.name
    if perfil == PERFIL_CLIENTE:
        fila = fila + ['SI']
    return fila


def generar_plantilla_workbook(perfil=PERFIL_ADMINISTRATIVO):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = nombre_hoja(perfil)
    escribir_cabeceras(ws, cabeceras(perfil))
    for col, valor in enumerate(fila_ejemplo(perfil), start=1):
        ws.cell(row=2, column=col, value=valor)

    agregar_hoja_instrucciones(wb, [
        'La fila 1 son las cabeceras: no la borre ni cambie el orden de las columnas.',
        'La fila 2 es un EJEMPLO. Bórrela antes de cargar sus datos.',
        'USERNAME identifica al usuario: use sólo letras minúsculas y números, '
        'sin espacios ni tildes.',
        'Si el USERNAME ya existe en el sistema, esa fila NO se crea ni se modifica: '
        'se omite y se informa en el resumen.',
        'Obligatorios: ' + ', '.join(c[0] for c in columnas(perfil) if c[2]) + '.',
        'TIPO DOCUMENTO acepta: Cédula, RUC, Pasaporte o Ninguno.',
        'SEXO acepta: Masculino, Femenino o Sin definir (vacío = Sin definir).',
        'ROLES admite varios nombres separados por ; y deben existir en la hoja "Roles".',
        'Las columnas SI/NO aceptan: SI, NO, X, 1, 0 (vacío = NO).',
        'CAMBIO CLAVE en SI obliga al usuario a cambiar su contraseña al primer ingreso.',
    ] + ([
        'USA COTIZADOR en SI le genera su entorno: su propio portal en '
        '<usuario>.<dominio del sistema>, con las aseguradoras del catálogo habilitadas.',
    ] if perfil == PERFIL_CLIENTE else []))

    agregar_hoja_referencia(
        wb, 'Roles', 'NOMBRE DEL ROL',
        list(Group.objects.order_by('name').values_list('name', flat=True)),
    )
    return wb


def _catalogos():
    grupos = list(Group.objects.values('pk', 'name'))
    return {'grupos': {_norm(g['name']): g for g in grupos}}


def _bool_celda(valor, etiqueta, errores):
    txt = _texto(valor).upper()
    if txt in VERDADEROS:
        return True
    if txt in FALSOS:
        return False
    errores.append('{}: valor "{}" no es SI/NO'.format(etiqueta, valor))
    return False


def _opcion(valor, choices, etiqueta, errores, requerido=True, por_defecto=''):
    txt = _texto(valor)
    if not txt:
        if requerido:
            errores.append('falta {}'.format(etiqueta))
        return por_defecto
    for val, lab in choices:
        if _norm(txt) in (_norm(lab), _norm(val)):
            return str(val)
    errores.append('{} inválido "{}" (use: {})'.format(
        etiqueta, txt, ' / '.join(str(c[1]) for c in choices)))
    return por_defecto


def leer_plantilla(archivo, perfil=PERFIL_ADMINISTRATIVO):
    try:
        wb = openpyxl.load_workbook(archivo, data_only=True)
    except Exception as ex:
        raise ValueError('No se pudo abrir el archivo: {}'.format(ex))

    hoja = nombre_hoja(perfil)
    esperadas = cabeceras(perfil)
    ws = wb[hoja] if hoja in wb.sheetnames else wb[wb.sheetnames[0]]
    leidas = [_texto(c.value).upper() for c in ws[1]]
    if leidas[:len(esperadas)] != esperadas:
        raise ValueError(
            'Las cabeceras no coinciden con la plantilla. Descargue la plantilla '
            'vigente y vuelva a llenarla.')

    catalogos = _catalogos()
    filas = []
    usernames_vistos = {}

    for nfila, celdas in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        if fila_vacia(celdas):
            continue

        errores = []
        crudo = {}
        for indice, (cabecera, clave, requerido) in enumerate(columnas(perfil)):
            valor = celdas[indice] if indice < len(celdas) else None
            crudo[clave] = valor
            if requerido and not _texto(valor) and clave not in CAMPOS_BOOLEANOS:
                errores.append('falta {}'.format(cabecera))

        datos = {}
        for clave, valor in crudo.items():
            if clave in CAMPOS_BOOLEANOS:
                datos[clave] = _bool_celda(valor, dict(
                    (c[1], c[0]) for c in columnas(perfil))[clave], errores)
            elif clave in CAMPOS_LISTA:
                datos[clave] = split_multi(valor)
            else:
                datos[clave] = _texto(valor)

        datos['tipo_documento'] = _opcion(
            crudo['tipo_documento'], Usuario.TIPO_DOCUMENTO, 'TIPO DOCUMENTO', errores)
        datos['sexo'] = _opcion(
            crudo['sexo'], Usuario.SEXO, 'SEXO', errores,
            requerido=False, por_defecto='NINGUNO')

        email = datos.get('email', '')
        if email:
            try:
                validate_email(email)
            except ValidationError:
                errores.append('EMAIL "{}" no es válido'.format(email))

        grupos_pk, grupos_nombres = [], []
        for nombre in datos.get('groups') or []:
            grupo = catalogos['grupos'].get(_norm(nombre))
            if grupo:
                grupos_pk.append(grupo['pk'])
                grupos_nombres.append(grupo['name'])
            else:
                errores.append('el ROL "{}" no existe'.format(nombre))
        datos['groups'] = grupos_pk

        username = datos.get('username', '')
        existente = None
        if username:
            if username != username.lower() or ' ' in username:
                errores.append('USERNAME "{}" debe ir en minúsculas y sin espacios'.format(username))
            existente = Usuario.objects.filter(username__iexact=username).first()
            if _norm(username) in usernames_vistos:
                errores.append('USERNAME "{}" repetido (ya está en la fila {})'.format(
                    username, usernames_vistos[_norm(username)]))
            else:
                usernames_vistos[_norm(username)] = nfila

        if existente:
            errores = []

        filas.append({
            'fila': nfila,
            'datos': datos,
            'errores': errores,
            'existe': bool(existente),
            'user_id': existente.pk if existente else None,
            'resumen': {
                'username': username,
                'nombre': ' '.join(x for x in (datos.get('first_name'), datos.get('last_name')) if x),
                'documento': datos.get('documento'),
                'email': email,
                'roles': ', '.join(grupos_nombres) or '—',
                'existe': bool(existente),
                'motivo': ('Usuario ya registrado: la fila se omite, no se crea '
                           'ni se modifica.') if existente else '',
            },
        })

    if not filas:
        raise ValueError('El archivo no tiene filas con datos.')

    return {
        'filas': filas,
        'validas': sum(1 for f in filas if not f['errores'] and not f['existe']),
        'existentes': sum(1 for f in filas if f['existe']),
        'errores': sum(1 for f in filas if f['errores']),
    }


def omitir_usuario_existente(fila):
    """Fila de un usuario que YA existe: no se crea ni se modifica nada."""
    datos = fila.get('datos') or {}
    username = (datos.get('username') or '').strip()
    user = None
    if fila.get('user_id'):
        user = Usuario.objects.filter(pk=fila['user_id']).first()
    if not user and username:
        user = Usuario.objects.filter(username__iexact=username).first()
    if not user:
        return {'ok': False, 'accion': 'error', 'username': username,
                'mensaje': 'El usuario ya no existe en el sistema.'}
    return {
        'ok': True, 'accion': 'sin_cambios', 'username': user.username,
        'user_id': user.pk, 'nombre': user.get_full_name(),
        'mensaje': 'Ya estaba registrado: la fila se omitio.',
    }


def crear_usuario_desde_fila(datos, request, perfil=PERFIL_ADMINISTRATIVO):
    from django.db import transaction
    from core.funciones import log
    from .funciones_autenticacion import asignar_rol

    username = (datos.get('username') or '').strip()
    try:
        with transaction.atomic():
            user = Usuario(
                username=username,
                first_name=datos.get('first_name') or '',
                last_name=datos.get('last_name') or '',
                email=datos.get('email') or '',
                tipo_documento=datos.get('tipo_documento') or 'N',
                documento=datos.get('documento') or '',
                telefono=datos.get('telefono') or '',
                direccion=datos.get('direccion') or '',
                sexo=datos.get('sexo') or 'NINGUNO',
                cambio_clave=bool(datos.get('cambio_clave')),
                is_active=True,
            )
            user.set_password(datos.get('password') or username)
            user.save()
            if datos.get('groups'):
                user.groups.set(datos['groups'])
            if perfil == PERFIL_CLIENTE:
                asignar_rol(user, 'cliente', request)
            else:
                exito, resp = user.register_staff_user()
                if not exito:
                    raise ValueError(resp)
            log('Carga masiva: se creó el usuario {} ({})'.format(
                user.username, user.get_full_name()), request, 'add')
    except Exception as ex:
        return {'ok': False, 'accion': 'error', 'username': username, 'mensaje': str(ex)}

    resultado = {
        'ok': True,
        'accion': 'creado',
        'username': user.username,
        'user_id': user.pk,
        'nombre': user.get_full_name(),
        'mensaje': 'Creado',
    }

    # El entorno se genera FUERA de la transacción del alta: si algo falla ahí, el
    # usuario ya quedó creado y el operador puede reintentar con "Reparar entorno".
    if perfil == PERFIL_CLIENTE and datos.get('usa_cotizador'):
        from .funciones_empresa_usuario import generar_tenant
        entorno = generar_tenant(user, request)
        resultado['entorno'] = entorno['ok']
        resultado['link'] = entorno['empresa'].host if entorno['ok'] else ''
        resultado['mensaje'] = ('Creado. ' + entorno['mensaje']) if entorno['ok'] else             ('Creado, pero el entorno falló: ' + entorno['mensaje'])
    return resultado
