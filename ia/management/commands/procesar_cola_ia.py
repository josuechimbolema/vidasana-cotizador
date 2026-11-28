# -*- coding: utf-8 -*-
"""Worker persistente con proceso aislado, heartbeat y límite duro por trabajo."""
import multiprocessing
import time
from django.core.management.base import BaseCommand
from django.db import connections
from ia.operacion.cola import reclamar, renovar, terminar, ejecutar


def ejecutar_hijo(trabajo_pk, salida):
    """En Windows el hijo arranca con `spawn`: sin Django inicializado y sin poder
    deserializar un modelo. Por eso recibe solo el pk y se inicializa acá."""
    import django
    from django.apps import apps
    if not apps.ready:
        django.setup()
    connections.close_all()
    try:
        from ia.models import TrabajoIA
        salida.send({'resultado': ejecutar(TrabajoIA.objects.get(pk=trabajo_pk))})
    except Exception as ex:
        from ia.motor.sanitizar import sin_secretos
        salida.send({'error': sin_secretos('%s: %s' % (type(ex).__name__, ex))[:2000]})
    finally:
        connections.close_all()
        salida.close()


class Command(BaseCommand):
    help = 'Procesa RAGs, resúmenes y aprendizaje del asistente IA fuera de los requests.'

    def add_arguments(self, parser):
        parser.add_argument('--una-vez', action='store_true')
        parser.add_argument('--espera', type=float, default=2)
        parser.add_argument('--identificador', default='', help='Identidad estable para supervisión (instancia systemd).')

    def handle(self, *args, **opciones):
        from ia.operacion.operacion import registrar_latido
        ultimo_latido = 0
        def latido(trabajo_id=None, forzar=False):
            nonlocal ultimo_latido
            ahora = time.monotonic()
            if forzar or ahora-ultimo_latido >= 15:
                registrar_latido(opciones['identificador'], trabajo_id)
                ultimo_latido = ahora
        while True:
            latido()
            trabajo = reclamar()
            if trabajo:
                latido(trabajo.pk, forzar=True)
                connections.close_all()
                padre, hijo = multiprocessing.Pipe(duplex=False)
                proceso = multiprocessing.Process(target=ejecutar_hijo, args=(trabajo.pk, hijo))
                proceso.start()
                hijo.close()
                limite = 120 if trabajo.tipo == 'resumen' else 900
                inicio = time.monotonic()
                recibido = None
                try:
                    while proceso.is_alive() and time.monotonic() - inicio < limite:
                        latido(trabajo.pk)
                        if padre.poll(2):
                            recibido = padre.recv()
                            break
                        if not renovar(trabajo):
                            break
                    if recibido is None and padre.poll():
                        recibido = padre.recv()
                except EOFError:
                    pass
                finally:
                    proceso.join(timeout=2)
                    if proceso.is_alive():
                        proceso.terminate()
                        proceso.join(timeout=5)
                    padre.close()
                terminar(trabajo, (recibido or {}).get('resultado'),
                         (recibido or {}).get('error') or ('' if recibido else 'Worker finalizado o plazo agotado.'))
                self.stdout.write('Trabajo %s: %s' % (trabajo.pk, 'terminado' if recibido and not recibido.get('error') else 'revisar'))
                latido(forzar=True)
            elif not opciones['una_vez']:
                time.sleep(max(0.2, opciones['espera']))
            if opciones['una_vez']:
                break
