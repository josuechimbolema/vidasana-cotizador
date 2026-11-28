"""Siembra datos para probar a mano: asesores con entorno y cotizaciones en varios estados.

Idempotente: se puede correr varias veces. Los usuarios llevan el prefijo `demo_`
para poder borrarlos despues sin tocar nada real.

    python scripts/seed_datos_prueba.py            siembra
    python scripts/seed_datos_prueba.py --borrar   borra TODO lo sembrado
"""
import argparse
import os
import random
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')

import django
django.setup()

from django.db import transaction

from autenticacion.funciones_autenticacion import asignar_rol
from autenticacion.models import Usuario
from cotizador_am.models import (AseguradoCotizacionAM, AseguradoraAM, CotizacionAM,
                                 CotizacionPlanAM, PlanAM)
from seguridad.models import Empresa

PREFIJO = 'demo-'

ASESORES = (
    ('demo-mlopez', 'MARIA', 'LOPEZ', 'maria.lopez@correo.com', True),
    ('demo-jtorres', 'JORGE', 'TORRES', 'jorge.torres@correo.com', True),
    ('demo-avega', 'ANA', 'VEGA', 'ana.vega@correo.com', False),
)

TITULARES = (
    ('CARLOS', 'MENDOZA', '1710034065', 'carlos.mendoza@correo.com', date(1985, 3, 12), 'M'),
    ('LUCIA', 'PAREDES', '0102030405', 'lucia.paredes@correo.com', date(1992, 7, 30), 'F'),
    ('DIEGO', 'SALAZAR', '1712345670', 'diego.salazar@correo.com', date(1978, 11, 2), 'M'),
    ('SOFIA', 'ROJAS', '0912345678', 'sofia.rojas@correo.com', date(1996, 1, 25), 'F'),
)


def borrar():
    with transaction.atomic():
        usuarios = Usuario.objects.filter(username__startswith=PREFIJO)
        empresas = Empresa.objects.filter(usuario__in=usuarios)
        cotizaciones = CotizacionAM.todos.filter(empresa__in=empresas)
        n_cot = cotizaciones.count()
        AseguradoCotizacionAM.objects.filter(cotizacion__in=cotizaciones).delete()
        CotizacionPlanAM.objects.filter(cotizacion__in=cotizaciones).delete()
        cotizaciones.delete()
        n_emp = empresas.count()
        empresas.delete()
        n_usr = usuarios.count()
        usuarios.delete()
    print('  borrados: {} usuario(s), {} entorno(s), {} cotizacion(es)'.format(
        n_usr, n_emp, n_cot))


def sembrar():
    aseguradora = AseguradoraAM.objects.filter(status=True).first()
    planes = list(PlanAM.objects.filter(status=True).select_related('aseguradora')[:4])
    from cotizador_am.models import PlanDentalAM
    dental = PlanDentalAM.objects.filter(status=True).first()
    if aseguradora is None or not planes:
        raise SystemExit('falta el catalogo AM: corra antes scripts/seed_catalogo_am.py')

    from autenticacion.funciones_empresa_usuario import generar_tenant

    creados_usr, creados_emp = 0, 0
    for username, nombres, apellidos, correo, con_entorno in ASESORES:
        usuario = Usuario.objects.filter(username=username).first()
        if usuario is None:
            usuario = Usuario(username=username, first_name=nombres, last_name=apellidos,
                              email=correo, direccion='Av. Amazonas y Naciones Unidas',
                              tipo_documento='C', is_active=True)
            usuario.set_password('Demo.2026')
            usuario.save()
            creados_usr += 1
        asignar_rol(usuario, 'cliente')

        if con_entorno and not Empresa.objects.filter(usuario=usuario).exists():
            resultado = generar_tenant(usuario)
            if resultado['ok']:
                creados_emp += 1
            else:
                print('  OJO entorno de {}: {}'.format(username, resultado['mensaje']))

    print('  asesores: {} creado(s) | entornos: {} generado(s)'.format(creados_usr, creados_emp))

    principal = Empresa.objects.filter(es_principal=True).first()
    empresas = list(Empresa.objects.filter(usuario__username__startswith=PREFIJO))
    if principal:
        empresas.append(principal)

    estados = [e[0] for e in CotizacionAM._meta.get_field('estado').choices]
    creadas = 0
    for i, (nombres, apellidos, cedula, correo, nacimiento, sexo) in enumerate(TITULARES):
        empresa = empresas[i % len(empresas)]
        # El titular es un Usuario (`cliente`); sus datos de cotizacion viven en
        # AseguradoCotizacionAM, no en la cotizacion.
        titular = Usuario.objects.filter(username=PREFIJO + cedula).first()
        if titular is None:
            titular = Usuario(username=PREFIJO + cedula, first_name=nombres,
                              last_name=apellidos, email=correo, documento=cedula,
                              tipo_documento='C', direccion='Av. Amazonas',
                              fecha_nacimiento=nacimiento, is_active=True)
            titular.set_password('Demo.2026')
            titular.save()
            asignar_rol(titular, 'cliente')

        if CotizacionAM.todos.filter(empresa=empresa, cliente=titular).exists():
            continue
        with transaction.atomic():
            cotizacion = CotizacionAM.todos.create(
                empresa=empresa,
                cliente=titular,
                estado=estados[i % len(estados)],
                tipo_grupo='INDIVIDUAL',
            )
            asegurado = AseguradoCotizacionAM.objects.create(
                cotizacion=cotizacion, nombres=nombres, apellidos=apellidos,
                cedula=cedula, sexo=sexo,
                fecha_nacimiento=nacimiento, parentesco='TITULAR')
            # El plan cotizado va por ASEGURADO, no por cotizacion: cada miembro
            # del grupo puede quedar en un plan distinto.
            plan = random.choice(planes)
            CotizacionPlanAM.objects.create(
                cotizacion=cotizacion, asegurado=asegurado,
                aseguradora=plan.aseguradora, plan=plan, plan_dental=dental,
                seleccionado=(i % 2 == 0))
            creadas += 1

    print('  cotizaciones creadas: {}'.format(creadas))
    print('\n  Para entrar como asesor: usuario demo-mlopez / clave Demo.2026')
    for empresa in Empresa.objects.filter(usuario__username__startswith=PREFIJO):
        print('    entorno: {}'.format(empresa.host))


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--borrar', action='store_true')
    args = ap.parse_args()
    borrar() if args.borrar else sembrar()
