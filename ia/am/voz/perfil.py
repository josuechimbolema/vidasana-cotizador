# -*- coding: utf-8 -*-
"""Perfil de voz de ALMA, el agente de asistencia médica.

Lo único de AM que necesita el motor común de voz (`ia/voz`): su prompt de voz,
sus herramientas, el saludo y las sugerencias, la tabla de mensajes y las claves
con que firma el consumo (`am_conversacion_id`, `cotizacion_am_id`), que usan
los reportes de Conversaciones IA y del Centro de IA.
"""
from ia.am.prompts import PROMPT_SISTEMA_AM_CIERRE, PROMPT_SISTEMA_AM_REGLAS
from ia.am.herramientas import HerramientasAM, _asegurados, _planes
from ia.am.voz.prompts import (
    INSTRUCCION_TOOLS_VOZ_AM, PROMPT_MODO_VOZ_AM, RECORDATORIO_FINAL_VOZ_AM,
)
from ia.voz.memoria import bloque_memoria
from ia.voz.perfil import PerfilVoz

# Términos del ramo que el cliente dice y que un transcriptor confunde (con ruido
# "Magno" salía "Magna"). Se suman los planes y aseguradoras de su cotización.
VOCABULARIO_TRANSCRIPCION = (
    'deducible', 'copago', 'coaseguro', 'preexistencias', 'maternidad', 'cesárea', 'cobertura',
    'prima mensual', 'reembolso', 'red médica', 'hospitalización', 'ambulatorio', 'carencia',
    'Vida Sana', 'Vida Buena', 'MiVidaSana', 'Magno', 'Predilecto', 'cédula',
)
TEXTO_MUESTRA_VOZ = ('Hola, soy su acompañante de salud. Puedo contarle cuánto cuesta cada plan, '
                     'si tiene deducible y qué le cubre. ¿Empezamos?')


class PerfilAsistenciaMedica(PerfilVoz):
    CODIGO = 'asistencia_medica'
    CLAVE_CONVERSACION = 'am_conversacion_id'
    CLAVE_COTIZACION = 'cotizacion_am_id'
    PREFIJO_EN_CURSO = 'cotam_voz_en_curso'
    VOCABULARIO = VOCABULARIO_TRANSCRIPCION
    TEXTO_MUESTRA = TEXTO_MUESTRA_VOZ
    CAMPO_TENANT = 'voz_habilitada'

    def modelo_mensaje(self):
        from ia.models import MensajeIA
        return MensajeIA

    def modelo_reporte_live(self):
        from ia.models import ReporteLiveIA
        return ReporteLiveIA

    def nombre_bot(self, config_tenant):
        from ia.am.prompts import BOT_NOMBRE_DEFAULT
        return (config_tenant.nombre_bot if config_tenant else '') or BOT_NOMBRE_DEFAULT

    def primer_nombre(self, conversacion):
        titular = getattr(conversacion.cotizacion, 'titular', None)
        nombres = (getattr(titular, 'nombres', '') or '').strip()
        return nombres.split()[0].title() if nombres else ''

    def vocabulario(self, conversacion):
        """Términos del ramo más los planes y aseguradoras de la cotización."""
        terminos = list(VOCABULARIO_TRANSCRIPCION)
        try:
            if getattr(conversacion, 'cotizacion_id', None):
                for plan, aseguradora in (conversacion.cotizacion.planes_cotizados.filter(status=True)
                                          .values_list('plan__nombre', 'aseguradora__nombre')[:30]):
                    terminos += [t for t in (plan, aseguradora) if t]
        except Exception:
            pass
        return terminos

    def prompt_voz(self, conversacion, nombre_bot, datos_asesor, rol=''):
        return prompt_voz(conversacion, nombre_bot, datos_asesor, rol)

    def declaraciones_tools(self):
        from ia.am.voz.herramientas import declaraciones_tools
        return declaraciones_tools()

    def ejecutar_tool(self, conversacion, nombre, args):
        from ia.am.voz.herramientas import ejecutar_tool
        return ejecutar_tool(conversacion, nombre, args)

    def temas_sugeridos(self, conversacion, pantalla=None):
        from ia.am.voz.sugerencias import temas_sugeridos
        return temas_sugeridos(conversacion.cotizacion, pantalla=pantalla)

    def intro_pantalla(self, pantalla):
        from ia.am.pantallas import PANTALLAS
        return PANTALLAS.get(pantalla, {}).get('voz_intro', '')

    def disparador_saludo(self, temas, continuar=False):
        from ia.am.voz.sugerencias import disparador_saludo
        return disparador_saludo(temas, continuar=continuar)

    def ejemplo_por_defecto(self):
        return 'cuánto cuesta cada plan'


PERFIL_AM = PerfilAsistenciaMedica()


def prompt_voz(conversacion, nombre_bot, datos_asesor, rol=''):
    from ia.am.contexto import _texto_grupo, construir_contexto_cotizacion_am
    from ia.asesor import bloque_contacto_asesor
    from ia.am.versionado import bloque_instrucciones
    cot = conversacion.cotizacion
    empresa = datos_asesor['empresa']
    if cot is None:
        contexto = construir_contexto_cotizacion_am(None, empresa=conversacion.empresa)[0]
    else:
        contexto = '\n\n'.join([
            _texto_grupo(cot, _asegurados(cot)),
            'PLANES DE ESTA COTIZACIÓN (usa las herramientas para precios y coberturas):\n%s'
            % HerramientasAM.indice(_planes(cot))])
    cliente = ''
    titular = getattr(cot, 'titular', None)
    if titular is not None and (titular.nombres or '').strip():
        cliente = 'Nombre del cliente: %s' % titular.nombres.split()[0].title()
    return '\n\n'.join(p for p in [
        PROMPT_SISTEMA_AM_REGLAS.format(nombre_bot=nombre_bot, nombre_empresa=empresa),
        PROMPT_MODO_VOZ_AM.format(nombre_bot=nombre_bot, nombre_empresa=empresa),
        '=== CONTEXTO ===',
        cliente,
        contexto,
        bloque_contacto_asesor(datos_asesor),
        bloque_memoria(PERFIL_AM, conversacion),
        '=== FIN DEL CONTEXTO ===',
        INSTRUCCION_TOOLS_VOZ_AM,
        rol,
        bloque_instrucciones(),
        PROMPT_SISTEMA_AM_CIERRE,
        RECORDATORIO_FINAL_VOZ_AM,
    ] if p)
