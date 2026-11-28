# -*- coding: utf-8 -*-
"""Motor común del chat de texto de los asistentes (ALMA de asistencia médica).

`MotorChat.turno()` orquesta un turno completo como generador de eventos:

    límites del entorno → atajos sin LLM (saludo, meta, caché, respuesta
    aprendida, caché semántico) → contexto partido por volatilidad → LLM
    (tool-calling opcional, single-shot de respaldo) → mensajes + consumo →
    failover con la credencial de respaldo ante cuota/credencial/contenido.

Emite dicts: {'etapa': texto}, {'token': delta} (solo con streaming) y
exactamente un {'fin': RespuestaIA}.

Cada agente hereda y aporta solo su perfil: modelos, prompts, textos, cómo arma
el contexto de su cotización y su RAG, y sus herramientas. El motor no importa a
ningún agente.
"""
import hashlib
import re
import time
import traceback

from ia.consumo.precios import ORIGEN_CHAT, ORIGEN_RESUMEN
from ia.consumo.registro import registrar_consumo
from ia.motor.sanitizar import sin_secretos
from ia.motor.historial import (
    MAX_CHARS_HISTORIAL_HUMANO,
    MAX_CHARS_HISTORIAL_IA,
    MAX_CHARS_HISTORIAL_IA_RECIENTE,
    VENTANA_RECIENTE,
)
from ia.red.errores import (
    CAUSAS_FAILOVER,
    clasificar_error_proveedor,
    mensaje_para_cliente,
    uso_adjunto,
)

# Saludos y confirmaciones: se responden sin llamar al LLM. El saludo admite piezas
# combinadas ("¡Hola, buenas tardes! ¿Cómo está?"), que antes iban al modelo con toda
# la cotización (portado de backmanagercne, atajos_chat._SALUDO_PIEZA).
_SALUDO_PIEZA = (r'(?:hola+|hi+|hello+|hey+|buen(?:[oa]s?)?(?:\s+(?:d[ií]as?|tardes?|noches?))?|saludos?'
                 r'|qu[eé]\s+tal|c[oó]mo\s+(?:est[aá]s?|est[aá]n|le\s+va|te\s+va|va)'
                 r'|(?:mucho\s+)?gusto|estimad[oa]s?)')
_SALUDO_RE = re.compile(
    r'^[\W_]*%s(?:[\W_]+%s)*[\W_]*$' % (_SALUDO_PIEZA, _SALUDO_PIEZA), re.IGNORECASE | re.UNICODE)
_ACK_RE = re.compile(
    r'^(ok(ay)?|listo|dale|entendido|perfecto|excelente|genial|claro|ya|gracias+'
    r'|muchas\s+gracias|de\s+acuerdo|muy\s+bien|est[aá]\s+bien|👍|eso\s+es\s+todo'
    r'|nada\s+m[aá]s)[\s!.,]*$', re.IGNORECASE | re.UNICODE)
_FIN_DE_FRASE = re.compile(r'[.!?…:\n]')

CACHE_RESPUESTAS_TTL = 3600  # 1 hora

# Marcas de `Mensaje.proveedor` que no son una respuesta del motor.
PROVEEDOR_ERROR = 'error'                # el texto de error que vio el cliente
PROVEEDOR_INTERRUMPIDO = 'interrumpido'  # el cliente cortó a mitad: lo que alcanzó a salir
PROVEEDOR_FIJO = 'fijo'                  # saludo o acuse sin LLM
# No van al historial del prompt: no son respuestas del asistente.
PROVEEDORES_FUERA_DEL_HISTORIAL = (PROVEEDOR_ERROR, PROVEEDOR_INTERRUMPIDO)


class RespuestaIA(object):
    """Resultado de un turno del asistente."""

    def __init__(self, respuesta, error=False, mensaje_id=None):
        self.respuesta = respuesta
        self.error = error
        self.mensaje_id = mensaje_id


def guardar_voto(mensaje_ai, util):
    """Conserva el 👍/👎 para revisión; un voto público no aprueba conocimiento
    global (eso pasa por la revisión editorial de Operación IA)."""
    mensaje_ai.util = util
    mensaje_ai.save(update_fields=['util'])


def _cache():
    from django.core.cache import caches
    try:
        return caches['general']
    except Exception:
        from django.core.cache import cache
        return cache


class Turno(object):
    """Estado de un turno: lo que el motor va armando y necesita al guardar,
    al registrar el consumo o al cortar."""

    def __init__(self, conversacion, pregunta, request, plan_ids, streaming, modo_voz, credencial_forzada):
        self.conversacion = conversacion
        self.pregunta = pregunta
        self.request = request
        self.plan_ids = plan_ids
        self.streaming = streaming
        self.modo_voz = modo_voz
        self.credencial_forzada = credencial_forzada
        self.canal = 'voz' if modo_voz else 'chat'
        self.pantalla = None
        self.config = None
        self.inicio = time.time()
        self.modelo = ''
        self.nombre_proveedor = ''
        self.system_prompt = ''
        self.historial = []
        self.modo = 'single_shot'
        self.parcial = []       # lo que va saliendo, por si el cliente corta a mitad
        self.llm_llamado = False
        self.guardado = False
        self.consumo_registrado = False   # ya se cobró una llamada que no dio respuesta

    @property
    def empresa(self):
        return self.conversacion.empresa

    @property
    def sin_cotizacion(self):
        return not self.conversacion.cotizacion_id

    def tokens_entrada_estimados(self):
        """~4 caracteres por token: varios proveedores no mandan usage en streaming,
        y sin esto el consumo iría en cero y los topes dejarían de frenar."""
        return (len(self.system_prompt) + len(self.pregunta)
                + sum(len(c) for _rol, c in self.historial)) // 4


class MotorChat(object):
    """Turno del chat de texto. Las subclases definen el perfil del agente."""

    # ── Perfil (cada agente lo define) ────────────────────────────────────
    CODIGO = ''                  # ramo de la respuesta (identidad de la caché)
    AGENTE = ''                  # agente versionado (ia/versiones.py), si tiene versiones
    PERFIL_VOZ = ''              # código del perfil de voz (ia/voz/perfil.py), si habla
    RAMO = ''                    # alcance del caché semántico
    PREFIJO_CACHE = ''           # clave del caché de respuestas idénticas
    LOG = 'chat'                 # categoría del log de IA
    # Guardar en la conversación los turnos que terminan en error o que el cliente
    # corta a mitad (proveedor 'error' / 'interrumpido').
    GUARDA_TURNOS_FALLIDOS = False

    def modelo_mensaje(self):
        raise NotImplementedError

    def modelo_rag(self):
        """Modelo de RAG del ramo (RAG general, sello y embeddings del caché semántico)."""
        raise NotImplementedError

    def versionado(self):
        """Módulo versionado.py del agente (con AGENTE): sus textos y parámetros salen
        de la versión activa."""
        from ia import versiones
        return versiones.definicion(self.AGENTE)

    def texto(self, clave):
        """Textos al cliente: respuesta_saludo, respuesta_ack, mensaje_fuera_de_servicio,
        mensaje_servicio_inactivo, mensaje_limite_alcanzado."""
        if not self.AGENTE:
            raise NotImplementedError
        return self.versionado().texto(clave)

    def mensajes_por_causa(self):
        if not self.AGENTE:
            raise NotImplementedError
        return self.versionado().mensajes_por_causa()

    def prompt_reglas(self):
        """Plantilla de reglas con {nombre_bot} y {nombre_empresa} (prefijo cacheable)."""
        raise NotImplementedError

    def prompt_reglas_del_turno(self, turno):
        """Reglas para ESTE turno: un agente puede dar otras en voz. Por defecto, las de siempre."""
        return self.prompt_reglas()

    def prompt_cierre(self, turno):
        """Cierre del prompt (parte volátil): lo último que lee el modelo."""
        raise NotImplementedError

    def prompt_del_ramo(self):
        """Prompt completo del ramo: entra en el alcance del caché semántico."""
        raise NotImplementedError

    def contexto_cotizacion(self, conversacion, plan_ids):
        """(texto, aseguradoras) de lo que se cotizó."""
        raise NotImplementedError

    def contexto_cotizacion_del_turno(self, turno):
        """Contexto de la cotización para ESTE turno: un agente puede recortarlo según
        la pregunta. Por defecto, el completo."""
        return self.contexto_cotizacion(turno.conversacion, turno.plan_ids)

    def contexto_documentos(self, conversacion):
        """Texto estable extra (p. ej. los PDF de los planes) o ''."""
        return ''

    def contexto_rag(self, query, aseguradoras, conversacion, plan_ids):
        """(texto, rags_consultados) del conocimiento del ramo."""
        raise NotImplementedError

    def planes_de(self, cotizacion):
        """Queryset de los planes cotizados (entra en la identidad de la respuesta)."""
        raise NotImplementedError

    def firma_planes(self, cotizacion, plan_ids):
        """Productos o planes en foco, para el alcance del caché semántico."""
        raise NotImplementedError

    def partes_del_alcance(self, turno):
        """Productos en foco + entorno + versión del agente + lo propio del agente.
        El entorno y la versión los pone el motor: una respuesta nunca cruza de un
        bróker a otro, ni del borrador del laboratorio a producción, ni sobrevive a
        publicar instrucciones nuevas (antes solo AM ponía la versión)."""
        return (list(self.firma_planes(turno.conversacion.cotizacion, turno.plan_ids))
                + ['entorno-%s' % getattr(turno.empresa, 'pk', ''), 'version-%s' % self.huella_version()]
                + list(self.alcance_extra(turno)))

    def alcance_extra(self, turno):
        """Más partes del alcance del caché semántico (pantalla); entorno y versión ya van."""
        return []

    def respuesta_meta(self, turno):
        """Respuesta exacta desde la base (cuántos planes, el más barato) o None."""
        return None

    def usa_respuesta_aprendida(self, turno):
        return True

    def usa_tools(self, turno):
        return True

    # Clase de herramientas del ramo (subclase de ia.motor.herramientas_cotizacion).
    HERRAMIENTAS = None

    def turno_con_tools(self, provider, llm, turno, asesor):
        """Turno con tool-calling: (respuesta, ai_message, tokens_entrada, tokens_salida,
        system_prompt). El prompt sale de las MISMAS piezas que el single-shot (reglas
        del turno, ajustes del agente y cierre); solo cambia el contexto: el índice de
        planes en vez del volcado completo. `respuesta` vacía = cae al single-shot."""
        from ia.asesor import bloque_contacto_asesor
        from ia.motor.herramientas import bucle_herramientas
        herramientas = self.HERRAMIENTAS(turno.conversacion, turno.plan_ids)
        estable = '\n\n'.join([herramientas.prompt_ligero(), bloque_contacto_asesor(asesor)])
        estable, cierre = self.ajustar_contexto(turno, asesor, estable, self.cierre_del_turno(turno))
        try:
            prefetch = herramientas.prefetch(turno.pregunta)
        except Exception as e:
            self.log(turno, 'Pre-fetch determinista falló; sigue el bucle normal: %s' % e)
            prefetch = ''
        system_prompt = '\n\n'.join(p for p in [
            self.prompt_reglas_del_turno(turno).format(
                nombre_bot=turno.config.nombre_bot or 'Asistente', nombre_empresa=asesor['empresa']),
            estable, herramientas.INSTRUCCION, prefetch, cierre] if p)
        mensajes = [('system', system_prompt)] + list(turno.historial) + [('human', turno.pregunta)]
        config = turno.config
        llm_cierre = provider.get_llm(
            apikey=config.api_key_efectiva(), model_name=config.modelo_efectivo(),
            max_output_tokens=config.tope_salida(), temperature=self.parametro('temperatura', float, 0.2),
            base_url=(config.base_url_efectiva() or '').strip() or None, razonamiento=False)
        respuesta, ai, tokens_in, tokens_out = bucle_herramientas(
            provider, llm, mensajes, herramientas.tools(), etiqueta=self.CODIGO, llm_cierre=llm_cierre)
        return respuesta, ai, tokens_in, tokens_out, system_prompt

    def ajustar_contexto(self, turno, asesor, estable, cierre):
        """Último ajuste del contexto estable y del cierre. Devuelve (estable, cierre)."""
        return estable, cierre

    def cierre_del_turno(self, turno):
        """Cierre del agente + la línea de estilo según el ánimo del cliente (parte
        volátil del prompt: no rompe el prefijo cacheable)."""
        from ia.motor.salida import detectar_animo
        cierre = self.prompt_cierre(turno)
        turno.animo, guia = detectar_animo(turno.pregunta)
        return '%s\n\nTONO DE ESTE TURNO: %s' % (cierre, guia) if guia else cierre

    def etapa_inicial(self, turno):
        return 'Revisando tu cotización…'

    def parametro(self, clave, tipo, defecto):
        """Parámetros del agente (temperatura, historial, tope de voz)."""
        if not self.AGENTE:
            return defecto
        return self.versionado().parametro(clave, tipo)

    def pantalla(self, request):
        return None

    def huella_version(self):
        if not self.AGENTE:
            return 'v0'
        try:
            from ia import versiones
            return versiones.huella(self.AGENTE)
        except Exception:
            return 'v0'

    def config(self, empresa, request):
        from ia.credencial_prueba import config_ia
        return config_ia(empresa, request)   # en el laboratorio, con la API Key elegida

    def metadatos_base(self, turno):
        """Cómo firma el agente su consumo y sus logs."""
        return {}

    def conversacion_del_consumo(self, turno):
        """FK del consumo. El chat AM firma su consumo por metadatos
        (`am_conversacion_id`); el FK queda libre."""
        return None

    def al_cerrar_frase(self, turno):
        """Callable que recibe el texto acumulado al terminar cada frase (voz): `voz_decir`
        lee cada frase mientras llega y debe reconocerla. None si el agente no habla."""
        if not self.PERFIL_VOZ:
            return None
        from ia.voz.chatbot import guardar_respuesta_en_curso
        from ia.voz.perfil import obtener_perfil
        perfil = obtener_perfil(self.PERFIL_VOZ)
        return lambda texto: guardar_respuesta_en_curso(perfil, turno.conversacion, texto)

    # ── Piezas comunes ────────────────────────────────────────────────────
    def respuesta_sin_llm(self, pregunta):
        texto = pregunta.strip()
        if len(texto) <= 60 and _SALUDO_RE.match(texto):
            return self.texto('respuesta_saludo')
        if len(texto) <= 40 and _ACK_RE.match(texto):
            return self.texto('respuesta_ack')
        return None

    def ventana_historial(self):
        """Mensajes completos del historial del prompt; el resumen cubre los anteriores."""
        try:
            return int(self.parametro('max_historial_mensajes', int, VENTANA_RECIENTE) or VENTANA_RECIENTE)
        except Exception:
            return VENTANA_RECIENTE

    def historial(self, conversacion):
        """Últimos N mensajes como (role, contenido), con recorte asimétrico."""
        n = self.ventana_historial()
        mensajes = list(
            conversacion.mensajes.filter(status=True)
            .exclude(role='ai', proveedor__in=PROVEEDORES_FUERA_DEL_HISTORIAL)
            .order_by('-id')[:n])[::-1]
        historial = []
        for indice, m in enumerate(mensajes):
            es_humano = m.role == 'human'
            contenido = m.contenido or ''
            es_ultima_ia = (not es_humano) and indice >= len(mensajes) - 2
            tope = MAX_CHARS_HISTORIAL_HUMANO if es_humano else (
                MAX_CHARS_HISTORIAL_IA_RECIENTE if es_ultima_ia else MAX_CHARS_HISTORIAL_IA)
            if len(contenido) > tope:
                contenido = contenido[:tope] + '… [respuesta previa recortada]'
            historial.append(('human' if es_humano else 'ai', contenido))
        return historial

    def clave_cache(self, turno):
        base = '%s|%s|%s|%s|%s' % (
            turno.conversacion.empresa_id, turno.conversacion.cotizacion_id, turno.pantalla or '',
            ','.join(str(p) for p in sorted(turno.plan_ids or [])),
            re.sub(r'\s+', ' ', turno.pregunta.strip().lower()))
        # Publicar o activar otra versión del agente no sirve respuestas de la anterior.
        base += '|%s|%s' % (self.version_respuesta(turno.conversacion), self.huella_version())
        return self.PREFIJO_CACHE + hashlib.md5(base.encode('utf-8')).hexdigest()

    def version_respuesta(self, conversacion):
        """Identidad de una respuesta: la cotización y sus planes, el modelo y el
        conocimiento publicado. Si algo cambia, la respuesta cacheada ya no sirve."""
        import json
        from django.forms.models import model_to_dict
        from ia.models import ConfiguracionIAEmpresa
        from ia.consumo.tarifas import VERSION
        from ia.rag.cache_semantico import sello_conocimiento
        config = ConfiguracionIAEmpresa.todos.filter(empresa_id=conversacion.empresa_id, status=True).first()
        cotizacion = conversacion.cotizacion
        planes = list(self.planes_de(cotizacion).order_by('pk').values()) if cotizacion else []
        # Sin la conversación: la caché solo se lee al abrir una conversación NUEVA, así
        # que con su id en la clave nunca acertaba. La cotización ya es del mismo cliente.
        datos = {'version': VERSION, 'ramo': self.CODIGO, 'etapa': conversacion.etapa, 'cotizacion': model_to_dict(cotizacion) if cotizacion else {},
                 'planes': planes, 'modelo': config.modelo_efectivo() if config else '',
                 'proveedor': config.proveedor_efectivo() if config else '',
                 'conocimiento': sello_conocimiento(self.modelo_rag())}
        return hashlib.sha256(json.dumps(datos, sort_keys=True, default=str).encode()).hexdigest()

    def armar_contexto(self, turno):
        """Contexto partido por VOLATILIDAD: (estable, volatil, metadatos).

        - ESTABLE: la cotización (y sus documentos). Es el mismo texto turno a turno,
          así que viaja en el prefijo cacheable del prompt.
        - VOLÁTIL: el resumen de la conversación y el conocimiento del RAG, que
          cambian con cada pregunta; si fueran antes romperían el caché.
        Si la pregunta se contesta con los datos de la cotización (precio, cuota,
        contacto), ni el RAG ni los documentos aportan y no se buscan."""
        from ia.motor.historial import bloque_resumen
        from ia.rag.retrieval import es_pregunta_directa, expandir_query
        conversacion, pregunta = turno.conversacion, turno.pregunta
        contexto_cot, aseguradoras = self.contexto_cotizacion_del_turno(turno)
        # Sin cotización (paso 1) no hay atajo: la "pregunta directa" existe porque la
        # respuesta ya está en la cotización. Saltando el RAG el asistente derivaba al
        # asesor teniendo la respuesta indexada en la memoria del bróker.
        directa = es_pregunta_directa(pregunta) and not turno.sin_cotizacion
        documentos, contexto_rag, rags, query = '', '', [], pregunta
        if not directa:
            documentos = self.contexto_documentos(conversacion)
            # El RAG recibe la pregunta enriquecida con el hilo cuando es un
            # seguimiento corto ("¿y el deducible?"); el prompt sigue con la original.
            query = expandir_query(pregunta, self.historial(conversacion))
            contexto_rag, rags = self.contexto_rag(query, aseguradoras, conversacion, turno.plan_ids)

        estables = ['=== CONTEXTO ===', contexto_cot]
        if documentos:
            estables.append('INFORMACIÓN DE LOS PDF DE LOS PLANES:\n%s' % documentos)
        volatiles = []
        resumen = bloque_resumen(conversacion, ventana=self.ventana_historial())
        if resumen:
            volatiles.append(resumen)
        if contexto_rag:
            volatiles.append('CONOCIMIENTO DE LAS ASEGURADORAS:\n%s' % contexto_rag)
        volatiles.append('=== FIN DEL CONTEXTO ===')
        metadatos = {
            'planes_seleccionados': list(turno.plan_ids) if turno.plan_ids else 'todos',
            'rags_consultados': rags,
            'chars_contexto_cotizacion': len(contexto_cot),
            'cotizacion_sin_coberturas': getattr(turno, 'cotizacion_sin_coberturas', False),
            'chars_contexto_pdf': len(documentos),
            'chars_contexto_rag': len(contexto_rag),
            'aseguradoras': [a.nombre for a in aseguradoras],
            'pregunta_directa': directa,
            'query_rag_expandida': query != pregunta,
        }
        return '\n\n'.join(estables), '\n\n'.join(volatiles), metadatos

    def metadatos(self, turno, respuesta='', modo='', **extra):
        """Metadatos de TODO consumo o log de un turno (también de los atajos sin
        LLM y de los errores): la traza y los reportes los leen igual."""
        meta = dict(self.metadatos_base(turno))
        meta['pregunta'] = (turno.pregunta or '')[:500]
        meta['respuesta'] = (respuesta or '')[:1000]
        if modo:
            meta['modo'] = modo
        meta.update(extra)
        return meta

    def log(self, turno, mensaje, nivel='warning', **kwargs):
        from ia.funciones.registros import registrar_log_ia
        registrar_log_ia(self.LOG, mensaje, empresa=turno.empresa, nivel=nivel, **kwargs)

    def guardar_mensajes(self, turno, respuesta, proveedor, modelo):
        """Pregunta y respuesta del turno en la conversación; devuelve la respuesta."""
        Mensaje = self.modelo_mensaje()
        Mensaje.objects.create(conversacion=turno.conversacion, canal=turno.canal, role='human',
                               contenido=turno.pregunta[:4000])
        return Mensaje.objects.create(conversacion=turno.conversacion, canal=turno.canal, role='ai',
                                      contenido=respuesta, proveedor=proveedor, modelo=(modelo or '')[:100])

    def responder_sin_llm(self, turno, respuesta, modo, proveedor, modelo, **extra):
        """Atajo sin LLM (saludo, meta, cachés, respuesta aprendida): guarda el turno
        y su fila de consumo en $0."""
        msg_ai = self.guardar_mensajes(turno, respuesta, proveedor, modelo)
        registrar_consumo(
            empresa=turno.empresa, conversacion=self.conversacion_del_consumo(turno), origen=ORIGEN_CHAT,
            tokens_entrada=0, tokens_salida=0, modelo=modelo, proveedor=proveedor,
            metadatos=self.metadatos(turno, respuesta, modo, mensaje_id=msg_ai.pk, **extra))
        return RespuestaIA(respuesta, mensaje_id=msg_ai.pk)

    def responder_error(self, turno, mensaje, log=None, **extra):
        """Turno que termina en error: si el agente lo pide queda en la conversación
        (la pregunta y el texto que vio el cliente) y, si viene `log`, en el log."""
        if self.GUARDA_TURNOS_FALLIDOS:
            self.guardar_mensajes(turno, mensaje, PROVEEDOR_ERROR, '')
        if log:
            self.log(turno, log, metadatos=self.metadatos(turno, mensaje, **extra))
        return RespuestaIA(mensaje, error=True)

    # ── El turno ──────────────────────────────────────────────────────────
    def responder(self, conversacion, pregunta, request=None, plan_ids=None, modo_voz=False):
        """Turno bloqueante: envoltorio del generador, así el endpoint clásico y el de
        streaming comparten toda la lógica."""
        resultado = None
        for evento in self.turno(conversacion, pregunta, request=request, plan_ids=plan_ids,
                                 streaming=False, modo_voz=modo_voz):
            if 'fin' in evento:
                resultado = evento['fin']
        return resultado if resultado is not None else RespuestaIA(
            self.texto('mensaje_fuera_de_servicio'), error=True)

    def turno(self, conversacion, pregunta, request=None, plan_ids=None, streaming=True,
              credencial_forzada=None, modo_voz=False):
        """Turno como generador de eventos. `modo_voz`: el mismo cerebro contestando
        por la voz del asistente (respuesta corta, sin cachés del chat, canal 'voz')."""
        from ia.motor.sanitizar import sanitizar_entrada
        # El largo lo decide la versión del agente (hasta 4000): la vista ya rechaza lo
        # que se pasa; antes aquí se cortaba en 1000 sin aviso.
        try:
            largo = max(1000, int(self.parametro('max_chars_pregunta', int, 1000) or 1000))
        except Exception:
            largo = 1000
        t = Turno(conversacion, sanitizar_entrada(pregunta, max_chars=largo), request, plan_ids, streaming,
                  modo_voz, credencial_forzada)
        t.pantalla = self.pantalla(request)

        t.config = config = self.config(t.empresa, request)
        if config is None:
            yield {'fin': self.responder_error(t, self.texto('mensaje_fuera_de_servicio'),
                                               log='La empresa no tiene configuración de IA')}
            return
        if not config.activo or not config.credenciales_completas():
            yield {'fin': self.responder_error(t, self.texto('mensaje_servicio_inactivo'),
                                               log='Asistente inactivo o sin credencial')}
            return
        # Credencial del entorno en pausa (falló por llave o cupo hace poco): el turno
        # va directo al respaldo en vez de pagar otra vez la latencia del fallo.
        # El laboratorio (copia que no se guarda) prueba SU llave aunque esté en pausa.
        if credencial_forzada is None and 'save' not in vars(config):
            from ia.providers.conexion import credencial_respaldo, en_cuarentena
            if en_cuarentena(config.credencial_efectiva_id()):
                credencial_forzada = t.credencial_forzada = credencial_respaldo(config)
        # Reintento con la credencial de respaldo: sobre una copia que no se guarda,
        # la del entorno queda como estaba y el respaldo dura lo que dura la pregunta.
        if credencial_forzada is not None:
            from ia.credencial_prueba import config_con_credencial
            t.config = config = config_con_credencial(config, credencial_forzada)
        if config.supera_limite_diario():
            yield {'fin': self.responder_error(
                t, self.texto('mensaje_limite_alcanzado'),
                log='Límite diario de tokens alcanzado (%s)' % config.limite_diario_tokens)}
            return
        if config.supera_limite_mensual():
            yield {'fin': self.responder_error(
                t, self.texto('mensaje_limite_alcanzado'),
                log='Presupuesto mensual agotado: $%s consumidos de $%s — el asistente queda pausado '
                    'hasta ampliar el límite o iniciar el nuevo mes.' % (
                        config.costo_consumido_mes(), config.limite_mensual_usd))}
            return

        atajo = self._atajo(t)
        if atajo is not None:
            yield {'fin': atajo}
            return
        yield from self._turno_con_llm(t)

    def _atajo(self, t):
        """Respuestas sin LLM, de la más barata a la más cara de averiguar."""
        fija = self.respuesta_sin_llm(t.pregunta)
        if fija is not None:
            return self.responder_sin_llm(t, fija, 'saludo', PROVEEDOR_FIJO, 'respuesta-fija')
        try:
            meta = self.respuesta_meta(t)
        except Exception:
            meta = None
        if meta:
            return self.responder_sin_llm(t, meta, 'meta', 'datos', 'meta')
        # Pregunta idéntica sobre la misma cotización/planes, solo al empezar la conversación.
        # La clave (que lee la cotización, sus planes y el sello del conocimiento) solo se
        # arma en ese caso: antes se calculaba en todos los turnos para no usarse.
        primera = not t.modo_voz and not t.conversacion.mensajes.filter(status=True).exists()
        t.clave_cache = self.clave_cache(t) if primera else None
        cacheada = _cache().get(t.clave_cache) if primera else None
        if cacheada:
            return self.responder_sin_llm(t, cacheada, 'cache', 'cache', t.config.modelo_efectivo(),
                                          cache_hit=True)
        # Fuente de verdad colectiva: pregunta (casi) igual ya validada → directa, $0.
        try:
            from ia.rag.fuente_verdad import respuesta_validada
            aprendida = respuesta_validada(self.modelo_rag().get_general(), t.pregunta) if (
                self.usa_respuesta_aprendida(t)) else None
        except Exception:
            aprendida = None
        if aprendida:
            return self.responder_sin_llm(t, aprendida, 'aprendida', 'rag-general', 'aprendida')
        return None

    def _turno_con_llm(self, t):
        from ia.asesor import bloque_contacto_asesor, datos_asesor
        from ia.providers import get_provider
        config, empresa = t.config, t.empresa
        t.modelo = config.modelo_efectivo()
        cerrar_frase = self.al_cerrar_frase(t) if (t.modo_voz and t.streaming) else None
        try:
            yield {'etapa': self.etapa_inicial(t)}
            t.historial = self.historial(t.conversacion)
            # Caché semántico (flag IA_CACHE_SEMANTICO): pregunta equivalente ya
            # respondida para los MISMOS productos → sin LLM. Va ANTES de armar el
            # contexto: en un acierto, el RAG, sus embeddings y Tika no se pagan.
            from ia.rag import cache_semantico as csem
            alcance = embedder_csem = None
            if not t.modo_voz and csem.activo() and csem.pregunta_cacheable(t.pregunta, t.historial):
                Rag = self.modelo_rag()
                alcance = csem.clave_alcance(self.RAMO, self.partes_del_alcance(t),
                                             csem.sello_conocimiento(Rag), prompt=self.prompt_del_ramo())
                embedder_csem = csem.embeddings_del_ramo(Rag)
                hit = csem.buscar(alcance, t.pregunta, embedder_csem)
                if hit:
                    respuesta, info = hit
                    t.guardado = True
                    yield {'fin': self.responder_sin_llm(t, respuesta, 'semantico', 'cache', 'semantico',
                                                         cache_hit=True, cache_semantico=info)}
                    return

            estable, volatil, meta_contexto = self.armar_contexto(t)
            # Contacto real del asesor (y lo fijo que agregue el agente, como el enlace
            # para cotizar) va ANTES de la cotización: la cotización trae partes que
            # entran o no según la pregunta (tabla de coberturas en AM, PDF de los
            # planes) y, si lo fijo iba detrás, cada cambio rompía el caché de todo.
            asesor = datos_asesor(empresa)
            fijo, cierre = self.ajustar_contexto(t, asesor, bloque_contacto_asesor(asesor), self.cierre_del_turno(t))
            estable = fijo + '\n\n' + estable

            # PREFIJO CACHEABLE = reglas + cotización (idéntico turno a turno). Solo las
            # reglas quedan por debajo del mínimo que exigen los proveedores para
            # cachear; con la cotización el prefijo pasa el umbral y el descuento aplica.
            prefijo = '\n\n'.join([
                self.prompt_reglas_del_turno(t).format(nombre_bot=config.nombre_bot or 'Asistente',
                                            nombre_empresa=asesor['empresa']),
                estable])
            t.system_prompt = '\n\n'.join([prefijo, volatil, cierre])
            meta_contexto['chars_prefijo_cacheable'] = len(prefijo)

            provider = get_provider(config.proveedor_efectivo())
            t.nombre_proveedor = provider.name
            tope_salida = config.tope_salida()
            if t.modo_voz:
                tope_salida = min(tope_salida, self.parametro('tope_salida_voz', int, tope_salida))
            temperatura = self.parametro('temperatura', float, 0.2)

            def crear_llm(tope):
                return provider.get_llm(
                    apikey=config.api_key_efectiva(), model_name=t.modelo, max_output_tokens=tope,
                    temperature=temperatura, base_url=(config.base_url_efectiva()).strip() or None)
            llm = crear_llm(tope_salida)

            yield {'etapa': 'Redactando la respuesta…'}
            respuesta, ai_message, tokens_entrada, tokens_salida, info_llamada = None, None, 0, 0, {}

            # Camino agéntico (tool-calling), opcional y con fallback total: el modelo
            # pide los datos que necesita en vez de recibir todo empujado.
            if self.usa_tools(t) and self._tools_activas(provider):
                try:
                    t.llm_llamado = True
                    respuesta, ai_message, tokens_entrada, tokens_salida, system_tools = (
                        self.turno_con_tools(provider, llm, t, asesor))
                    if respuesta:
                        t.modo = 'tool_calling'
                        t.system_prompt = system_tools
                        if t.streaming:
                            t.parcial.append(respuesta)
                            yield {'token': respuesta}
                    else:
                        # Sin texto se cae al single-shot, pero esas vueltas se pagaron.
                        self._consumo_sin_respuesta(t, tokens_entrada, tokens_salida, modo='tool_calling',
                                                    descartado='tool_calling sin respuesta')
                        respuesta = None
                except Exception as e_tools:
                    self.log(t, 'Tool-calling falló; fallback a single-shot: %s' % e_tools,
                             tb=traceback.format_exc(), metadatos=self.metadatos(t, modo='tool_calling'))
                    # Las vueltas que alcanzaron a responder antes del fallo ya se pagaron.
                    pagado_in, pagado_out = uso_adjunto(e_tools)
                    if pagado_in or pagado_out:
                        self._consumo_sin_respuesta(t, pagado_in, pagado_out, modo='tool_calling',
                                                    descartado='tool_calling con error')
                    respuesta, ai_message, tokens_entrada, tokens_salida = None, None, 0, 0

            # Camino clásico single-shot (default, y fallback del agéntico). 429 de
            # ritmo, respuesta vacía por razonamiento y corte por tope: ia/motor/llamada.py.
            if respuesta is None:
                from ia.motor.llamada import llamar_llm
                mensajes = [provider.mensaje_sistema(prefijo, volatil, cierre)]
                mensajes.extend(t.historial)
                mensajes.append(('human', t.pregunta))
                t.llm_llamado = True
                respuesta, ai_message, tokens_entrada, tokens_salida, info_llamada = (
                    yield from _acumulando(llamar_llm(provider, llm, mensajes, t.streaming,
                                                      rehacer_llm=crear_llm, tope_base=tope_salida),
                                           t.parcial, cerrar_frase))
            if not respuesta:
                # Vacía tras los reintentos de llamar_llm: el proveedor igual la cobró.
                self._consumo_sin_respuesta(t, tokens_entrada, tokens_salida, descartado='respuesta vacía')
                t.consumo_registrado = True
                raise ValueError('El proveedor devolvió una respuesta vacía')

            from ia.motor.salida import revisar
            contexto_verificacion = t.system_prompt
            if t.modo == 'tool_calling':
                try:
                    contexto_verificacion += '\n' + self.contexto_cotizacion(t.conversacion, t.plan_ids)[0]
                except Exception:
                    pass
            respuesta, marcas_salida = revisar(respuesta, self.prompt_reglas_del_turno(t), contexto_verificacion)
            if marcas_salida.get('eco_interno') or marcas_salida.get('montos_sin_respaldo'):
                self.log(t, 'Salida del modelo marcada: %s' % marcas_salida,
                         metadatos=self.metadatos(t, respuesta, t.modo, salida=marcas_salida))

            tokens_cacheados = info_llamada.get(
                'tokens_cacheados', provider.tokens_cacheados(ai_message) if ai_message is not None else 0)
            tokens_estimados = not tokens_entrada and not tokens_salida
            if tokens_estimados:
                tokens_entrada, tokens_salida = t.tokens_entrada_estimados(), len(respuesta) // 4
            latencia_ms = int((time.time() - t.inicio) * 1000)

            msg_ai = self.guardar_mensajes(t, respuesta, provider.name, t.modelo)
            t.guardado = True
            registrar_consumo(
                empresa=empresa, conversacion=self.conversacion_del_consumo(t), origen=ORIGEN_CHAT,
                tokens_entrada=tokens_entrada, tokens_salida=tokens_salida,
                modelo=t.modelo, proveedor=provider.name, credencial=config._cred(),
                base_url=config.base_url_efectiva(),
                metadatos=self.metadatos(
                    t, respuesta, t.modo, mensaje_id=msg_ai.pk, latencia_ms=latencia_ms,
                    contexto=meta_contexto, prompt_sistema=t.system_prompt[:5000],
                    mensajes_historial_usados=len(t.historial), streaming=bool(t.streaming),
                    tokens_estimados=tokens_estimados,
                    # 0 turno tras turno = el prefijo estable no se está reutilizando.
                    tokens_cacheados=tokens_cacheados, llamada=info_llamada, salida=marcas_salida,
                    animo=getattr(t, 'animo', 'neutral')))

            if config.msgerror:
                _guardar_msgerror(config, None)
            # Solo la primera pregunta de la conversación (sin historial que la condicione).
            # Una respuesta marcada (eco o montos sin respaldo) no se sirve a nadie más.
            dudosa = bool(marcas_salida.get('eco_interno') or marcas_salida.get('montos_sin_respaldo'))
            try:
                if t.clave_cache and not dudosa and len(self.historial(t.conversacion)) <= 2:
                    _cache().set(t.clave_cache, respuesta, CACHE_RESPUESTAS_TTL)
            except Exception:
                pass
            if alcance and not dudosa and not info_llamada.get('recortada'):
                csem.guardar(alcance, t.pregunta, respuesta, embeddings=embedder_csem)
            # Resumen rolling del historial (cola, no suma latencia).
            try:
                from ia.motor.historial import actualizar_resumen_en_background
                fk = self.conversacion_del_consumo(t)
                actualizar_resumen_en_background(
                    t.conversacion, config, registrar_consumo, ORIGEN_RESUMEN,
                    conversacion_fk=fk, metadatos=None if fk is not None else self.metadatos_base(t),
                    ventana=self.ventana_historial())
            except Exception:
                pass
            yield {'fin': RespuestaIA(respuesta, mensaje_id=msg_ai.pk)}

        except GeneratorExit:
            self._cortado(t)
            raise

        except Exception as e:
            yield from self._fallo(t, e)

    def _tools_activas(self, provider):
        """Un solo interruptor para todos los agentes (y el proveedor debe soportarlo)."""
        from ia.motor.herramientas import provider_soporta_tools, tools_habilitado
        return tools_habilitado() and provider_soporta_tools(provider)

    def _cortado(self, t):
        """El cliente cerró la conexión a mitad (SSE abortado): queda lo que alcanzó a
        salir y, si el LLM ya se llamó, su consumo estimado."""
        if t.guardado:
            return
        texto = ''.join(t.parcial).strip()
        if self.GUARDA_TURNOS_FALLIDOS:
            try:
                self.guardar_mensajes(t, texto, PROVEEDOR_INTERRUMPIDO, t.modelo)
            except Exception as e:
                self.log(t, 'No se guardó el turno interrumpido: %s' % e, metadatos=self.metadatos(t, texto))
        if t.llm_llamado:
            self._consumo_sin_respuesta(t, 0, 0, texto=texto, interrumpido=True)

    def _consumo_sin_respuesta(self, t, tokens_entrada, tokens_salida, texto='', modo=None, **marca):
        """Consumo de una llamada pagada que no terminó en respuesta guardada (cliente que
        corta, tools sin texto, respuesta vacía, error a mitad del stream). Sin usage del
        proveedor se estima: los topes diarios y el presupuesto tienen que verlo."""
        estimados = not tokens_entrada and not tokens_salida
        if estimados:
            tokens_entrada, tokens_salida = t.tokens_entrada_estimados(), len(texto) // 4
        try:
            registrar_consumo(
                empresa=t.empresa, conversacion=self.conversacion_del_consumo(t), origen=ORIGEN_CHAT,
                tokens_entrada=tokens_entrada, tokens_salida=tokens_salida,
                modelo=t.modelo, proveedor=t.nombre_proveedor or PROVEEDOR_INTERRUMPIDO,
                credencial=t.config._cred(),
                metadatos=self.metadatos(t, texto, modo or t.modo, tokens_estimados=estimados,
                                         latencia_ms=int((time.time() - t.inicio) * 1000),
                                         streaming=bool(t.streaming), **marca))
        except Exception as e:
            self.log(t, 'No se registró el consumo de una llamada sin respuesta: %s' % e)

    def _fallo(self, t, e):
        config = t.config
        causa = clasificar_error_proveedor(e)
        self.log(t, str(e), nivel='error', tb=traceback.format_exc(), metadatos=self.metadatos(
            t, modo=t.modo, proveedor=config.get_proveedor_display(),
            modelo=config.modelo or '(default del proveedor)', causa=causa,
            era_respaldo=t.credencial_forzada is not None))
        # Intentos descartados (uso real que trae la excepción) o error a mitad del
        # stream (lo que alcanzó a salir, estimado): ya se pagaron.
        pagado_in, pagado_out = uso_adjunto(e)
        if (t.parcial or pagado_in or pagado_out) and not t.guardado and not t.consumo_registrado:
            self._consumo_sin_respuesta(t, pagado_in, pagado_out, texto=''.join(t.parcial), error=causa)
            t.consumo_registrado = True

        from ia.providers.conexion import poner_en_cuarentena
        poner_en_cuarentena(config.credencial_efectiva_id(), causa, e)
        # Failover: un solo reintento, con otra credencial sana. El reintento guarda
        # su propio turno: aquí no se guarda nada para no duplicarlo.
        # Si ya salió texto al cliente no se reintenta: vería la respuesta duplicada.
        if (not t.guardado and not t.parcial and t.credencial_forzada is None
                and causa in CAUSAS_FAILOVER):
            from ia.providers.conexion import credencial_respaldo
            respaldo = credencial_respaldo(config)
            if respaldo is not None:
                self.log(t, 'Failover: %s falló por %s; se responde con %s.' % (
                    config.credencial_nombre(), causa, respaldo.nombre), metadatos=self.metadatos(
                    t, causa=causa, credencial_fallida=config.credencial_nombre(),
                    credencial_respaldo=respaldo.nombre))
                from ia.red.sdk_http import reiniciar_intentos
                reiniciar_intentos()
                reintento = self.turno(t.conversacion, t.pregunta, request=t.request, plan_ids=t.plan_ids,
                                       streaming=t.streaming, credencial_forzada=respaldo,
                                       modo_voz=t.modo_voz)
                try:
                    for evento in reintento:
                        yield evento
                finally:
                    reintento.close()
                return

        _guardar_msgerror(config, sin_secretos(str(e))[:2000])
        mensaje = mensaje_para_cliente(e, self.mensajes_por_causa(), self.texto('mensaje_fuera_de_servicio'))
        if t.guardado:
            yield {'fin': RespuestaIA(mensaje, error=True)}
        else:
            yield {'fin': self.responder_error(t, mensaje)}


def _guardar_msgerror(config, valor):
    """Solo la columna msgerror: un save() completo guardaría la credencial de
    respaldo pisada en memoria (failover) y borraría lo que el admin cambió mientras
    tanto."""
    config.msgerror = valor
    # Copias que no se guardan (laboratorio, respaldo del failover): la fila no se toca.
    if not getattr(config, 'pk', None) or 'save' in vars(config):
        return
    try:
        type(config).objects.filter(pk=config.pk).update(msgerror=valor)
    except Exception:
        pass


def _acumulando(generador, parcial, al_cerrar_frase=None):
    """`yield from` que además junta en `parcial` los tokens que van saliendo (si el
    cliente se desconecta queda lo que alcanzó a recibir). `al_cerrar_frase` recibe
    el texto acumulado cada vez que termina una frase."""
    try:
        while True:
            evento = next(generador)
            if 'token' in evento:
                parcial.append(evento['token'])
                if al_cerrar_frase and _FIN_DE_FRASE.search(evento['token']):
                    al_cerrar_frase(''.join(parcial))
            yield evento
    except StopIteration as fin:
        return fin.value
    finally:
        generador.close()
