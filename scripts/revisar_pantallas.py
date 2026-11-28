"""Recorre todas las pantallas y reporta las que fallan, en vivo contra la base real.

No es un reemplazo de los tests: esos corren sobre una base vacia. Esto entra a cada
pantalla con los DATOS QUE HAY, que es donde salieron casi todos los errores del port
(variables que la vista no manda, campos que el modelo no tiene, plantillas ausentes).

Detecta tambien los 200 enganosos: la vista atrapa la excepcion, deja un `messages.error`
y redirige. Eso se ve como exito y no lo es.

Uso:
    python scripts/revisar_pantallas.py            solo el resumen
    python scripts/revisar_pantallas.py --detalle  ademas, el traceback de cada fallo
"""
import argparse
import re
import logging
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')

import django
django.setup()

logging.disable(logging.CRITICAL)

from django.contrib.messages import get_messages
from django.test import Client

from autenticacion.models import Usuario
from cotizador_am.models import (AseguradoraAM, CotizacionAM, CotizacionPlanAM, PlanAM)
from ia.models import RagAseguradora
from cotizador_am.funciones_publicas import get_encrypt
from seguridad.models import Modulo


def _rutas_admin():
    rutas = ['/panel/', '/perfilpanel/']
    rutas += list(Modulo.objects.filter(status=True).values_list('url', flat=True))

    aseguradora = AseguradoraAM.objects.first()
    if aseguradora:
        for recurso in ('aseguradoras', 'planes', 'coberturas', 'tarifas',
                        'planes_dentales', 'reglas'):
            rutas.append('/cotimedica/admin/catalogo/?recurso={}&pk_padre={}'.format(
                recurso, aseguradora.pk))
        rutas.append('/cotimedica/admin/catalogo/?recurso=aseguradoras&action=ficha&id={}'.format(
            aseguradora.pk))

    cotizacion = CotizacionAM.todos.order_by('-pk').first()
    if cotizacion:
        rutas.append('/cotimedica/admin/cotizaciones/?action=detalle&id={}'.format(cotizacion.pk))

    rag = RagAseguradora.objects.filter(status=True).order_by('pk').first()
    if rag:
        # Las acciones del RAG viven en AJAX: sin esto un 500 aqui pasa inadvertido.
        for accion in ('info_construir', 'ver_contenido', 'documentos', 'change'):
            rutas.append('/ia/admin/rags/?action={}&id={}'.format(accion, rag.pk))

    rutas += [
        '/autenticacion/usuario/?action=carga_masiva',
        '/autenticacion/personas/?action=carga_masiva',
        '/seguridad/configuracion/',
        '/seguridad/tenants/?action=add',
        '/ia/admin/rags/?action=add',
        '/ia/admin/credenciales/?action=add',
        '/ia/admin/configuracion/?action=add',
    ]
    return rutas


def _rutas_publicas():
    rutas = ['/', '/acercade/', '/terminosycondiciones/', '/login/',
             '/restorepass/', '/restoreusername/', '/cotizar/']
    cotizacion = CotizacionAM.todos.order_by('-pk').first()
    if cotizacion:
        ok, token = get_encrypt({'pk': cotizacion.pk})
        if ok:
            rutas.append('/cotizar/cotienviada/?id=' + token)
            # Emitir con un plan REAL: con `cp=0` la vista corta antes de
            # precargar al contratante y un fallo ahi pasaba inadvertido.
            plan_cotizado = CotizacionPlanAM.objects.filter(
                cotizacion=cotizacion).order_by('pk').first()
            if plan_cotizado:
                rutas.append('/cotizar/emitir/?id={}&cp={}'.format(token, plan_cotizado.pk))
    # Enlaces invalidos: la pantalla debe explicarlo, no reventar.
    rutas += ['/cotizar/planes/?id=basura', '/cotizar/cotienviada/?id=basura',
              '/cotizar/emitir/?id=basura&cp=0']
    return rutas


def _enlaces_rotos(html):
    """Rutas internas de la pagina que no resuelven a ninguna vista.

    Los estaticos y los medios no pasan por el URLconf, asi que se saltan.
    """
    from django.urls import Resolver404, resolve
    rotos = []
    for href in sorted(set(re.findall(r'href="(/[^"#?]*)', html))):
        if href.startswith(('/static/', '/media/')):
            continue
        candidatos = [href] if href.endswith('/') else [href, href + '/']
        # APPEND_SLASH: el navegador llega igual a /admin aunque la ruta sea /admin/.
        if not any(_resuelve(resolve, Resolver404, c) for c in candidatos):
            rotos.append(href)
    return rotos


def _resuelve(resolve, Resolver404, ruta):
    try:
        resolve(ruta)
        return True
    except Resolver404:
        return False
    except Exception:
        return True


def _revisar(cliente, rutas, etiqueta, detalle=False):
    fallas = []
    for ruta in rutas:
        try:
            respuesta = cliente.get(ruta, follow=True)
        except Exception as ex:
            fallas.append((ruta, '{}: {}'.format(type(ex).__name__, str(ex)[:110]),
                           traceback.format_exc()))
            continue

        if respuesta.status_code != 200:
            fallas.append((ruta, 'HTTP {}'.format(respuesta.status_code), ''))
            continue

        # 200 enganoso: la vista atrapo el error y redirigio con un mensaje.
        errores = [str(m.message) for m in get_messages(respuesta.wsgi_request)
                   if 'rror' in str(m.message)]
        if errores:
            fallas.append((ruta, 'mensaje de error: ' + errores[0][:110], ''))
            continue

        if 'text/html' in respuesta.get('Content-Type', ''):
            rotos = _enlaces_rotos(respuesta.content.decode('utf-8', 'replace'))
            if rotos:
                fallas.append((ruta, 'enlace(s) a ninguna vista: ' + ', '.join(rotos[:3]), ''))

    print('\n== {} =={}'.format(etiqueta, '' if fallas else '  todo OK'))
    print('   revisadas: {} | con problema: {}'.format(len(rutas), len(fallas)))
    for ruta, motivo, tb in fallas:
        print('   FALLA {:<58} {}'.format(ruta[:58], motivo))
        if detalle and tb:
            for linea in tb.strip().split('\n')[-6:]:
                print('         ' + linea[:130])
    return fallas


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--detalle', action='store_true')
    args = ap.parse_args()

    admin = Usuario.objects.filter(is_superuser=True, is_active=True).first()
    if admin is None:
        raise SystemExit('no hay superusuario activo para revisar el panel')

    con_sesion = Client(raise_request_exception=False)
    con_sesion.force_login(admin)
    sin_sesion = Client(raise_request_exception=False)

    fallas = _revisar(con_sesion, _rutas_admin(), 'PANEL (con sesion)', args.detalle)
    fallas += _revisar(sin_sesion, _rutas_publicas(), 'PUBLICO (sin sesion)', args.detalle)

    print('\n== TOTAL ==')
    print('   {} problema(s)'.format(len(fallas)))
    return 1 if fallas else 0


if __name__ == '__main__':
    sys.exit(main())
