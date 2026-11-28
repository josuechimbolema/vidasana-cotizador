# -*- coding: utf-8 -*-
"""Contrato entre el motor de voz y cada agente.

El motor no sabe de ramos: todo lo que depende del agente (su prompt, sus
herramientas, el saludo, la tabla donde guarda los mensajes y las claves con
que firma el consumo) lo pide a un perfil. Cada agente implementa el suyo:

- asistencia médica: `ia.am.voz.perfil.PerfilAsistenciaMedica`

Cada agente puede tener su propia voz y avatar (`ConfiguracionVoz.agentes`,
editado en el Laboratorio de voz); lo que no define sale de la global.

La conversación de un perfil debe tener `pk`, `empresa`, `cotizacion_id` y el
related `mensajes` (rol 'human' | 'ai', `contenido`, `status`).
"""
from ia.motor.chat import PROVEEDORES_FUERA_DEL_HISTORIAL


# Agentes con voz (choice: cada uno necesita su código de perfil).
PERFILES_VOZ = (
    ('asistencia_medica', 'ALMA · Asistencia médica'),
)


# Perfil de voz de cada agente (ruta): el motor no importa a ningún agente.
PERFILES = {
    'asistencia_medica': 'ia.am.voz.perfil.PERFIL_AM',
}


def obtener_perfil(codigo):
    from django.utils.module_loading import import_string
    if codigo not in PERFILES:
        raise ValueError('El agente "%s" todavía no tiene voz.' % codigo)
    return import_string(PERFILES[codigo])


class PerfilVoz(object):
    """Base con valores neutros. Cada agente sobrescribe lo que necesita."""

    CODIGO = ''

    # Claves de los metadatos de consumo y logs (los reportes filtran por ellas).
    CLAVE_CONVERSACION = 'conversacion_id'
    CLAVE_COTIZACION = 'cotizacion_id'
    # Prefijo de la caché con lo que el chatbot lleva dicho de su respuesta.
    PREFIJO_EN_CURSO = 'voz_en_curso'
    # Mensajes del asistente que no van al historial (errores, turnos cortados).
    PROVEEDORES_FUERA_DEL_HISTORIAL = PROVEEDORES_FUERA_DEL_HISTORIAL
    # Palabras que el transcriptor debe escribir bien.
    VOCABULARIO = ()
    # Sin prompt de Gemini Live (habla solo con el cerebro de su chat): si la credencial
    # de voz heredada es de Live, la voz no se ofrece en vez de fallar al abrir.
    SOLO_CHATBOT = False
    # Interruptor por bróker (campo booleano de ConfiguracionIAEmpresa) que enciende la
    # voz de este agente; vacío = sin interruptor (la voz depende solo de su laboratorio).
    CAMPO_TENANT = ''
    # Texto de las muestras de voz del laboratorio.
    TEXTO_MUESTRA = 'Hola, soy su asistente virtual. ¿En qué le ayudo?'

    # --- identidad y configuración ------------------------------------------------
    def nombre_bot(self, config_tenant):
        """Cómo se presenta el agente. Por defecto, el nombre del chatbot del entorno."""
        return (config_tenant.nombre_bot if config_tenant else '') or 'Asistente'

    def config(self):
        """Configuración de voz de este agente (la global con lo propio aplicado)."""
        from ia.voz.configuracion import config_voz
        conf = config_voz().para_agente(self.CODIGO)
        return self.completar(conf, (conf.agentes or {}).get(self.CODIGO) or {})

    def completar(self, conf, propios):
        """Lo que el agente NO hereda de la global cuando no lo define (`propios` es su
        voz propia: la publicada o la del borrador en el laboratorio)."""
        return conf

    # --- datos de la conversación -------------------------------------------------
    def modelo_mensaje(self):
        raise NotImplementedError

    def modelo_reporte_live(self):
        """Modelo que hace idempotentes los turnos de Gemini Live, o None."""
        return None

    def conversacion_del_consumo(self, conversacion):
        """FK `conversacion` del consumo: solo la tiene el chat de vehículos (el modelo de
        consumo apunta a su conversación); los demás firman por metadatos (`ids`)."""
        return None

    def ids(self, conversacion):
        """{clave_conversacion, clave_cotizacion} para metadatos de consumo."""
        return {self.CLAVE_CONVERSACION: conversacion.pk if conversacion is not None else None,
                self.CLAVE_COTIZACION: getattr(conversacion, 'cotizacion_id', None)}

    def primer_nombre(self, conversacion):
        return ''

    def vocabulario(self, conversacion):
        return list(self.VOCABULARIO)

    # --- lo que dice y puede hacer el agente ----------------------------------------
    def prompt_voz(self, conversacion, nombre_bot, datos_asesor, rol=''):
        raise NotImplementedError

    def declaraciones_tools(self):
        return []

    def ejecutar_tool(self, conversacion, nombre, args):
        """(texto para el modelo, tarjeta para la pantalla | None)."""
        return 'Herramienta desconocida: %s' % nombre, None

    def temas_sugeridos(self, conversacion, pantalla=None):
        return []

    def intro_pantalla(self, pantalla):
        """Qué hace el asistente en esta pantalla, para el saludo ('' si nada)."""
        return ''

    def disparador_saludo(self, temas, continuar=False):
        """Texto que hace saludar a Gemini Live al abrir la llamada."""
        raise NotImplementedError

    def ejemplo_por_defecto(self):
        """Lo que el saludo ofrece preguntar cuando no hay temas."""
        return 'en qué te puedo ayudar'
