# -*- coding: utf-8 -*-
"""Qué llave del pool usa TODO el sistema para cada uso: el chat de los brókers sin
llave propia, la voz y los embeddings de los RAG. Es solo lectura: cada una se elige
en su pantalla y acá se junta para mostrarlas donde se configura cada bróker."""


AYUDA_USOS = {
    'chatbot': ('El cerebro que redacta. Responde el chat de ALMA en el cotizador público y, cuando la '
                'voz no es Gemini Live, también contesta lo que el cliente dice por voz. Según su rol: '
                'chat de todos los brókers, respaldo o tareas administrativas.'),
    'voz': ('La voz del botón «Hablar» del chat. Con un modelo Live es una llamada en vivo con Google; '
            'con uno TTS lee en voz alta lo que redacta el chatbot. Se elige y se publica en el '
            'Laboratorio de voz. Solo puede haber una encendida.'),
    'pdf': ('Hoy solo es el respaldo para transcribir en el servidor lo que el cliente dice por voz (si '
            'es de Gemini). La lectura de PDF del chat y de la Base de conocimiento no la usa: lo hace '
            'Tika, sin llave de IA.'),
    'embeddings': ('Convierte en vectores los documentos de la Base de conocimiento al construirla, y cada '
                   'pregunta del chat al buscar en ella. Tiene que ser el mismo modelo con que se '
                   'construyeron los índices.'),
}

AYUDA_ROLES = {
    'chat': ('Redacta las respuestas del chat de ALMA en el cotizador de todos los brókers, y de la voz '
             'cuando no es Gemini Live. Se cambia con «Asignar» o en IA del sistema.'),
    'respaldo': ('Automático: si la llave del chat falla por cupo o por llave inválida, la pregunta se '
                 'reintenta con esta. Es la primera de chatbot encendida de otro proveedor.'),
    'admin': ('Responde el «Probar» de la Base de conocimiento, hace de juez en el banco de pruebas y '
              'vectoriza si no hay una llave de embeddings.'),
    'embeddings': 'Vectoriza la Base de conocimiento al construirla y busca en ella en cada pregunta del chat.',
    'voz': 'Es la voz del botón «Hablar» que oyen los clientes. Se cambia publicando otra versión en el Laboratorio de voz.',
    'voz_borrador': ('Está elegida en la voz del Laboratorio, pero el botón «Hablar» está apagado: los '
                     'clientes no la oyen.'),
}


def llaves_globales():
    from ia.models import CredencialIA
    return [
        _fila('Chat', 'fa-comments', CredencialIA.chatbot_global(),
              'IA del sistema', '/ia/admin/configuracion-sistema/'),
        _voz(),
        _fila('Embeddings (RAG)', 'fa-book-open', _embeddings(),
              'IA del sistema', '/ia/admin/configuracion-sistema/'),
    ]


def _fila(uso, icono, credencial, donde, url, detalle='', aviso=''):
    return {
        'uso': uso, 'icono': icono, 'donde': donde, 'url': url,
        'nombre': credencial.nombre if credencial else '',
        'modelo': credencial.modelo_efectivo() if credencial else '',
        'detalle': detalle,
        'aviso': aviso or ('' if credencial or detalle else 'Sin llave'),
    }


def _embeddings():
    from ia.embeddings import credencial
    return credencial()


def _voz():
    url = '/ia/admin/laboratorio-voz/'
    try:
        from ia.am.voz.perfil import PERFIL_AM
        from ia.voz.chatbot import motor_de_voz
        conf = PERFIL_AM.config()
        motor, voz, credencial = motor_de_voz(conf)
        detalle = '' if credencial else conf.get_modo_display()
        aviso = '' if conf.activo_cotizador else 'Sin publicar'
        if motor is None:
            aviso = 'Sin llave de voz'
        return _fila('Voz', 'fa-microphone-lines', credencial, 'Laboratorio de voz', url,
                     detalle=detalle, aviso=aviso)
    except Exception:
        return _fila('Voz', 'fa-microphone-lines', None, 'Laboratorio de voz', url)


def roles_de_credenciales():
    """{pk: [(texto, clase_badge)]}: para qué se está usando HOY cada ApiKey. Una llave
    sin rol está cargada pero nadie la usa."""
    from ia.models import ConfiguracionIAEmpresa, CredencialIA
    from ia.providers.conexion import credencial_respaldo
    roles = {}

    def marcar(credencial, texto, clase, ayuda):
        if credencial is not None:
            roles.setdefault(credencial.pk, []).append((texto, clase, AYUDA_ROLES[ayuda]))

    chat = CredencialIA.chatbot_global()
    marcar(chat, 'Chat de todos los brókers', 'bg-success', 'chat')
    if chat is not None:
        try:
            marcar(credencial_respaldo(ConfiguracionIAEmpresa()), 'Respaldo si el chat falla',
                   'bg-info text-dark', 'respaldo')
        except Exception:
            pass
    marcar(CredencialIA.objects.filter(status=True, activo=True, predeterminada=True).first(),
           'Tareas administrativas', 'bg-secondary', 'admin')
    marcar(_embeddings(), 'Vectoriza los RAG', 'bg-primary', 'embeddings')
    try:
        from ia.am.voz.perfil import PERFIL_AM
        conf = PERFIL_AM.config()
        if conf.credencial_id:
            publicada = bool(conf.activo_cotizador)
            marcar(conf.credencial, 'Voz publicada' if publicada else 'Voz (sin publicar)',
                   'bg-success' if publicada else 'bg-warning text-dark',
                   'voz' if publicada else 'voz_borrador')
    except Exception:
        pass
    return roles
