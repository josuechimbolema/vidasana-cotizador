# -*- coding: utf-8 -*-
"""Chat de ALMA (asistencia médica): perfil sobre el motor común (ia/motor/chat.py).

Aquí solo va lo propio del agente: sus modelos, prompts y textos versionados, el
contexto de la CotizacionAM (o del catálogo del bróker si todavía no cotizó), su
RAG médico con la memoria del bróker, sus herramientas y la pantalla del widget.
El turno completo es del motor.
"""
from ia.am.herramientas import HerramientasAM
from ia.motor.chat import MotorChat, guardar_voto


class ChatAsistenciaMedica(MotorChat):
    CODIGO = 'am'
    HERRAMIENTAS = HerramientasAM
    AGENTE = 'asistencia_medica'
    PERFIL_VOZ = 'asistencia_medica'
    RAMO = 'am'
    PREFIJO_CACHE = 'cotamia_resp_'
    LOG = 'chat_am'
    GUARDA_TURNOS_FALLIDOS = True

    def modelo_mensaje(self):
        from ia.models import MensajeIA
        return MensajeIA

    def modelo_rag(self):
        from ia.models import RagAseguradora
        return RagAseguradora

    def prompt_reglas(self):
        from ia.am.prompts import PROMPT_SISTEMA_AM_REGLAS
        return PROMPT_SISTEMA_AM_REGLAS

    def prompt_reglas_del_turno(self, turno):
        """En voz, las reglas sin lo que es formato de chat (viñetas, negritas, enlaces)."""
        if turno.modo_voz:
            from ia.am.prompts import PROMPT_SISTEMA_AM_REGLAS_VOZ
            return PROMPT_SISTEMA_AM_REGLAS_VOZ
        return self.prompt_reglas()

    def prompt_cierre(self, turno):
        """El rol de la pantalla y las instrucciones del bróker (versionadas) van en el
        cierre para no romper el prefijo cacheable; las reglas quedan al final, así lo
        último que lee el modelo son las reglas."""
        from ia.am.pantallas import rol_de
        from ia.am.prompts import PROMPT_SISTEMA_AM_CIERRE
        from ia.voz.constantes import PROMPT_CIERRE_VOZ_CHATBOT
        return '\n\n'.join(p for p in [
            rol_de(turno.request, turno.conversacion.cotizacion), self.versionado().bloque_instrucciones(),
            PROMPT_SISTEMA_AM_CIERRE, PROMPT_CIERRE_VOZ_CHATBOT if turno.modo_voz else ''] if p)

    def prompt_del_ramo(self):
        from ia.am.prompts import PROMPT_SISTEMA_AM
        return PROMPT_SISTEMA_AM

    def pantalla(self, request):
        from ia.am.pantallas import pantalla_de
        return pantalla_de(request)

    def etapa_inicial(self, turno):
        return 'Revisando los planes…' if turno.sin_cotizacion else 'Revisando su cotización…'

    def contexto_cotizacion(self, conversacion, plan_ids):
        from ia.am.contexto import construir_contexto_cotizacion_am
        return construir_contexto_cotizacion_am(conversacion.cotizacion, plan_ids=plan_ids,
                                                empresa=conversacion.empresa)

    def contexto_cotizacion_del_turno(self, turno):
        """La tabla de coberturas solo viaja si la pregunta (con el hilo, si es un
        seguimiento corto) toca coberturas; precio, deducible y contacto están en la ficha."""
        conversacion = turno.conversacion
        if not conversacion.cotizacion_id:
            return self.contexto_cotizacion(conversacion, turno.plan_ids)
        from ia.am.contexto import construir_contexto_cotizacion_am, pregunta_de_coberturas
        from ia.rag.retrieval import expandir_query
        con_coberturas = pregunta_de_coberturas(expandir_query(turno.pregunta, self.historial(conversacion)))
        turno.cotizacion_sin_coberturas = not con_coberturas
        return construir_contexto_cotizacion_am(conversacion.cotizacion, plan_ids=turno.plan_ids,
                                                empresa=conversacion.empresa, con_coberturas=con_coberturas)

    def contexto_rag(self, query, aseguradoras, conversacion, plan_ids):
        from ia.am.contexto import construir_contexto_rag_am, nombres_planes_cotizados
        return construir_contexto_rag_am(
            query, aseguradoras, empresa=conversacion.empresa,
            planes=nombres_planes_cotizados(conversacion.cotizacion, plan_ids))

    def ajustar_contexto(self, turno, asesor, estable, cierre):
        from ia.am.pantallas import enlace_para_cotizar
        enlace = enlace_para_cotizar(turno.request)
        if enlace:
            estable += '\n\nENLACE PARA COTIZAR DE NUEVO (el cliente lo hace él mismo en el cotizador): %s' % enlace
        if _contacto_ya_entregado(turno.conversacion, asesor):
            cierre += ('\n\nYa le diste al cliente los datos de contacto del asesor en esta '
                       'conversación: NO los repitas. Si hace falta, menciona solo "su asesor%s". '
                       'Repítelos únicamente si el cliente los vuelve a pedir.' % (
                           ' ' + asesor['asesor'].split()[0] if asesor['asesor'] else ''))
        return estable, cierre

    def planes_de(self, cotizacion):
        return cotizacion.planes_cotizados

    def firma_planes(self, cotizacion, plan_ids):
        if cotizacion is None:
            return ['sin-cotizacion']
        try:
            qs = cotizacion.planes_cotizados.filter(status=True)
            if plan_ids:
                filtrados = qs.filter(pk__in=list(plan_ids))
                if filtrados.exists():
                    qs = filtrados
            return sorted(set('p%s' % pid for pid in qs.values_list('plan_id', flat=True)))
        except Exception:
            return ['cot%s' % getattr(cotizacion, 'pk', '')]

    def alcance_extra(self, turno):
        return ['pantalla-%s' % (turno.pantalla or '')]

    def respuesta_meta(self, turno):
        if turno.sin_cotizacion or turno.modo_voz:
            return None
        from ia.am.meta import respuesta_meta
        return respuesta_meta(turno.conversacion.cotizacion, turno.pregunta, turno.plan_ids)

    def usa_respuesta_aprendida(self, turno):
        # Sin cotización no: las respuestas aprendidas traen precios de la cotización de otro cliente.
        return not (turno.modo_voz or turno.sin_cotizacion)

    def usa_tools(self, turno):
        return not (turno.modo_voz or turno.sin_cotizacion)

    def metadatos_base(self, turno):
        # El chat AM firma su consumo por metadatos: el FK `conversacion` del consumo
        # queda libre y la traza lo empareja por `am_conversacion_id`.
        return {'am_conversacion_id': turno.conversacion.pk, 'cotizacion_am_id': turno.conversacion.cotizacion_id,
                'canal': turno.canal, 'pantalla': turno.pantalla or ''}


def _contacto_ya_entregado(conversacion, asesor):
    """True si alguna respuesta anterior ya trae el teléfono o el correo del asesor:
    las conversaciones revisadas repetían el bloque completo en casi todas."""
    marcas = [m for m in (asesor.get('telefono'), asesor.get('correo')) if m]
    if not marcas:
        return False
    for contenido in (conversacion.mensajes.filter(status=True, role='ai')
                      .order_by('-pk').values_list('contenido', flat=True)[:12]):
        if any(m in (contenido or '') for m in marcas):
            return True
    return False


def procesar_feedback_am(mensaje_ai, util):
    """Guarda el 👍/👎. Un 👍 ya no enseña solo al conocimiento de todos los brókers:
    deja una propuesta PENDIENTE en Conocimiento editorial y entra al RAG general solo
    si un administrador la aprueba con su fuente."""
    guardar_voto(mensaje_ai, util)
    if not util:
        return
    from ia.models import ConocimientoEditorialIA, MensajeIA
    pregunta = (MensajeIA.objects.filter(conversacion_id=mensaje_ai.conversacion_id, role='human',
                                         id__lt=mensaje_ai.pk, status=True)
                .order_by('-id').values_list('contenido', flat=True).first())
    if not pregunta or not (mensaje_ai.contenido or '').strip():
        return
    if ConocimientoEditorialIA.objects.filter(status=True, ramo='am', pregunta=pregunta.strip()).exists():
        return
    ConocimientoEditorialIA.objects.create(
        ramo='am', pregunta=pregunta.strip(), respuesta=mensaje_ai.contenido.strip(),
        fuente='Respuesta de %s marcada útil por un cliente (conversación #%s, mensaje #%s). '
               'Verificar contra el condicionado antes de aprobar.' % (
                   (mensaje_ai.modelo or 'el asistente'), mensaje_ai.conversacion_id, mensaje_ai.pk))


MOTOR = ChatAsistenciaMedica()
responder_pregunta_am = MOTOR.responder
responder_pregunta_am_stream = MOTOR.turno
