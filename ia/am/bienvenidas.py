# -*- coding: utf-8 -*-
"""Saludo de ALMA según la pantalla del cotizador donde se abre el chat.

Cada pantalla tiene un objetivo distinto y el saludo lo dice con los datos
reales de la cotización:

- Cotizar ........ guía para llenar el formulario (sin cotización todavía).
- Volver a cotizar  sus datos ya precargados: ajustar grupo, edades o lo que busca.
- Planes ......... lo que la agencia tiene para su grupo: cuántos planes, de qué
                   aseguradoras y desde cuánto, para compararlos.
- Enviada ........ el producto que ya eligió (o los que envió) y cómo emitirlo.
- Emitir ......... el plan que está emitiendo, qué pide cada paso y qué pasa
                   después: la solicitud va a la aseguradora y su asesor la sigue.

Nunca lanza: si algo falla, `bienvenida()` devuelve el saludo fijo de la pantalla.
"""
from ia.am.pantallas import (
    COTIZAR, EMISION, ENVIADA, PANTALLAS, PLANES, RECOTIZAR, datos_token_cotizar, plan_de_emision,
)


def _dinero(valor):
    from cotizador_am.funciones_presentacion import dinero
    return dinero(valor or 0)


def _total_grupo(cotizacion, cp):
    """Lo que paga el grupo por ese producto: el total si todos lo eligieron, si no la prima."""
    if cotizacion.plan_grupo_comun() is not None:
        return cotizacion.total_mensual_seleccionado
    return cp.prima_mensual


def _hola(nombre):
    return '¡Hola%s! 👋' % ((' ' + nombre) if nombre else '')


def _primer_nombre_cotizacion(cotizacion):
    titular = cotizacion.titular if cotizacion is not None else None
    nombres = (getattr(titular, 'nombres', '') or '').strip()
    return nombres.split()[0].title() if nombres else ''


def _producto(cp):
    aseguradora = cp.aseguradora.nombre if cp.aseguradora else ''
    plan = cp.plan.nombre if cp.plan else ''
    return ' — '.join(p for p in (aseguradora, plan) if p) or 'su plan'


def _empresa(request):
    from ia.asesor import datos_asesor
    return datos_asesor(getattr(request, 'empresa', None))['empresa']


def _planes_unicos(cotizacion, solo_seleccionados=False):
    qs = cotizacion.planes_cotizados.filter(status=True).select_related('aseguradora', 'plan')
    if solo_seleccionados:
        qs = qs.filter(seleccionado=True)
    vistos, planes = set(), []
    for cp in qs.order_by('prima_mensual', 'pk'):
        clave = (cp.plan_id, cp.aseguradora_id)
        if clave not in vistos:
            vistos.add(clave)
            planes.append(cp)
    return planes


def _cotizar(request):
    datos = datos_token_cotizar(request)
    if datos.get('pantalla') != RECOTIZAR:
        return PANTALLAS[COTIZAR]['bienvenida']
    return ('%s Volvió para ajustar su cotización y ya dejé sus datos cargados en el formulario. '
            'Puede cambiar edades, agregar o quitar personas de su grupo o el tipo de plan que busca, y '
            'tocar **Cotizar** para ver planes nuevos. ¿Le explico algo antes? 🩺' % _hola(datos.get('nombre') or ''))


def _para_quien(cotizacion):
    n = cotizacion.asegurados.filter(status=True).count()
    if cotizacion.tipo_grupo == 'TITULAR_MAS_UNO':
        return 'para usted y su acompañante'
    if cotizacion.tipo_grupo == 'FAMILIA':
        return 'para su familia de %s' % n if n > 1 else 'para su familia'
    return 'para usted'


def _planes(request, cotizacion):
    planes = _planes_unicos(cotizacion)
    if not planes:
        return None
    aseguradoras = []
    for cp in planes:
        if cp.aseguradora and cp.aseguradora.nombre not in aseguradoras:
            aseguradoras.append(cp.aseguradora.nombre)
    n = len(planes)
    return ('%s Esto es lo que **%s** tiene %s: **%s plan%s** de %s, desde **%s al mes**. '
            'Le comparo coberturas, deducible, plan dental y precio para que elija el que mejor le '
            'acomode. Toque un plan abajo o pregúnteme lo que quiera. 🩺' % (
                _hola(_primer_nombre_cotizacion(cotizacion)), _empresa(request), _para_quien(cotizacion), n,
                '' if n == 1 else 'es', ', '.join(aseguradoras) or 'nuestras aseguradoras',
                _dinero(cotizacion.total_mensual_min)))


def _enviada(request, cotizacion):
    hola = _hola(_primer_nombre_cotizacion(cotizacion))
    elegidos = _planes_unicos(cotizacion, solo_seleccionados=True) or _planes_unicos(cotizacion)
    if not elegidos:
        return None
    if len(elegidos) == 1:
        cp = elegidos[0]
        que = 'eligió **%s** (%s al mes)' % (_producto(cp), _dinero(_total_grupo(cotizacion, cp)))
        sobre = 'sus coberturas, deducible, plan dental y tiempos de espera'
    else:
        que = 'tiene **%s planes**: %s' % (len(elegidos), ', '.join(_producto(cp) for cp in elegidos))
        sobre = 'las coberturas, deducible, plan dental y tiempos de espera de cada uno'
    from cotizador_am.funciones_cotizador_am import motivo_no_emitible
    emitir = ''
    if motivo_no_emitible(cotizacion):
        emitir = '. Para emitir, todo el grupo necesita el mismo plan: su asesor le ayuda a elegirlo'
    elif any(cp.aseguradora and cp.aseguradora.modo_cotizacion == 'API' for cp in elegidos):
        emitir = ' y cómo emitirlo en línea desde esta misma página con el botón **Emitir**'
    numero = (' Nº %s' % cotizacion.numero_cotizacion) if cotizacion.numero_cotizacion else ''
    return ('%s Su cotización%s está lista: %s. Le explico %s%s. ¿Qué quiere saber? 🩺' % (
        hola, numero, que, sobre, emitir))


def _emision(request, cotizacion):
    cp = plan_de_emision(request, cotizacion)
    if cp is None:
        return None
    hola = _hola(_primer_nombre_cotizacion(cotizacion))
    aseguradora = cp.aseguradora.nombre if cp.aseguradora else 'la aseguradora'
    ya = cotizacion.emision_vigente()
    if ya:
        poliza = (' con la póliza Nº **%s**' % ya.policy_number) if ya.policy_number else ''
        return ('%s Su plan **%s** ya fue emitido%s. Guarde ese número: con él su asesor de %s le da '
                'seguimiento, y el contrato y las condiciones le llegan al correo. ¿Tiene alguna duda de su '
                'plan? 🩺' % (hola, _producto(cp), poliza, _empresa(request)))
    return ('%s ¡Ya casi es suyo! Está emitiendo **%s** (%s al mes). Le acompaño paso a paso: '
            'contratante, persona asegurada, dependientes, forma de pago, reembolso y aceptaciones. '
            'Al tocar **Emitir** enviamos su solicitud a %s y su asesor de %s la acompaña hasta hacerla '
            'realidad; el contrato y las condiciones le llegan al correo. ¿En qué paso le ayudo? 🩺' % (
                hola, _producto(cp), _dinero(_total_grupo(cotizacion, cp)), aseguradora, _empresa(request)))


_POR_PANTALLA = {PLANES: _planes, ENVIADA: _enviada, EMISION: _emision}


def bienvenida(request, pantalla, cotizacion, nombre_bot=''):
    """Saludo de la pantalla con los datos de la cotización ('' si no aplica).

    Lo firma el asistente con SU nombre: es la primera vez que el cliente lo lee y
    presentarse es parte del saludo."""
    try:
        if pantalla in (COTIZAR, RECOTIZAR):
            texto = _cotizar(request)
        elif pantalla in _POR_PANTALLA and cotizacion is not None:
            texto = _POR_PANTALLA[pantalla](request, cotizacion)
        else:
            texto = ''
    except Exception:
        texto = ''
    if not texto:
        texto = PANTALLAS[pantalla]['bienvenida'] if pantalla else ''
    return _presentado(texto, nombre_bot)


def _presentado(texto, nombre_bot):
    """`{bot}` → nombre del asistente; si el saludo no lo nombra, lo presenta."""
    if not texto:
        return ''
    bot = nombre_bot or 'ALMA'
    if '{bot}' in texto:
        return texto.replace('{bot}', bot)
    return texto.replace('👋 ', '👋 Soy %s. ' % bot, 1) if '👋 ' in texto else texto
