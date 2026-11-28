# -*- coding: utf-8 -*-
"""Interfaz común de versiones para los laboratorios de los agentes de IA.

Cada laboratorio la conecta en dos puntos:

    from ia import versiones_vista

    # al inicio de su manejo de POST:
    respuesta = versiones_vista.accion(request, 'advisor')
    if respuesta is not None:
        return respuesta

    # en el contexto del GET:
    data.update(versiones_vista.contexto('advisor', request))

y en la plantilla incluye `ia/voz/_lab_versiones.html` (barra), opcionalmente
`ia/voz/_lab_secciones.html` (editor de SECCIONES) y carga
`/static/ia/voz/versiones.js`.
"""
import json
import logging

from django.http import JsonResponse
from django.utils import timezone

from ia import versiones

logger = logging.getLogger(__name__)

ACCIONES = ('version_guardar_seccion', 'version_publicar', 'version_activar',
            'version_descartar', 'version_estado')
_LARGO_TEXTO = 140


def _texto(valor):
    """Valor de un cambio en texto corto para la lista de cambios."""
    if valor is None:
        return ''
    if isinstance(valor, (list, tuple)):
        texto = ' · '.join(str(x) for x in valor)
    elif isinstance(valor, dict):
        texto = json.dumps(valor, ensure_ascii=False, default=str)
    else:
        texto = str(valor)
    texto = ' '.join(texto.split())
    return texto if len(texto) <= _LARGO_TEXTO else texto[:_LARGO_TEXTO - 1] + '…'


def _etiquetas(agente):
    """{seccion: (titulo, {campo: etiqueta})} de las secciones editables."""
    res = {}
    for s in versiones.secciones(agente):
        res[s['clave']] = (s.get('titulo') or s['clave'],
                           {c['clave']: c.get('etiqueta') or c['clave'] for c in s['campos']})
    return res


def _cambios(agente):
    etiquetas = _etiquetas(agente)
    res = []
    for seccion, campo, antes, ahora in versiones.cambios(agente):
        titulo, campos = etiquetas.get(seccion, (seccion.replace('_', ' ').capitalize(), {}))
        res.append({
            'seccion': seccion,
            'seccion_titulo': titulo,
            'campo': campo,
            'etiqueta': campos.get(campo) or campo.replace('_', ' ').capitalize(),
            'antes': _texto(antes),
            'ahora': _texto(ahora),
        })
    return res


def _autor(v):
    u = v.publicada_por
    if u is None:
        return ''
    return (u.get_full_name() or u.get_username() or '').strip()


def _historial(agente, limite=15):
    res = []
    for v in versiones.historial(agente, limite):
        fecha = v.publicada_en
        if fecha is not None and timezone.is_aware(fecha):   # el proyecto corre con USE_TZ apagado
            fecha = timezone.localtime(fecha)
        res.append({
            'numero': v.numero,
            'nota': v.nota or '',
            'publicada_en': fecha.strftime('%d/%m/%Y %H:%M') if fecha else '',
            'por': _autor(v),
            'activa': bool(v.activa),
        })
    return res


def _estado(agente):
    activa = versiones.activa(agente)
    return {
        'activa': activa.numero if activa else None,
        'cambios': _cambios(agente),
        'historial': _historial(agente),
    }


def _error(mensaje):
    return JsonResponse({'error': True, 'message': mensaje})


def accion(request, agente):
    """Atiende las acciones POST de versiones; None si la acción no es de versiones."""
    if request.method != 'POST':
        return None
    action = request.POST.get('action', '')
    if action not in ACCIONES:
        return None
    try:
        if action == 'version_estado':
            datos = _estado(agente)
            datos['error'] = False
            return JsonResponse(datos)

        if action == 'version_guardar_seccion':
            seccion = request.POST.get('seccion', '')
            try:
                valores = json.loads(request.POST.get('valores') or '{}')
            except ValueError:
                return _error('Los valores enviados no son válidos.')
            if not isinstance(valores, dict):
                return _error('Los valores enviados no son válidos.')
            limpio, error = versiones.limpiar(agente, seccion, valores)
            if error:
                return _error(error)
            versiones.guardar_en_borrador(agente, seccion, limpio, request=request)
            n = len(versiones.cambios(agente))
            return JsonResponse({'error': False, 'cambios': n,
                                 'message': 'Guardado en el borrador. Se aplica a los clientes al publicar.'})

        if action == 'version_publicar':
            v = versiones.publicar(agente, request.POST.get('nota', ''), request=request)
            return JsonResponse({'error': False, 'numero': v.numero,
                                 'message': 'Versión %s publicada y activa.' % v.numero})

        if action == 'version_activar':
            try:
                numero = int(request.POST.get('numero', ''))
            except ValueError:
                return _error('Número de versión no válido.')
            v = versiones.activar(agente, numero, request=request)
            return JsonResponse({'error': False, 'numero': v.numero,
                                 'message': 'Versión %s activa.' % v.numero})

        if action == 'version_descartar':
            versiones.descartar_borrador(agente)
            return JsonResponse({'error': False, 'message': 'Borrador descartado.'})
    except ValueError as e:
        return _error(str(e))
    except Exception:
        logger.exception('Versiones de %s: falló la acción %s', agente, action)
        return _error('No se pudo completar la acción. Intenta de nuevo.')
    return None


def _secciones_con_valores(agente, actuales, en_parametros_ia=False):
    """Secciones del editor con sus valores. El laboratorio no muestra las que se
    editan en IA del sistema (`en_parametros_ia`), y esa pantalla solo muestra esas."""
    res = []
    for s in versiones.secciones(agente):
        if bool(s.get('en_parametros_ia')) != en_parametros_ia:
            continue
        valores = actuales.get(s['clave']) or {}
        campos = []
        for c in s['campos']:
            tipo = c.get('tipo', 'texto')
            v = valores.get(c['clave'], c.get('defecto'))
            if tipo == 'lista':
                v = '\n'.join(str(x) for x in (v if isinstance(v, (list, tuple)) else [v] if v not in (None, '') else []))
            elif v is None:
                v = ''
            paso = c.get('paso') or ('1' if tipo == 'numero' else 'any' if tipo == 'decimal' else '')
            campos.append(dict(c, tipo=tipo, valor=v, paso=paso,
                               id='ver-%s-%s-%s' % (agente, s['clave'], c['clave'])))
        res.append({'clave': s['clave'], 'titulo': s.get('titulo') or s['clave'],
                    'ayuda': s.get('ayuda', ''), 'campos': campos})
    return res


def contexto(agente, request=None):
    """{'versiones': {...}} para `_lab_versiones.html` y `_lab_secciones.html`."""
    datos = {'agente': agente, 'activa': None, 'cambios': 0, 'historial': [], 'secciones': [],
             'error': ''}
    try:
        versiones.asegurar_inicial(agente, request)
        activa = versiones.activa(agente)
        datos['activa'] = activa.numero if activa else None
        datos['cambios'] = len(versiones.cambios(agente))
        datos['historial'] = _historial(agente)
        datos['secciones'] = _secciones_con_valores(agente, versiones.datos_borrador(agente, request))
        datos['parametros_en_ia'] = any(s.get('en_parametros_ia') for s in versiones.secciones(agente))
    except Exception:
        logger.exception('Versiones de %s: no se pudo armar el contexto', agente)
        datos['error'] = 'No se pudieron leer las versiones; se muestran los valores de fábrica.'
        try:
            datos['secciones'] = _secciones_con_valores(agente, versiones.defectos(agente))
        except Exception:
            logger.exception('Versiones de %s: sin definición de secciones', agente)
    return {'versiones': datos}


NOMBRES_AGENTES = {'asistencia_medica': 'ALMA (asistencia médica)'}
LABS_AGENTES = {'asistencia_medica': '/ia/admin/laboratorio-voz/'}


def parametros_de_agentes(request=None):
    """Bloques para IA Administrador → IA del sistema: por agente, sus secciones
    `en_parametros_ia` con los valores de la versión ACTIVA (guardar publica)."""
    bloques = []
    for agente in versiones.AGENTES_VERSIONADOS:
        try:
            versiones.asegurar_inicial(agente, request)
            secciones = _secciones_con_valores(agente, versiones.datos_activos(agente), en_parametros_ia=True)
        except Exception:
            logger.exception('IA del sistema: no se pudieron leer los parámetros de %s', agente)
            continue
        if secciones:
            bloques.append({'agente': agente, 'nombre': NOMBRES_AGENTES.get(agente, agente), 'secciones': secciones,
                            'activa': versiones.numero_activo(agente), 'lab': LABS_AGENTES.get(agente, '')})
    return bloques


def guardar_parametros_agente(request):
    """POST de IA del sistema: publica la sección del agente como versión nueva."""
    agente = request.POST.get('agente') or ''
    if agente not in versiones.AGENTES_VERSIONADOS:
        return JsonResponse({'error': True, 'message': 'Agente desconocido.'}, status=400)
    try:
        valores = json.loads(request.POST.get('valores') or '{}')
    except ValueError:
        return JsonResponse({'error': True, 'message': 'Datos no válidos.'}, status=400)
    seccion = request.POST.get('seccion') or ''
    if not any(s['clave'] == seccion and s.get('en_parametros_ia') for s in versiones.secciones(agente)):
        return JsonResponse({'error': True, 'message': 'Esa sección no se edita aquí.'}, status=400)
    v, error = versiones.publicar_seccion(agente, seccion, valores, nota='IA del sistema', request=request)
    if error:
        return JsonResponse({'error': True, 'message': error})
    return JsonResponse({'error': False, 'message': 'Publicado como versión %s del agente.' % v.numero})
