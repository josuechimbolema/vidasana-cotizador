# -*- coding: utf-8 -*-
"""Acciones de voz de la pantalla de un agente (el navegador las pide al chat).

La voz usa la MISMA conversación del chat del agente: cada turno hablado queda
guardado como mensaje. Dos motores, según la configuración de voz del agente
(API Keys + Laboratorio de voz), nunca según el código:

- `chatbot` (`voz_*`): el MISMO cerebro del chat contesta; el navegador escucha
  y la boca es la voz del navegador, un servidor propio (Edge/Piper) o el TTS
  de la credencial de voz.
- `live` (`live_*`): Gemini Live, con las herramientas del perfil, si la
  credencial de voz es un modelo Live.

Protecciones (el chat de un cotizador es público):
- La voz solo existe si la configuración del agente la activó (`activo_cotizador`).
- Sin tope de llamadas; solo aplican los topes de consumo de IA del entorno.
- Cada motor deja su marca en la sesión al abrir la llamada: herramientas y
  turnos de Live exigen una llamada Live abierta desde esta sesión; preguntar y
  leer frases exigen una llamada del chatbot.
- `voz_decir` solo lee lo que el asistente dijo en esta conversación (o las
  frases fijas del navegador), con un tope de frases por hora.
- `voz_transcribir` exige la llamada abierta, un WAV mono de hasta 30 s y un
  tope por hora: la transcripción cuesta.
- Lo que manda el navegador en `live_turno` nunca alimenta el aprendizaje.

Cada agente crea una `VistaVoz` con su perfil y cómo encontrar su conversación.
"""
import time
import traceback

from django.http import JsonResponse

from ia.voz.chatbot import (
    MOTOR_CHATBOT, MOTOR_LIVE, VOZ_NAVEGADOR, abrir_sesion_chatbot, decir, metadatos_voz, motor_de_voz,
    respuesta_en_curso,
)
from ia.voz.constantes import (
    FACTOR_TOPE_ENTORNO, FACTOR_TOPE_IP, MAX_SESIONES_VOZ_POR_HORA, MAX_TURNOS_LIVE_POR_HORA,
    FRASES_FIJAS_NAVEGADOR, MAX_BYTES_AUDIO_TRANSCRIPCION, MAX_ERRORES_SIN_LLAMADA_POR_HORA,
    MAX_FRASES_VOZ_POR_HORA, MAX_TRANSCRIPCIONES_POR_HORA, MENSAJES_IA_PARA_DECIR,
)
from ia.voz.texto import json_o_vacio, normalizar_para_comparar

ACCIONES_LIVE = ('live_sesion', 'live_tool', 'live_turno', 'live_error')
ACCIONES_CHATBOT = ('voz_sesion', 'voz_preguntar', 'voz_decir', 'voz_reporte', 'voz_transcribir')
ACCIONES_VOZ = ACCIONES_LIVE + ACCIONES_CHATBOT
_FRASES_FIJAS = {normalizar_para_comparar(f) for f in FRASES_FIJAS_NAVEGADOR}


def _log(*args, **kwargs):
    from ia.funciones.registros import registrar_log_ia
    registrar_log_ia(*args, **kwargs)


def _ip_cliente(request):
    """IP que pone nginx (X-Real-IP = $remote_addr); el navegador no la elige."""
    return (request.META.get('HTTP_X_REAL_IP') or request.META.get('REMOTE_ADDR') or '').strip()


def _tope_de_voz():
    return JsonResponse({'error': True, 'message': 'La voz llegó a su tope por ahora. '
                         'Sigue por el chat escrito.'}, status=429)


class VistaVoz(object):
    """Atiende las acciones de voz de un agente.

    - `resolver_conversacion(request)` -> (conversacion, JsonResponse de error | None)
    - `config_tenant(request)` -> ConfiguracionIAEmpresa | None
    - `servicio_bloqueado(request)` -> bool (límites de consumo del entorno)
    - `preguntar(request, conversacion, pregunta)` -> respuesta SSE del chat en modo voz
    - `pantalla(request)` y `rol(request, conversacion)`: contexto opcional del agente.
    - `prefijo`: marca de la sesión y de los topes (cambiarlo corta llamadas abiertas).
    - `origen_log`: origen de los logs de voz (Logs IA).
    - `conf_prueba(request, action)` -> (conf, mensaje de error): solo en un laboratorio,
      la configuración del formulario en lugar de la guardada (aunque la voz esté apagada).
    """

    def __init__(self, perfil, resolver_conversacion, config_tenant, servicio_bloqueado, preguntar,
                 mensaje_inactivo, prefijo, origen_log, pantalla=None, rol=None, nombre_chat='Chat público',
                 conf_prueba=None):
        self.perfil = perfil
        self.resolver_conversacion = resolver_conversacion
        self.config_tenant = config_tenant
        self.servicio_bloqueado = servicio_bloqueado
        self.preguntar = preguntar
        # Texto o función sin argumentos (el de la versión activa del agente).
        self._mensaje_inactivo = mensaje_inactivo
        self.prefijo = prefijo
        self.origen_log = origen_log
        self.pantalla = pantalla or (lambda request: None)
        self.rol = rol or (lambda request, conversacion: '')
        self.nombre_chat = nombre_chat
        self.conf_prueba = conf_prueba

    @property
    def mensaje_inactivo(self):
        m = self._mensaje_inactivo
        return m() if callable(m) else m

    def info(self, request, textos=None):
        """Lo que el widget del chat necesita saber de la voz al abrirse (`live` en la
        respuesta de 'abrir'): si se muestra, el avatar, el rótulo y el motor."""
        conf = self.voz_disponible(request)
        if conf is None:
            return {'disponible': False}
        return {'disponible': True, 'estilo_avatar': conf.estilo_avatar, 'rotulo': conf.rotulo_en_vivo,
                'motor': motor_de_voz(conf)[0], 'textos': textos or {}}

    # --- sesión del navegador ----------------------------------------------------
    def _clave_llamada(self, conversacion, motor):
        return '%s_voz_%s_%s' % (self.prefijo, motor, conversacion.pk)

    def _marcar_llamada(self, request, conversacion, motor):
        clave = self._clave_llamada(conversacion, motor)
        request.session[clave] = int(request.session.get(clave) or 0) + 1

    def _llamada_abierta(self, request, conversacion, motor):
        return bool(request.session.get(self._clave_llamada(conversacion, motor)))

    def _dentro_del_tope(self, request, nombre, maximo):
        """Cuenta un uso más de `nombre` en una ventana de una hora, por sesión, por
        IP y por entorno: sin cookie cada pedido es una sesión nueva."""
        from django.core.cache import caches
        cache = caches['general']
        ip = _ip_cliente(request)
        alcances = (
            ('s%s' % (request.session.session_key or ip), maximo),
            ('ip%s' % ip, maximo * FACTOR_TOPE_IP),
            ('t%s' % getattr(getattr(request, 'empresa', None), 'pk', ''), maximo * FACTOR_TOPE_ENTORNO),
        )
        ahora = time.time()
        cuentas = []
        for alcance, tope in alcances:
            clave = '%s_tope_%s_%s' % (self.prefijo, nombre, alcance)
            inicio, usados = cache.get(clave) or (ahora, 0)
            if usados >= tope:
                return False
            cuentas.append((clave, inicio, usados))
        for clave, inicio, usados in cuentas:
            cache.set(clave, (inicio, usados + 1), max(1, int(inicio + 3600 - ahora)))
        return True

    def _meta(self, request, conversacion, conf, **extra):
        meta = metadatos_voz(self.perfil, conversacion, conf, self.pantalla(request))
        meta.update(extra)
        return meta

    # --- disponibilidad ----------------------------------------------------------
    def voz_disponible(self, request):
        """Configuración de voz del agente si la voz se muestra; si no, None. Con
        el motor chatbot hace falta la credencial del chatbot del entorno."""
        conf = self.perfil.config()
        if not conf.activo_cotizador:
            return None
        # La voz publicada es de todos los brókers; cada uno la enciende con su interruptor
        # (un campo de su ConfiguracionIAEmpresa).
        campo = getattr(self.perfil, 'CAMPO_TENANT', '')
        if campo:
            config = self.config_tenant(request)
            if config is None or not getattr(config, campo, False):
                return None
        motor = motor_de_voz(conf)[0]
        if motor is None or (motor == MOTOR_LIVE and self.perfil.SOLO_CHATBOT):
            return None
        if motor == MOTOR_CHATBOT:
            config = self.config_tenant(request)
            return conf if (config and config.activo and config.credenciales_completas()) else None
        return conf

    # --- acciones ----------------------------------------------------------------
    def _abrir_llamada(self, request, conversacion, conf):
        from ia.voz.sesion import abrir_sesion_voz
        if self.servicio_bloqueado(request):
            return JsonResponse({'error': True, 'message': self.mensaje_inactivo})
        handle = (request.POST.get('handle') or '').strip()
        if handle and not self._llamada_abierta(request, conversacion, MOTOR_LIVE):
            return JsonResponse({'error': True, 'message': 'No hay una llamada de voz para retomar.'})
        # Cada token (también el de reconexión) abre gasto de Live que el servidor no ve.
        if not self._dentro_del_tope(request, 'voz_sesion', MAX_SESIONES_VOZ_POR_HORA):
            return _tope_de_voz()
        try:
            datos = abrir_sesion_voz(self.perfil, conversacion, self.config_tenant(request), conf, handle=handle,
                                     rol=self.rol(request, conversacion), pantalla=self.pantalla(request))
        except Exception as e:
            _log(self.origen_log, 'No se pudo abrir la voz del chat: %s' % e, empresa=request.empresa,
                 nivel='error', metadatos=self._meta(request, conversacion, conf))
            return JsonResponse({'error': True, 'message': 'No pude conectar la voz. Intenta de nuevo.'})
        if not handle:
            self._marcar_llamada(request, conversacion, MOTOR_LIVE)
        datos['error'] = False
        return JsonResponse(datos)

    def _abrir_llamada_chatbot(self, request, conversacion, conf):
        from ia.voz.transcripcion import escucha
        if self.servicio_bloqueado(request):
            return JsonResponse({'error': True, 'message': self.mensaje_inactivo})
        motor, voz, cred = motor_de_voz(conf)
        if motor != MOTOR_CHATBOT:
            return JsonResponse({'error': True, 'message': 'La voz no está disponible.'})
        if not self._dentro_del_tope(request, 'voz_sesion', MAX_SESIONES_VOZ_POR_HORA):
            return _tope_de_voz()
        try:
            datos = abrir_sesion_chatbot(self.perfil, conversacion, self.config_tenant(request), conf, voz, cred,
                                         pantalla=self.pantalla(request))
        except Exception as e:
            _log(self.origen_log, 'No se pudo abrir la voz (chatbot) del chat: %s' % e, empresa=request.empresa,
                 nivel='error', metadatos=self._meta(request, conversacion, conf))
            return JsonResponse({'error': True, 'message': 'No pude conectar la voz. Intenta de nuevo.'})
        self._marcar_llamada(request, conversacion, MOTOR_CHATBOT)
        # Dónde se transcribe si el navegador no reconoce la voz (Opera, Brave, Firefox).
        datos['transcripcion'], datos['escucha'] = escucha(conf)
        datos['error'] = False
        return JsonResponse(datos)

    def _texto_dicho(self, conversacion, texto):
        """True si `texto` es parte de lo que el asistente dijo en sus últimas
        respuestas, de lo que está diciendo ahora o una frase fija del navegador."""
        buscado = normalizar_para_comparar(texto)
        if not buscado:
            return False
        if buscado in _FRASES_FIJAS:
            return True
        dichos = list(conversacion.mensajes.filter(status=True, role='ai').order_by('-id')
                      .values_list('contenido', flat=True)[:MENSAJES_IA_PARA_DECIR])
        dichos.append(respuesta_en_curso(self.perfil, conversacion))
        return any(' %s ' % buscado in ' %s ' % normalizar_para_comparar(d) for d in dichos if d)

    def _decir(self, request, conversacion, conf):
        """Audio de una frase: servidor propio (Edge/Piper) o TTS de la credencial de voz."""
        motor, voz, cred = motor_de_voz(conf)
        if motor != MOTOR_CHATBOT or voz == VOZ_NAVEGADOR:
            return JsonResponse({'error': True, 'message': 'La voz de servidor no está activa.'}, status=400)
        if self.servicio_bloqueado(request):
            return JsonResponse({'error': True, 'message': self.mensaje_inactivo}, status=403)
        texto = request.POST.get('texto', '')
        if not self._texto_dicho(conversacion, texto):
            self._registrar_rechazo_voz(request, conversacion, conf, texto, 'no es algo que dijo el asistente')
            return JsonResponse({'error': True, 'message': 'Solo puedo leer lo que el asistente respondió.'},
                                status=400)
        if not self._dentro_del_tope(request, 'voz_decir', MAX_FRASES_VOZ_POR_HORA):
            self._registrar_rechazo_voz(request, conversacion, conf, texto, 'tope de frases por hora')
            return _tope_de_voz()
        nombre_voz = conf.voz_servidor if voz in conf.MODOS_SERVIDOR else conf.voz
        try:
            audio = decir(self.perfil, conversacion, conf, voz, cred, nombre_voz, texto,
                          pantalla=self.pantalla(request))
        except Exception as e:
            _log(self.origen_log, 'La voz de IA no respondió: %s' % e, empresa=request.empresa, nivel='warning',
                 metadatos=self._meta(request, conversacion, conf, frase=texto[:300]))
            return JsonResponse({'error': True, 'message': 'La voz de IA no respondió.'})
        audio['error'] = False
        return JsonResponse(audio)

    def _transcribir(self, request, conversacion, conf):
        """Texto de una frase grabada por el navegador (WAV). El navegador cae a
        Whisper local si esto falla."""
        from ia.voz.transcripcion import AudioInvalido, escucha, transcribir_wav
        if escucha(conf)[1] is None:
            # Escucha gratis elegida: transcribe el navegador; el servidor no cobra nada.
            return JsonResponse({'error': True, 'message': 'Este asistente transcribe en el navegador.'}, status=400)
        if self.servicio_bloqueado(request):
            return JsonResponse({'error': True, 'message': self.mensaje_inactivo}, status=403)
        archivo = request.FILES.get('audio')
        if archivo is None or archivo.size > MAX_BYTES_AUDIO_TRANSCRIPCION:
            return JsonResponse({'error': True, 'message': 'Falta el audio o es demasiado largo.'}, status=400)
        if not self._dentro_del_tope(request, 'voz_transcribir', MAX_TRANSCRIPCIONES_POR_HORA):
            return _tope_de_voz()
        try:
            resultado = transcribir_wav(self.perfil, archivo.read(), conversacion, conf,
                                        pantalla=self.pantalla(request))
        except AudioInvalido as e:
            return JsonResponse({'error': True, 'message': str(e)}, status=400)
        except Exception as e:
            _log(self.origen_log, 'La transcripción en el servidor falló: %s' % e, empresa=request.empresa,
                 nivel='warning', metadatos=self._meta(request, conversacion, conf))
            return JsonResponse({'error': True, 'message': 'No pude transcribir su voz.'}, status=502)
        resultado['error'] = False
        return JsonResponse(resultado)

    def _registrar_rechazo_voz(self, request, conversacion, conf, texto, motivo):
        _log(self.origen_log, 'La voz no leyó la frase (%s).' % motivo, empresa=request.empresa,
             nivel='warning', metadatos=self._meta(request, conversacion, conf, frase=(texto or '')[:300]))

    def _ejecutar_herramienta(self, request, conversacion, conf):
        inicio = time.time()
        nombre = request.POST.get('nombre', '')
        try:
            texto, tarjeta = self.perfil.ejecutar_tool(conversacion, nombre, json_o_vacio(request.POST.get('args')))
        except Exception as e:
            _log(self.origen_log, 'Herramienta %s falló: %s' % (nombre, e), empresa=request.empresa,
                 nivel='error', tb=traceback.format_exc(),
                 metadatos=self._meta(request, conversacion, conf, herramienta=nombre,
                                      ms=int((time.time() - inicio) * 1000)))
            texto, tarjeta = 'No se pudo consultar ese dato. Ofrece el contacto del asesor.', None
        return JsonResponse({'error': False, 'texto': texto, 'tarjeta': tarjeta,
                             'ms': int((time.time() - inicio) * 1000)})

    def _guardar_turno(self, request, conversacion, conf, modo='voz_live_cotizador'):
        from ia.voz.gemini import credencial_de_voz
        from ia.voz.memoria import actualizar_memoria
        from ia.voz.registro import registrar_turno_voz
        config = self.config_tenant(request)
        pantalla = self.pantalla(request)
        mensaje = registrar_turno_voz(
            self.perfil, conversacion, humano=request.POST.get('humano', '')[:1000],
            ia=request.POST.get('ia', ''), modelo=request.POST.get('modelo', ''),
            metricas=json_o_vacio(request.POST.get('metricas')),
            uso=json_o_vacio(request.POST.get('uso')), credencial=credencial_de_voz(conf), modo=modo,
            pantalla=pantalla, turno_id=request.POST.get('turno_id'))
        actualizar_memoria(self.perfil, conversacion, config, pantalla)
        return JsonResponse({'error': False, 'mensaje_id': mensaje.pk if mensaje else None})

    def _guardar_reporte(self, request, conversacion):
        from ia.voz.traza import guardar_reporte_voz
        if not self._dentro_del_tope(request, 'voz_reporte', MAX_FRASES_VOZ_POR_HORA):
            return JsonResponse({'error': True, 'message': 'Demasiados reportes.'}, status=429)
        mensaje = guardar_reporte_voz(self.perfil, conversacion, request.POST)
        return JsonResponse({'error': False, 'mensaje_id': mensaje.pk if mensaje else None})

    def _registrar_error(self, request, conversacion, conf):
        """Fallas técnicas que solo ve el navegador; también antes de abrir la llamada."""
        if not self._dentro_del_tope(request, 'live_error', MAX_ERRORES_SIN_LLAMADA_POR_HORA):
            return JsonResponse({'error': True, 'message': 'Demasiados avisos.'}, status=429)
        llamada = any(self._llamada_abierta(request, conversacion, m) for m in (MOTOR_LIVE, MOTOR_CHATBOT))
        _log(self.origen_log, '%s, conversación %s%s: %s' % (
            self.nombre_chat, conversacion.pk, '' if llamada else ' (antes de abrir la llamada)',
            (request.POST.get('detalle') or '')[:500]),
            empresa=request.empresa, nivel='warning', metadatos=self._meta(request, conversacion, conf, llamada=llamada))
        return JsonResponse({'error': False})

    def accion(self, request, action):
        conversacion, error = self.resolver_conversacion(request)
        if error:
            return error
        if self.conf_prueba:
            conf, mensaje = self.conf_prueba(request, action)
            if conf is None:
                return JsonResponse({'error': True, 'message': mensaje})
        else:
            conf = self.voz_disponible(request)
            if conf is None:
                return JsonResponse({'error': True, 'message': 'La voz no está disponible.'}, status=403)

        if action == 'live_sesion':
            if motor_de_voz(conf)[0] != MOTOR_LIVE:
                return JsonResponse({'error': True, 'message': 'La voz no está disponible.'})
            return self._abrir_llamada(request, conversacion, conf)
        if action == 'voz_sesion':
            return self._abrir_llamada_chatbot(request, conversacion, conf)
        if action == 'live_error':
            return self._registrar_error(request, conversacion, conf)

        if action in ('voz_preguntar', 'voz_decir', 'voz_reporte', 'voz_transcribir'):
            if not self._llamada_abierta(request, conversacion, MOTOR_CHATBOT):
                return JsonResponse({'error': True, 'message': 'No hay una llamada de voz abierta.'}, status=403)
            if action == 'voz_preguntar':
                pregunta = (request.POST.get('mensaje') or '').strip()
                if not pregunta:
                    return JsonResponse({'error': True, 'message': 'No te escuché, ¿me repites?'}, status=400)
                return self.preguntar(request, conversacion, pregunta)
            if action == 'voz_transcribir':
                return self._transcribir(request, conversacion, conf)
            if action == 'voz_reporte':
                return self._guardar_reporte(request, conversacion)
            return self._decir(request, conversacion, conf)

        if action in ('live_tool', 'live_turno'):
            # El turno trae texto y tokens que declara el navegador: solo con Live
            # configurado y una llamada Live abierta desde esta sesión.
            if motor_de_voz(conf)[0] != MOTOR_LIVE or not self._llamada_abierta(request, conversacion, MOTOR_LIVE):
                return JsonResponse({'error': True, 'message': 'No hay una llamada de voz abierta.'}, status=403)
            if not self._dentro_del_tope(request, action, MAX_TURNOS_LIVE_POR_HORA):
                return _tope_de_voz()
            if action == 'live_tool':
                if self.servicio_bloqueado(request):
                    return JsonResponse({'error': True, 'message': self.mensaje_inactivo}, status=429)
                return self._ejecutar_herramienta(request, conversacion, conf)
            return self._guardar_turno(request, conversacion, conf)
        return JsonResponse({'error': True, 'message': 'Acción no válida.'}, status=400)
