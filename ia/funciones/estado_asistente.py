# -*- coding: utf-8 -*-
"""Si el asistente y la voz de un bróker se ven de verdad en su cotizador, y por qué no.

Los interruptores de «Asistente por empresa» no alcanzan solos: el chat necesita la llave
global del chatbot, y el botón «Hablar» necesita además la voz publicada en el
Laboratorio de voz. Esta función junta todo para que el formulario y el listado digan lo
mismo, con el motivo cuando algo falta.
"""

ENCENDIDO, A_MEDIAS, APAGADO = 'on', 'warn', 'off'


def voz_global():
    """Estado de la voz publicada para todos los brókers (se calcula una vez por pantalla)."""
    try:
        from ia.am.voz.perfil import PERFIL_AM
        from ia.voz.chatbot import motor_de_voz
        conf = PERFIL_AM.config()
        motor, _voz, credencial = motor_de_voz(conf)
        return {
            'publicada': bool(conf.activo_cotizador),
            'motor': motor,
            'modo': conf.get_modo_display(),
            'credencial': credencial.nombre if credencial else '',
        }
    except Exception:
        return {'publicada': False, 'motor': None, 'modo': '', 'credencial': ''}


def estado_asistente(config, voz=None):
    """{'ia', 'ia_texto', 'ia_detalle', 'voz', 'voz_texto', 'voz_detalle', 'host'}.
    `voz`: el resultado de `voz_global()`, para no recalcularlo fila por fila."""
    voz = voz if voz is not None else voz_global()
    llave = config.credencial_efectiva() if config else None
    host = getattr(getattr(config, 'empresa', None), 'host', '') or ''

    if config is None or not config.activo:
        ia, ia_texto = APAGADO, 'Asistente apagado'
        ia_detalle = 'El cotizador de este bróker no muestra el chat.'
    elif llave is None or not config.credenciales_completas():
        ia, ia_texto = A_MEDIAS, 'Encendido, pero sin llave'
        ia_detalle = ('No hay llave global del chatbot activa y completa: el chat no aparece. '
                      'Elíjala en IA del sistema.')
    else:
        ia, ia_texto = ENCENDIDO, 'Asistente activo'
        ia_detalle = 'El chat aparece en %s y responde con %s.' % (host or 'su cotizador', llave.nombre)

    if config is None or not config.voz_habilitada:
        v, voz_texto = APAGADO, 'Voz apagada'
        voz_detalle = 'El chat de este bróker no muestra el botón «Hablar».'
    elif ia != ENCENDIDO:
        v, voz_texto = A_MEDIAS, 'Voz encendida sin efecto'
        voz_detalle = 'El asistente no está activo: sin chat no hay botón «Hablar».'
    elif not voz['publicada']:
        v, voz_texto = A_MEDIAS, 'Voz encendida sin efecto'
        voz_detalle = ('En el Laboratorio de voz falta marcar «Mostrar el botón Hablar en el chat '
                       'del cotizador», guardar y publicar: el botón «Hablar» no aparece.')
    elif voz['motor'] is None:
        v, voz_texto = A_MEDIAS, 'Voz encendida sin efecto'
        voz_detalle = 'La voz publicada no tiene una credencial válida: revísela en el Laboratorio de voz.'
    else:
        v, voz_texto = ENCENDIDO, 'Voz activa'
        modo = 'llamada en vivo (Gemini Live)' if voz['motor'] == 'live' else voz['modo']
        voz_detalle = 'El chat muestra el botón «Hablar»: %s.' % modo

    return {'ia': ia, 'ia_texto': ia_texto, 'ia_detalle': ia_detalle,
            'voz': v, 'voz_texto': voz_texto, 'voz_detalle': voz_detalle, 'host': host}
