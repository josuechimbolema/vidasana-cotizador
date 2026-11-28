# -*- coding: utf-8 -*-
"""Lo que comparten los laboratorios de voz de los agentes: validar la voz que se
elige, listar las voces de un servidor propio y generar muestras para escuchar
antes de guardar. Cada agente tiene su laboratorio; esto no se repite en ellos."""
from ia.voz.constantes import NOMBRES_VOCES


def validar_voz(post, conf):
    """(valores, error). `valores` son los campos de voz del formulario, listos
    para guardar_agente() o para la fila global."""
    from ia.voz.gemini import credencial_de_voz
    from ia.voz.servidores import url_servidor
    modo = post.get('modo') or ''
    if modo not in dict(conf.MODO_CHOICES):
        return None, 'Elige el modo de voz.'
    cred = credencial_de_voz(None, post.get('credencial') or None)
    if modo in conf.MODOS_SERVIDOR and not url_servidor(modo):
        return None, 'Primero registra la URL del servidor de voz en IA Administrador → IA del sistema.'
    if modo == conf.MODO_IA and cred is None:
        return None, 'Con IA de voz hay que elegir una credencial de "Asistente de voz" (se crea en API Keys).'
    voz = post.get('voz') or ''
    if voz not in NOMBRES_VOCES:
        return None, 'Elige una voz de la lista.'
    return {
        'modo': modo, 'credencial': cred.pk if cred else '', 'voz': voz,
        'voz_navegador': (post.get('voz_navegador') or '').strip()[:120],
        'voz_servidor': (post.get('voz_servidor') or '').strip()[:80],
    }, ''


def _entero(valor, defecto, minimo, maximo):
    try:
        return min(maximo, max(minimo, int(valor)))
    except (TypeError, ValueError):
        return defecto


def validar_escucha(post, conf, agente):
    """Cómo escucha al cliente (silencio que cierra el turno, ajustes de Live,
    umbral del micrófono, inactividad) y la apariencia de la ventana, acotados.
    Lo que no viene o no es válido queda como está en `conf`."""
    from decimal import Decimal, InvalidOperation
    from ia.voz.constantes import SENSIBILIDADES_FIN, SENSIBILIDADES_INICIO
    try:
        umbral = Decimal(post.get('umbral_mic') or '0.02').quantize(Decimal('0.001'))
    except InvalidOperation:
        umbral = Decimal('0.020')
    from ia.voz.avatares import valido
    estilo = post.get('estilo_avatar')
    return {
        'activo_cotizador': post.get('activo_cotizador') == 'true',
        'estilo_avatar': estilo if valido(estilo, agente) else conf.estilo_avatar,
        'rotulo_en_vivo': (post.get('rotulo_en_vivo') or '').strip()[:40] or 'EN VIVO',
        'silencio_ms': _entero(post.get('silencio_ms'), 700, 200, 3000),
        'prefijo_ms': _entero(post.get('prefijo_ms'), 200, 0, 1000),
        'sens_inicio': post.get('sens_inicio') if post.get('sens_inicio') in SENSIBILIDADES_INICIO else conf.sens_inicio,
        'sens_fin': post.get('sens_fin') if post.get('sens_fin') in SENSIBILIDADES_FIN else conf.sens_fin,
        'umbral_mic': min(Decimal('0.200'), max(Decimal('0.001'), umbral)),
        'corte_local': post.get('corte_local') == 'true',
        'inactividad_min': _entero(post.get('inactividad_min'), 3, 1, 30),
        'transcripcion': (post.get('transcripcion') if post.get('transcripcion') in dict(conf.TRANSCRIPCION_CHOICES)
                          else conf.transcripcion),
        'idioma_escucha': (post.get('idioma_escucha') if post.get('idioma_escucha') in dict(conf.IDIOMA_ESCUCHA_CHOICES)
                           else conf.idioma_escucha),
    }


def conf_de_prueba(post, conf, agente):
    """(conf, error): la configuración de voz con lo que hay en el formulario del
    laboratorio, sin guardar, para la llamada de prueba."""
    valores, error = validar_voz(post, conf)
    if error:
        return None, error
    valores.update(validar_escucha(post, conf, agente))
    valores['activo_cotizador'] = True
    return conf.con_valores(valores), ''


def voces_servidor(modo):
    """{'voces': [(id, etiqueta)], 'defecto'} o {'message'} si el servidor no responde."""
    from ia.voz.servidores import voces_de_servidor
    try:
        voces, defecto = voces_de_servidor(modo)
    except ValueError as e:
        return {'error': True, 'message': str(e)}
    return {'error': False, 'voces': voces, 'defecto': defecto}


def muestra_servidor(modo, voz, texto):
    from ia.voz.servidores import decir_con_servidor
    try:
        audio = decir_con_servidor(modo, voz, texto)
    except Exception as e:
        return {'error': True, 'message': str(e)}
    return {'error': False, 'mime': audio['mime'], 'audio': audio['audio']}


def muestra_ia(credencial_id, voz, texto):
    from ia.voz.gemini import credencial_de_voz, muestra_voz
    cred = credencial_de_voz(None, credencial_id or None)
    if cred is None:
        return {'error': True, 'message': 'Elige una credencial de voz de IA.'}
    try:
        audio = muestra_voz(cred, voz, texto)
    except ValueError as e:
        return {'error': True, 'message': str(e)}
    return {'error': False, 'mime': audio['mime'], 'audio': audio['audio']}


def credenciales_voz():
    """Credenciales de voz vigentes, marcando cuáles son Live y cuáles TTS, y cuáles
    son de Gemini (su llave también transcribe en Opera/Brave/Firefox)."""
    from ia.constantes.proveedores import PROVEEDOR_GEMINI
    from ia.models import CredencialIA
    from ia.voz.chatbot import es_modelo_live
    lista = list(CredencialIA.objects.filter(status=True, activo=True, uso=CredencialIA.USO_VOZ).order_by('nombre'))
    for c in lista:
        c.es_live = es_modelo_live(c.modelo)
        c.es_gemini = c.proveedor == PROVEEDOR_GEMINI
    return lista


def transcripcion_de_respaldo():
    """Llave con la que transcribe el servidor si la credencial de voz no es de Gemini."""
    from ia.voz.transcripcion import credencial_transcripcion
    return credencial_transcripcion(None)


def _credencial(c, modelo=None):
    """{nombre, modelo} de una CredencialIA para la ventana del lab (o None)."""
    if c is None:
        return None
    return {'nombre': c.nombre, 'modelo': modelo or c.modelo or ''}


def resumen_para_clientes(conf, perfil):
    """Qué voz y qué transcripción usan HOY los clientes (la configuración publicada),
    por partes para la ventana del laboratorio: el lab prueba con el formulario y el
    borrador, y así se ve también lo que está en producción."""
    from ia.voz.chatbot import MOTOR_LIVE, VOZ_NAVEGADOR, motor_de_voz
    from ia.voz.transcripcion import credencial_transcripcion, modelo_transcripcion
    motor, voz, cred = motor_de_voz(conf)
    if motor is None:
        r_voz = {'nombre': 'Sin voz utilizable', 'detalle': 'falta la credencial o la URL del servidor', 'costo': 'error'}
    elif motor == MOTOR_LIVE:
        r_voz = dict(_credencial(cred), detalle='Gemini Live · voz %s' % conf.voz, costo='pago')
    elif voz in conf.MODOS_SERVIDOR:
        r_voz = {'nombre': 'Servidor %s' % voz.title(), 'detalle': conf.voz_servidor or 'voz por defecto', 'costo': 'gratis'}
    elif voz == VOZ_NAVEGADOR:
        r_voz = {'nombre': 'Voz del navegador', 'detalle': conf.voz_navegador or 'la mejor en español del equipo',
                 'costo': 'gratis'}
    else:
        r_voz = dict(_credencial(cred), detalle='voz %s' % conf.voz, costo='pago')
    from ia.voz.transcripcion import escucha, url_whisper
    _, motor_escucha = escucha(conf)
    if motor_escucha == 'gemini':
        r_escucha = dict(_credencial(credencial_transcripcion(conf), modelo_transcripcion(perfil)), costo='pago')
    elif motor_escucha == 'whisper':
        r_escucha = {'nombre': 'Whisper en servidor propio', 'detalle': url_whisper(), 'costo': 'gratis'}
    else:
        r_escucha = {'nombre': 'Whisper dentro del navegador', 'detalle': 'sin API Key', 'costo': 'gratis'}
    return {'voz': r_voz, 'escucha': r_escucha, 'activo': bool(conf.activo_cotizador)}


def datos_motor(config_tenant, conf_publicada, perfil, agente):
    """Todo lo que la ventana "Qué usa la voz" muestra y no sale del formulario:
    la API Key del chatbot del entorno, la llave de respaldo para transcribir, el
    modelo de transcripción del borrador y lo publicado para los clientes."""
    from ia import versiones
    from ia.voz.constantes import MODELO_TRANSCRIPCION
    chat = config_tenant.credencial_efectiva() if config_tenant else None
    try:
        modelo_prueba = (versiones.datos_borrador(agente).get('parametros') or {}).get('modelo_transcripcion')
        version = versiones.numero_activo(agente)
    except Exception:
        modelo_prueba, version = None, None
    return {
        'chatbot': _credencial(chat),
        'respaldo_transcripcion': _credencial(transcripcion_de_respaldo()),
        'modelo_transcripcion': modelo_prueba or MODELO_TRANSCRIPCION,
        'version': version,
        'clientes': resumen_para_clientes(conf_publicada, perfil),
        'whisper_disponible': bool(_url_whisper()),
    }


def _url_whisper():
    from ia.voz.transcripcion import url_whisper
    return url_whisper()


# --- Llamada de prueba de un laboratorio sobre el motor de voz común ------------------
# lab.js (común a los laboratorios) manda sus acciones; aquí se traducen a las de
# `ia/voz/vista.VistaVoz`, la MISMA que atiende a los clientes, con la configuración
# del formulario (guardada o no) en lugar de la publicada.
CAMPOS_PRUEBA = ('modo', 'credencial', 'voz', 'voz_servidor', 'voz_navegador', 'silencio_ms', 'prefijo_ms',
                 'sens_inicio', 'sens_fin', 'umbral_mic', 'corte_local', 'inactividad_min', 'estilo_avatar',
                 'rotulo_en_vivo', 'transcripcion', 'idioma_escucha')
ACCIONES_LAB = {'preguntar': 'voz_preguntar', 'decir': 'voz_decir', 'transcribir': 'voz_transcribir',
                'voz_reporte': 'voz_reporte', 'error_cliente': 'live_error', 'tool': 'live_tool',
                'turno': 'live_turno'}


def es_accion_de_prueba(action):
    return action == 'sesion' or action in ACCIONES_LAB


def accion_de_prueba(request, action, agente, conf_base, crear_vista):
    """Atiende una acción de la llamada de prueba. `conf_base()` es la voz del agente
    (borrador) sobre la que se aplica el formulario; `crear_vista(conf_prueba)` arma
    la `VistaVoz` del agente con ese `conf_prueba`. 'sesion' abre el motor que diga el
    formulario: Gemini Live si la credencial es Live, si no el chatbot."""
    from django.http import JsonResponse
    from ia.voz.chatbot import MOTOR_LIVE, motor_de_voz
    clave = 'lab_voz_%s' % agente
    if action == 'sesion' and not (request.POST.get('handle') or '').strip():
        request.session[clave] = {k: request.POST.get(k, '') for k in CAMPOS_PRUEBA}

    def conf_prueba(req, accion_vista):
        datos = req.session.get(clave)
        if not datos:
            return None, 'Vuelve a abrir la llamada de prueba.'
        return conf_de_prueba(datos, conf_base(), agente)

    if action == 'sesion':
        conf, error = conf_prueba(request, '')
        if conf is None:
            return JsonResponse({'error': True, 'message': error})
        motor = motor_de_voz(conf)[0]
        if motor is None:
            return JsonResponse({'error': True, 'message': 'Con este modo falta la credencial de "Asistente de voz" '
                                 'o la URL del servidor de voz (IA del sistema).'})
        destino = 'live_sesion' if motor == MOTOR_LIVE else 'voz_sesion'
    else:
        destino = ACCIONES_LAB[action]
    respuesta = crear_vista(conf_prueba).accion(request, destino)
    if action == 'sesion' and destino == 'live_sesion' and respuesta.status_code == 200:
        # lab.js elige el motor del navegador con esta marca.
        import json
        datos = json.loads(respuesta.content.decode('utf-8'))
        if not datos.get('error'):
            datos['motor'] = MOTOR_LIVE
            return JsonResponse(datos)
    return respuesta


# --- Lo común a los laboratorios de voz (AM, Advisor, vehículos) ----------------------
GUARDADO_EN_BORRADOR = 'Guardado en el borrador. Publica para que lo vean los clientes.'


def guardar_voz_propia(request, agente):
    """Voz del formulario al BORRADOR del agente, solo lo propio (vacío = usar la
    global): la que leen sus clientes es `ConfiguracionVoz.agentes[agente]`, que se
    escribe al publicar. La voz se reemplaza entera (mezclarla dejaría con su valor
    viejo un campo vuelto a "usar el global")."""
    from django.db import transaction
    from django.http import JsonResponse
    from ia.models import ConfiguracionVoz
    from ia import versiones
    conf = ConfiguracionVoz.get_solo()
    valores, error = validar_voz(request.POST, conf)
    if error:
        return JsonResponse({'error': True, 'message': error})
    valores.update(validar_escucha(request.POST, conf, agente))
    valores['umbral_mic'] = str(valores['umbral_mic'])
    propios = {k: v for k, v in valores.items() if k in conf.CAMPOS_POR_AGENTE and v not in (None, '')}
    with transaction.atomic():
        b = versiones.borrador(agente, request=request)
        datos = dict(b.datos or {})
        datos['voz'] = propios
        b.datos = datos
        b.save(request=request)
    return JsonResponse({'error': False, 'message': GUARDADO_EN_BORRADOR})


def voz_del_borrador(agente, request=None, perfil=None):
    """ConfiguracionVoz en memoria con la voz propia del BORRADOR sobre la global (lo
    que muestra el formulario de un agente con voz propia). Con `perfil`, también lo
    que ese agente no hereda (`PerfilVoz.completar`)."""
    from ia.models import ConfiguracionVoz
    from ia import versiones
    voz = versiones.datos_borrador(agente, request).get('voz')
    voz = voz if isinstance(voz, dict) else {}
    conf = ConfiguracionVoz.get_solo().con_valores(voz)
    conf._agente = agente
    return perfil.completar(conf, voz) if perfil is not None else conf


def despachar(request, agente, conf_base, crear_vista, guardar_voz, frase_lab, frase_ia, otras=None):
    """POST de un laboratorio: versiones (guardar sección, publicar, activar,
    descartar), guardar la voz, la llamada de prueba (la MISMA VistaVoz de los
    clientes con el formulario) y las muestras de voz. `otras` = {action: vista} para
    lo propio del agente (p. ej. la identidad del Advisor). La prueba atiende con el
    BORRADOR y con la API Key del chatbot elegida (vacío = la del entorno)."""
    from django.http import JsonResponse
    from ia.credencial_prueba import fijar_desde_post
    from ia.red.sdk_http import iniciar_presupuesto
    from ia.versiones import usar_borrador
    from ia.versiones_vista import accion
    iniciar_presupuesto(request)
    fijar_desde_post(request)
    usar_borrador(request, agente)
    respuesta = accion(request, agente)
    if respuesta:
        return respuesta
    action = request.POST.get('action', '')
    if otras and action in otras:
        return otras[action](request)
    if action in ('guardar_voz', 'guardar_config'):
        return guardar_voz(request)
    if es_accion_de_prueba(action):
        return accion_de_prueba(request, action, agente, conf_base, crear_vista)
    if action == 'voces_servidor':
        return JsonResponse(voces_servidor(request.POST.get('modo', '')))
    if action == 'probar_servidor':
        return JsonResponse(muestra_servidor(request.POST.get('modo', ''), request.POST.get('voz_servidor', ''),
                                             frase_lab()))
    if action == 'probar_voz':
        return JsonResponse(muestra_ia(request.POST.get('credencial'), request.POST.get('voz', ''), frase_ia()))
    return JsonResponse({'error': True, 'message': 'Acción no válida.'}, status=400)


def cabecera(nombre, rol, url_abrir, texto_abrir, icono, avatar=''):
    """La cabecera de la página (igual en todos los laboratorios). Sin `nombre`,
    el del asistente del entorno; sin `avatar` (imagen), el ícono."""
    return {'nombre': nombre, 'rol': rol, 'url_abrir': url_abrir, 'texto_abrir': texto_abrir,
            'icono': icono, 'avatar': avatar}


def contexto_pagina(request, agente, config_tenant, conf_formulario, conf_publicada, perfil, frase_lab, lab):
    """Lo que toda página de laboratorio muestra: el formulario de voz (borrador),
    credenciales, voces, avatares, qué usa hoy la voz de los clientes y las versiones."""
    from datetime import date
    from core.funciones import addData
    from ia import versiones
    from ia.credencial_prueba import credenciales_chatbot
    from ia.versiones_vista import contexto
    from ia.voz.avatares import para_agente
    from ia.voz.constantes import VOCES_GEMINI
    versiones.asegurar_inicial(agente, request)
    data = {'modulo': 'IA Administrador', 'ruta': request.path, 'fecha': str(date.today())}
    addData(request, data)
    data.update({
        'ia_configurada': bool(config_tenant and config_tenant.credenciales_completas()),
        'nombre_bot': (config_tenant.nombre_bot if config_tenant else '') or 'Asistente',
        'conf': conf_formulario,
        'conf_actualizada': conf_formulario.fecha_modificacion,
        'credenciales_voz': credenciales_voz(),
        'voces': VOCES_GEMINI,
        'credencial_chatbot': str(config_tenant.credencial_efectiva() or '') if config_tenant else '',
        'credenciales_chatbot': credenciales_chatbot(),
        'estilos_avatar': para_agente(agente),
        'frase_muestra': frase_lab,
        # Lo que oyen hoy los clientes (la versión publicada), además de lo que usa la prueba.
        'motor_datos': datos_motor(config_tenant, conf_publicada, perfil, agente),
        'lab': lab,
    })
    if 'cabecera' in lab and not lab['cabecera']['nombre']:
        lab['cabecera']['nombre'] = data['nombre_bot']
    data.update(contexto(agente, request))
    return data
