import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')

import django
django.setup()

from django.contrib.auth.models import Group
from django.db.models import F

from seguridad.models import GroupModulo, Modulo, ModuloGrupo

SECCIONES = (
    ({'nombre': 'Asistente IA', 'icono': 'fas fa-robot', 'prioridad': 60}, (
        ('Conversaciones IA', '/ia/admin/conversaciones/', 'fas fa-comments', 0),
        ('Consumo y gasto', '/ia/admin/consumo/', 'fas fa-coins', 1),
    )),
    ({'nombre': 'Administración IA', 'icono': 'fas fa-brain', 'prioridad': 61}, (
        ('Centro IA', '/ia/admin/centro/', 'fas fa-gauge-high', 0),
        ('IA del sistema', '/ia/admin/configuracion-sistema/', 'fas fa-server', 1),
        ('Asistente por empresa', '/ia/admin/configuracion/', 'fas fa-sliders', 2),
        ('ApiKeys IA', '/ia/admin/credenciales/', 'fas fa-key', 3),
        ('Catálogo LLM', '/ia/admin/catalogo-llm/', 'fas fa-list-ul', 4),
        ('Base de conocimiento', '/ia/admin/rags/', 'fas fa-book-open', 5),
        ('Operación IA', '/ia/admin/operacion/', 'fas fa-stethoscope', 6),
        ('Laboratorio de voz', '/ia/admin/laboratorio-voz/', 'fas fa-microphone-lines', 7),
    )),
)

TODAS_IA = [m[1] for _seccion, modulos in SECCIONES for m in modulos]
anterior = None

for seccion, modulos in SECCIONES:
    grupo, creado = ModuloGrupo.objects.get_or_create(
        nombre=seccion['nombre'],
        defaults={'icono': seccion['icono'], 'prioridad': seccion['prioridad']})
    if creado and anterior is not None:
        # Una seccion nueva va justo despues de la anterior de IA: se corre el resto.
        ModuloGrupo.objects.filter(prioridad__gt=anterior.prioridad).exclude(pk=grupo.pk).update(
            prioridad=F('prioridad') + 1)
        grupo.prioridad = anterior.prioridad + 1
    if not grupo.icono:
        grupo.icono = seccion['icono']
    grupo.status = True
    grupo.save()
    print('  seccion {}: {}'.format(seccion['nombre'], 'creada' if creado else 'ya existia'))

    propias = []
    for nombre, url, icono, orden in modulos:
        modulo, nuevo = Modulo.objects.get_or_create(
            url=url, defaults={'nombre': nombre, 'icono': icono, 'orden': orden})
        if not nuevo:
            modulo.nombre, modulo.icono, modulo.orden = nombre, icono, orden
            modulo.status = True
            modulo.save()
        propias.append(modulo)
        print('    {} {}'.format('creado     ' if nuevo else 'actualizado', url))

    # Cada modulo de IA vive en UNA de las dos secciones: se saca de la otra.
    sobran = grupo.modulos.filter(url__in=TODAS_IA).exclude(pk__in=[m.pk for m in propias])
    if sobran.exists():
        print('    quitados de esta seccion: {}'.format(', '.join(sobran.values_list('nombre', flat=True))))
        grupo.modulos.remove(*sobran)
    grupo.modulos.add(*propias)
    print('    modulos en la seccion: {}'.format(grupo.modulos.filter(status=True).count()))
    anterior = grupo

# Los modulos solo se ven si el rol los tiene asignados (GroupModulo). El asesor lee
# las conversaciones de su entorno, sin costos (la vista los esconde); Consumo y la
# administracion quedan para el administrador.
ROLES = {
    'Administrador': TODAS_IA,
    'Asesor': ['/ia/admin/conversaciones/'],
}
for nombre_rol, urls in ROLES.items():
    rol = Group.objects.filter(name=nombre_rol).first()
    if rol is None:
        print('  rol {} no existe, se omite'.format(nombre_rol))
        continue
    gm, _creado = GroupModulo.objects.get_or_create(group=rol)
    gm.modulos.add(*Modulo.objects.filter(url__in=urls))
    gm.status = True
    gm.save()
    print('  rol {}: ahora ve {} modulo(s), {} de IA'.format(
        nombre_rol, gm.modulos.count(), gm.modulos.filter(url__in=TODAS_IA).count()))
