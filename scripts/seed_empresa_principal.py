"""Crea (o actualiza) la empresa por defecto del sistema.

Es la empresa que atiende cuando el host no coincide con ninguna otra: desarrollo en
`localhost`, acceso por IP, o cualquier dominio no registrado. Sin ella, `request.empresa`
queda en `None` y nada se sella con `tenant_origen`.

El dominio NO se guarda entero en la fila: se arma sobre `DOMINIO_GENERAL`
(credenciales.json) más el subdominio de la empresa. Cambiar el dominio del sistema no
obliga a tocar la base.

Idempotente: `update_or_create` por `subdominio`. Reejecutarlo no duplica.

Uso:
    python scripts/seed_empresa_principal.py
    python scripts/seed_empresa_principal.py --nombre "MGA Seguros" --subdominio mga
    python scripts/seed_empresa_principal.py --dry-run
"""
import argparse
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from django.db import transaction  # noqa: E402

from seguridad.models import Empresa  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--nombre', default='Empresa Principal')
    parser.add_argument('--subdominio', default='app')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()

    base = (getattr(settings, 'DOMINIO_GENERAL', '') or '').strip().lower()
    host = f'{args.subdominio}.{base}' if base else args.subdominio

    print(f'DOMINIO_GENERAL = {base or "(vacío)"}')
    print(f'Empresa         = {args.nombre}')
    print(f'Host resultante = {host}')

    if args.dry_run:
        print('\n--dry-run: no se escribió nada.')
        return

    with transaction.atomic():
        empresa, creada = Empresa.objects.update_or_create(
            subdominio=args.subdominio,
            defaults={
                'nombre': args.nombre,
                'modo_resolucion': 'subdominio',
                'activa': True,
                'es_principal': True,
            },
        )
        # Solo puede haber una por defecto: si había otra, deja de serlo.
        Empresa.objects.exclude(pk=empresa.pk).filter(es_principal=True).update(es_principal=False)

    print(f'\n{"Creada" if creada else "Actualizada"}: {empresa} (id={empresa.pk})')
    print(f'URL: {empresa.url}')


if __name__ == '__main__':
    main()
