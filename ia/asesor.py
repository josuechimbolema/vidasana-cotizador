# -*- coding: utf-8 -*-
"""Quién atiende del lado del bróker: nombre comercial y contacto del asesor de la
empresa, para el asistente del cotizador.

En mgaseguros esto entraba al esquema del tenant a leer `ConfiguracionBroker`.
Aquí la empresa es una fila: el contacto que se publica es el de la EMPRESA (se
edita en «Mi entorno») y el del usuario dueño es solo el respaldo del bróker que
todavía no cargó los suyos. Mismo criterio que `core.funciones._marca_del_tenant`.
"""


_DOMINIOS_NO_PUBLICOS = ('.local', '.localhost', '.test', '.invalid', '.example', '.internal')


def _correo_publicable(correo):
    """El correo si un cliente puede escribirle; '' si es de un dominio interno o
    reservado (el del usuario admin de una instalacion nueva, por ejemplo)."""
    correo = (correo or '').strip()
    dominio = correo.rsplit('@', 1)[-1].lower() if '@' in correo else ''
    if not dominio or '.' not in dominio or dominio.endswith(_DOMINIOS_NO_PUBLICOS):
        return ''
    return correo


def datos_asesor(empresa):
    """{'empresa', 'asesor', 'correo', 'telefono'} del bróker. Nunca lanza: con lo
    que haya, responde."""
    info = {'empresa': 'nuestro bróker', 'asesor': '', 'correo': '', 'telefono': ''}
    if empresa is None:
        return info
    info['empresa'] = (getattr(empresa, 'nombre', '') or '').strip() or info['empresa']
    info['telefono'] = (getattr(empresa, 'telefono', '') or '').strip()
    info['correo'] = (getattr(empresa, 'correo_contacto', '') or '').strip()
    try:
        duenio = getattr(empresa, 'usuario', None)
        if duenio is not None:
            info['asesor'] = duenio.get_full_name() or duenio.username
            info['telefono'] = info['telefono'] or (duenio.telefono or '').strip()
            info['correo'] = info['correo'] or (duenio.email or '').strip()
    except Exception:
        pass
    info['correo'] = _correo_publicable(info['correo'])
    return info


def bloque_contacto_asesor(datos):
    """Bloque del contexto con el contacto real del asesor — para que el bot lo
    ENTREGUE cuando el cliente pida hablar con alguien (correo/teléfono/WhatsApp)."""
    lineas = ['DATOS DE CONTACTO DEL ASESOR (cuando el cliente pida contactarse, hablar con '
              'un asesor o contratar, ENTRÉGALE estos datos tal cual):']
    if datos['asesor']:
        lineas.append('- Asesor: %s' % datos['asesor'])
    if datos['telefono']:
        lineas.append('- Teléfono / WhatsApp: %s' % datos['telefono'])
    if datos['correo']:
        lineas.append('- Correo: %s' % datos['correo'])
    if not (datos['telefono'] or datos['correo']):
        lineas.append('- No hay un teléfono ni un correo publicados: indícale que un asesor lo '
                      'contactará a los datos que registró al cotizar, sin inventar ninguno.')
    return '\n'.join(lineas)
