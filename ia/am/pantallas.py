# -*- coding: utf-8 -*-
"""Pantallas del cotizador de asistencia médica donde aparece ALMA.

Un solo lugar con lo que cambia por pantalla: los textos del widget, el rol que se
le indica al modelo (va en el cierre del prompt, la parte volátil) y cómo se guarda
la conversación (`etapa` y `origen` de `ConversacionIA`). Las vistas solo llaman a
`contexto_widget_am` y la plantilla del widget se incluye igual en todas.

Cotizar y Volver a cotizar no tienen cotización: la página firma un token propio
(`token_cotizar`) y sin él el endpoint público no gasta el LLM. Emitir sigue el hilo
de la cotización enviada; el plan que se está emitiendo llega en `cp` y se valida
contra la cotización del token.

El saludo con datos de la cotización está en `ia/am/bienvenidas.py`; los `temas`
son las preguntas que sugiere la voz en cada pantalla.
"""
from django.core import signing

COTIZAR, RECOTIZAR, PLANES, ENVIADA, EMISION = 'cotizar', 'recotizar', 'planes', 'enviada', 'emision'

PANTALLAS = {
    COTIZAR: {
        'titulo': '{bot} le ayuda a cotizar',
        'subtitulo': 'Qué datos pedimos, su grupo y los términos del seguro',
        'tooltip': 'Hola, soy {bot} 👋 ¿Tiene dudas para cotizar su seguro de salud?',
        'placeholder': 'Pregúntele a {bot} cómo cotizar o qué significa algo...',
        'bienvenida': ('¡Hola! 👋 Soy {bot}, su acompañante de salud. Le acompaño mientras cotiza: le '
                       'explico qué datos pedimos, cómo armar su grupo y qué significan términos como '
                       'deducible o carencia. ¿Qué le gustaría saber? 🩺'),
        'rol': (
            'PANTALLA ACTUAL: FORMULARIO PARA COTIZAR. El cliente todavía NO tiene cotización: está '
            'llenando el formulario. Cuando las reglas hablan de "su cotización", aquí significa la que '
            'está por hacer. Tu papel es guiarlo:\n'
            '- Qué pide el formulario: cédula, nombres y apellidos, fecha de nacimiento, sexo, teléfono y '
            'correo; el tipo de grupo (Individual, Titular + 1 o Familia, con la edad y el sexo de cada '
            'dependiente) y qué busca (ver todos los planes, económico, equilibrio o alta protección).\n'
            '- Explicar con palabras simples los términos del seguro de salud (deducible, copago, carencia, '
            'preexistencia, cobertura ambulatoria y hospitalaria) y lo que el CONOCIMIENTO diga de los '
            'planes disponibles.\n'
            '- NO des precios ni primas: dependen de las edades del grupo y aparecen al tocar Cotizar. '
            'Invítalo a completar el formulario para verlos.\n'
            '- No le pidas que escriba sus datos personales en el chat: van en el formulario.'),
        'temas': ['¿Qué datos pide el formulario?', '¿Se puede incluir a la familia?',
                  '¿Qué es el deducible?', '¿Qué es una carencia?', '¿Qué pasa con mis preexistencias?'],
        'voz_intro': 'Le acompaño mientras cotiza su seguro de salud',
    },
    RECOTIZAR: {
        'titulo': 'Ajuste su cotización',
        'subtitulo': 'Sus datos ya están cargados: cambie lo que necesite',
        'tooltip': 'Soy {bot} 👋 ¿Quiere cambiar su grupo o las edades?',
        'placeholder': 'Pregúntele a {bot} cómo ajustar su cotización...',
        'bienvenida': ('¡Hola! 👋 Volvió para ajustar su cotización y ya dejé sus datos cargados en el '
                       'formulario. Cambie lo que necesite y toque Cotizar para ver planes nuevos. 🩺'),
        'rol': (
            'PANTALLA ACTUAL: VOLVER A COTIZAR. El cliente ya cotizó antes y regresó al formulario con sus '
            'datos precargados para ajustar la cotización. Todavía NO hay cotización nueva. Tu papel es '
            'guiarlo a cambiar lo que necesite: agregar o quitar personas del grupo (Titular + 1 o Familia, '
            'con edad y sexo de cada dependiente), corregir edades, cambiar lo que busca (todos los planes, '
            'económico, equilibrio o alta protección) y tocar Cotizar para ver los planes nuevos.\n'
            '- NO des precios: cambian con las edades y el grupo; aparecen al tocar Cotizar.\n'
            '- No le pidas que escriba sus datos personales en el chat: van en el formulario.'),
        'temas': ['¿Cómo agrego o quito a alguien?', '¿Cambia el precio si cambio las edades?',
                  '¿Qué opción elijo en el tipo de plan?', '¿Qué es el deducible?', '¿Qué es una carencia?'],
        'voz_intro': 'Le ayudo a ajustar su cotización, sus datos ya están cargados',
    },
    PLANES: {
        'titulo': '{bot}, su asesora de planes',
        'subtitulo': 'Compara coberturas, plan dental y precios',
        'tooltip': 'Soy {bot} 👋 ¿Le ayudo a comparar sus planes de salud?',
        'placeholder': 'Pregúntele a {bot} sobre sus planes...',
        'bienvenida': '',
        'rol': (
            'PANTALLA ACTUAL: PLANES DISPONIBLES. El cliente está viendo los planes que salieron para su '
            'grupo. Tu papel es ayudarlo a compararlos (precio, deducible, coberturas, plan dental) para que '
            'elija él; la decisión es siempre suya. Habla de TODO lo que la agencia tiene para él: los '
            'distintos planes y aseguradoras de la lista, no de uno solo. Todavía no eligió ninguno: no '
            'des por hecho que ya se decidió.'),
        'temas': ['¿Qué diferencia hay entre los planes?', '¿Cuál tiene deducible?',
                  '¿Qué incluye el plan dental?', '¿Por qué uno cuesta más que otro?',
                  '¿Cubren maternidad?'],
        'voz_intro': 'Le ayudo a comparar los planes que tenemos para usted',
    },
    ENVIADA: {
        'titulo': '{bot}, su cotización',
        'subtitulo': 'Su plan, sus coberturas y cómo seguir',
        'tooltip': 'Soy {bot} 👋 ¿Tiene dudas con su cotización?',
        'placeholder': 'Pregúntele a {bot} sobre su cotización...',
        'bienvenida': '',
        'rol': (
            'PANTALLA ACTUAL: COTIZACIÓN ENVIADA. El cliente ya tiene su cotización y puede haber elegido '
            'plan. Tu papel es hablarle del PRODUCTO QUE YA ELIGIÓ (los planes de su cotización; si marcó '
            'uno, ese primero): coberturas, condiciones, deducible, tiempos de espera y plan dental, y cómo '
            'seguir: emitir en línea con el botón Emitir de esta página o hablar con su asesor. No vuelvas '
            'a comparar con planes que no están en su cotización.'),
        'temas': ['¿Qué cubre mi plan?', '¿Tiene deducible?', '¿Cuánto tengo que esperar para usarlo?',
                  '¿Cómo lo emito?', '¿Qué incluye el plan dental?'],
        'voz_intro': 'Le cuento todo del plan que eligió',
    },
    EMISION: {
        'titulo': '{bot} le ayuda a emitir',
        'subtitulo': 'Qué pide cada paso y dudas de su plan',
        'tooltip': 'Soy {bot} 👋 ¿Tiene dudas para emitir su plan?',
        'placeholder': 'Pregúntele a {bot} sobre la emisión o su plan...',
        'bienvenida': ('¡Hola! 👋 Soy {bot} y le acompaño mientras emite su plan: le explico qué pide '
                       'cada paso (contratante, persona asegurada, dependientes, forma de pago, reembolso y '
                       'aceptaciones) y resuelvo sus dudas del plan. ¿En qué le ayudo? 🩺'),
        'rol': (
            'PANTALLA ACTUAL: EMISIÓN EN LÍNEA. El cliente está llenando el formulario para emitir el plan '
            'que eligió. Tu papel es explicarle qué pide cada paso (Contratante, Persona asegurada, '
            'Dependientes si los hay, Forma de pago, Datos de reembolso y Aceptaciones; el plan elegido ya '
            'está resumido arriba) y resolver dudas '
            'de su plan. No le pidas que escriba sus datos personales en el chat: van en el formulario. Si '
            'algo del proceso no está en el CONTEXTO, dilo y ofrece el contacto del asesor.\n'
            '- QUÉ PASA DESPUÉS DE EMITIR (dilo con entusiasmo cuando pregunte o cuando dude en dar el paso): '
            'al tocar Emitir enviamos su solicitud a la aseguradora y su asesor la acompaña hasta hacerla '
            'realidad; si la aseguradora la acepta, en pantalla ve su número de póliza y el contrato y las '
            'condiciones le llegan al correo. Si la emisión en línea falla, su asesor la completa por él.\n'
            '- Las aceptaciones son dos casillas: términos y condiciones, y períodos de carencia (tiempos de '
            'espera). Explica qué significa cada una con lo que diga el CONTEXTO; si no trae el texto de los '
            'términos, dilo y ofrece que el asesor se los envíe.\n'
            '- Una preexistencia se DECLARA en el paso de la persona asegurada (o del dependiente): si no se '
            'declara, no queda cubierta.'),
        'temas': ['¿Qué pide cada paso?', '¿Qué pasa después de emitir?', '¿Cómo declaro una preexistencia?',
                  '¿Qué formas de pago hay?', '¿Para qué son los datos de reembolso?',
                  '¿Qué acepto en términos y carencias?'],
        'voz_intro': 'Le acompaño a emitir su plan, paso a paso',
    },
}

ETAPA_DE_PANTALLA = {COTIZAR: 'inicio', RECOTIZAR: 'inicio', PLANES: 'planes', ENVIADA: 'enviada',
                     EMISION: 'enviada'}
ORIGEN_DE_PANTALLA = {COTIZAR: 'paso1', RECOTIZAR: 'paso1', PLANES: 'planes', ENVIADA: 'cotizacion',
                      EMISION: 'plan_elegido'}
PANTALLA_DE_ORIGEN = {'paso1': COTIZAR, 'planes': PLANES, 'cotizacion': ENVIADA, 'plan_elegido': EMISION}
SIN_COTIZACION = (COTIZAR, RECOTIZAR)


def pantalla_de(request):
    """Pantalla del turno o None si no viene de una (p. ej. el laboratorio de voz).

    El widget manda `pantalla`; un JS viejo en caché solo manda `origen`, y de ahí
    se deduce."""
    if request is None:
        return None
    post = getattr(request, 'POST', {})
    valor = post.get('pantalla')
    if valor in PANTALLAS:
        return valor
    return PANTALLA_DE_ORIGEN.get(post.get('origen') or '')


def textos_de(pantalla, nombre_bot):
    """Textos del widget de la pantalla con el nombre del asistente puesto."""
    return {k: (v.replace('{bot}', nombre_bot) if isinstance(v, str) else v)
            for k, v in PANTALLAS[pantalla].items() if k != 'rol'}


def enlace_para_cotizar(request):
    """Enlace para que el cliente cotice de nuevo él mismo. En Planes lleva sus datos
    precargados: el token de esa página es el mismo de su botón "Volver a cotizar"
    (`/cotizar/?reusar=<token>`)."""
    from urllib.parse import quote
    if request is None or not hasattr(request, 'get_host'):
        return ''
    base = '%s://%s/cotizar/' % (request.scheme, request.get_host())
    token = request.POST.get('token') or ''
    if pantalla_de(request) == PLANES and token:
        return base + '?reusar=' + quote(token, safe='')
    return base


def plan_de_emision(request, cotizacion):
    """CotizacionPlanAM que el cliente está emitiendo: llega en `cp` y tiene que ser
    de la cotización del token (que ya validó la vista)."""
    if request is None or cotizacion is None or pantalla_de(request) != EMISION:
        return None
    try:
        cp_pk = int(getattr(request, 'POST', {}).get('cp') or 0)
    except (TypeError, ValueError):
        return None
    if not cp_pk:
        return None
    return (cotizacion.planes_cotizados.filter(pk=cp_pk, status=True)
            .select_related('aseguradora', 'plan').first())


def rol_de(request, cotizacion=None):
    pantalla = pantalla_de(request)
    if not pantalla:
        return ''
    rol = PANTALLAS[pantalla]['rol']
    cp = plan_de_emision(request, cotizacion)
    if cp is not None:
        rol += '\nPLAN QUE ESTÁ EMITIENDO: %s — %s.' % (
            cp.aseguradora.nombre if cp.aseguradora else '', cp.plan.nombre if cp.plan else '')
    return rol


SAL_TOKEN_COTIZAR = 'ia.am.widget.cotizar'
HORAS_TOKEN_COTIZAR = 12


def token_cotizar(request, pantalla=COTIZAR, nombre=''):
    """Token firmado de Cotizar / Volver a cotizar: vale `HORAS_TOKEN_COTIZAR` y solo
    en esta empresa. Lleva el primer nombre precargado para el saludo."""
    datos = {'pantalla': pantalla, 'empresa': getattr(getattr(request, 'empresa', None), 'pk', None)}
    if nombre:
        datos['nombre'] = nombre
    return signing.dumps(datos, salt=SAL_TOKEN_COTIZAR)


def datos_token_cotizar(request, token=None):
    """Datos del token de Cotizar si es válido para esta empresa y la pantalla del
    turno; {} si no."""
    if token is None:
        token = getattr(request, 'POST', {}).get('token')
    try:
        datos = signing.loads(token or '', salt=SAL_TOKEN_COTIZAR, max_age=HORAS_TOKEN_COTIZAR * 3600)
    except signing.BadSignature:
        return {}
    empresa_pk = getattr(getattr(request, 'empresa', None), 'pk', None)
    if not isinstance(datos, dict) or datos.get('empresa') != empresa_pk:
        return {}
    if datos.get('pantalla') not in SIN_COTIZACION or datos.get('pantalla') != pantalla_de(request):
        return {}
    return datos


def contexto_widget_am(request, token, pantalla, nombre=''):
    """Contexto que la vista agrega para incluir el widget: vacío si la empresa no
    tiene el asistente activo. En Cotizar / Volver a cotizar el token lo firma aquí."""
    from ia.am.prompts import BOT_NOMBRE_DEFAULT
    from ia.disponibilidad import ia_activa
    if not ia_activa(request):
        return {}
    if pantalla in SIN_COTIZACION:
        token = token_cotizar(request, pantalla, nombre)
    from ia.models import ConfiguracionIAEmpresa
    config = ConfiguracionIAEmpresa.objects.filter(empresa=request.empresa, status=True).first()
    bot = (config.nombre_bot if config else '') or BOT_NOMBRE_DEFAULT
    return {'ia_am_activa': True, 'ia_am_token': token or '', 'ia_am_pantalla': pantalla,
            'ia_am_etapa': ETAPA_DE_PANTALLA[pantalla], 'ia_am_origen': ORIGEN_DE_PANTALLA[pantalla],
            'ia_am_bot': bot, 'ia_am_textos': textos_de(pantalla, bot)}
