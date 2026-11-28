# -*- coding: utf-8 -*-
"""Activa la emision en linea de los planes DEMO contra la API SIMULADA (mock).

SOLO PARA LOCAL. Deja todo listo para que el cotizador muestre "Emitir en linea":

  1. Aseguradoras DEMO en modo API (`modo_cotizacion = 'API'`).
  2. Cada plan DEMO mapeado a un plan del mock (`plan_id_vidabuena` 9001..9004).
  3. Credenciales GLOBALES de Vida Buena apuntando al mock:
       VIDA_BUENA_AM.Host  = http://127.0.0.1:8001
       VIDA_BUENA_AM.Token = demo-token-local

Requiere tener corriendo:  python scripts/mock_vidabuena.py

Uso:
    python scripts/activar_emision_demo.py --dry-run
    python scripts/activar_emision_demo.py
    python scripts/activar_emision_demo.py --revertir     # deja todo como antes
"""
import argparse
import os
import sys
from decimal import Decimal
from pathlib import Path

import django

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')
django.setup()

from django.db import models, transaction  # noqa: E402

from cotizador_am.models import AseguradoraAM, PlanAM  # noqa: E402
from seguridad.funciones_credenciales_api import invalidar_cache_credencial  # noqa: E402
from seguridad.models import ConfiguracionCredenciales  # noqa: E402

# En Docker el mock es otro contenedor: VIDA_BUENA_HOST=http://mock:8001
HOST_MOCK = os.environ.get('VIDA_BUENA_HOST', 'http://127.0.0.1:8001')
TOKEN_MOCK = 'demo-token-local'

MAPEO_PLANES = {
    'DEMO-SA-BAS': '9001',
    'DEMO-SA-PLUS': '9002',
    'DEMO-VP-BAS': '9003',
    'DEMO-VP-PLUS': '9004',
    'DEMO-MC-BAS': '9005',
    'DEMO-MC-PLUS': '9006',
    'DEMO-BT-BAS': '9007',
    'DEMO-BT-PLUS': '9008',
}

CREDENCIALES = [
    ('VIDA_BUENA_AM.Host', HOST_MOCK),
    ('VIDA_BUENA_AM.Token', TOKEN_MOCK),
]

SALTAR = {'id', 'usuario_creacion', 'usuario_modificacion', 'fecha_registro',
          'fecha_modificacion', 'status', 'tenant_origen'}


class DryRun(Exception):
    pass


def _manager(model):
    """El manager que ve tambien las filas inactivas, si el modelo lo tiene."""
    return getattr(model, 'todos', model.objects)


def completar(model, datos, *lookup):
    """Llena los obligatorios que falten; en campos con opciones prefiere VIDA_BUENA."""
    for f in model._meta.fields:
        if (f.name in SALTAR or f.name in datos or f.name in lookup
                or isinstance(f, models.ForeignKey)):
            continue
        if f.choices:
            ops = [c[0] for c in f.choices if c[0] not in ('', None)]
            if ops:
                vida = [o for o in ops if 'VIDA' in str(o).upper()]
                datos[f.name] = (vida or ops)[0]
                continue
        if f.null or f.blank or f.has_default():
            continue
        if isinstance(f, models.BooleanField):
            datos[f.name] = False
        elif isinstance(f, models.IntegerField):
            datos[f.name] = 1
        elif isinstance(f, (models.DecimalField, models.FloatField)):
            datos[f.name] = Decimal('0')
        else:
            datos[f.name] = 'DEMO'
    return datos


def guardar_credencial(clave, valor):
    """Crea o actualiza la credencial GLOBAL sin pasar por save() (ver nota en main)."""
    qs = _manager(ConfiguracionCredenciales).filter(clave=clave, empresa__isnull=True)
    if qs.exists():
        qs.update(valor=valor, status=True)
        return False
    datos = completar(ConfiguracionCredenciales, {
        'clave': clave, 'valor': valor, 'status': True,
        'descripcion': 'Mock local de Vida Buena (solo pruebas)',
        'es_secreto': clave.endswith('Token'),
    })
    ConfiguracionCredenciales.objects.bulk_create([ConfiguracionCredenciales(**datos)])
    return True


def activar():
    n = AseguradoraAM.objects.filter(nombre__startswith='DEMO').update(modo_cotizacion='API')
    print(f'  aseguradoras DEMO en modo API : {n}')

    for codigo, plan_api in MAPEO_PLANES.items():
        n = PlanAM.objects.filter(codigo=codigo).update(plan_id_vidabuena=plan_api)
        print(f'  plan {codigo:<13} -> {plan_api}  ({"ok" if n else "NO EXISTE"})')

    for clave, valor in CREDENCIALES:
        creada = guardar_credencial(clave, valor)
        print(f"  credencial {clave:<20} {'creada' if creada else 'actualizada'}")


def revertir():
    n = AseguradoraAM.objects.filter(nombre__startswith='DEMO').update(modo_cotizacion='LOCAL')
    print(f'  aseguradoras DEMO en modo LOCAL: {n}')
    n = PlanAM.objects.filter(codigo__in=MAPEO_PLANES).update(plan_id_vidabuena='')
    print(f'  planes DEMO sin mapeo         : {n}')
    for clave, valor in CREDENCIALES:
        n = _manager(ConfiguracionCredenciales).filter(
            clave=clave, empresa__isnull=True, valor=valor).delete()[0]
        print(f'  credencial {clave:<20} borrada: {n}')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--dry-run', action='store_true')
    p.add_argument('--revertir', action='store_true')
    args = p.parse_args()
    print('Campos de ConfiguracionCredenciales:',
          [f.name for f in ConfiguracionCredenciales._meta.fields])
    # El cache de credenciales puede vivir en la BD: si falla DENTRO de la transaccion,
    # PostgreSQL la aborta entera. Por eso se escribe sin save() y el cache se limpia
    # recien despues del commit.
    try:
        with transaction.atomic():
            revertir() if args.revertir else activar()
            if args.dry_run:
                raise DryRun()
    except DryRun:
        print('\n--dry-run: todo funciono, pero no se guardo nada.')
        return
    for clave, _ in CREDENCIALES:
        invalidar_cache_credencial(clave)
    print('\nOK. Reinicie el runserver para que tome las credenciales nuevas.')

if __name__ == '__main__':
    main()
