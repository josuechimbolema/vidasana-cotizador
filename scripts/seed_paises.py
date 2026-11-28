"""Carga los principales países de América y Europa en `area_geografica.Pais`,
junto con una provincia y ciudad capital por país (`Provincia`, `Ciudad`).

Enfoque internacional de la plataforma (no solo Ecuador) -- script de
ejecucion manual (no se corre via manage.py).

Idempotente (get_or_create por `nombre`, en mayusculas -- asi lo normaliza
`Pais.save()` / `Provincia.save()` / `Ciudad.save()`). `timezone` usa un valor
valido de `core.constantes.TIMEZONE_CHOICES` (hay un CheckConstraint en BD que
lo exige).

Uso:
    python scripts/seed_paises.py
    python scripts/seed_paises.py --dry-run
"""
import argparse
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')

import django

django.setup()

from django.db import transaction

PAISES_AMERICA = [
    {'codigo': 'EC', 'nombre': 'Ecuador', 'codigotelefono': '+593', 'codigoidioma': 'es', 'timezone': 'America/Guayaquil', 'provincia': 'Pichincha', 'ciudad': 'Quito'},
    {'codigo': 'CO', 'nombre': 'Colombia', 'codigotelefono': '+57', 'codigoidioma': 'es', 'timezone': 'America/Bogota', 'provincia': 'Bogotá D.C.', 'ciudad': 'Bogotá'},
    {'codigo': 'PE', 'nombre': 'Perú', 'codigotelefono': '+51', 'codigoidioma': 'es', 'timezone': 'America/Lima', 'provincia': 'Lima', 'ciudad': 'Lima'},
    {'codigo': 'CL', 'nombre': 'Chile', 'codigotelefono': '+56', 'codigoidioma': 'es', 'timezone': 'America/Santiago', 'provincia': 'Santiago', 'ciudad': 'Santiago'},
    {'codigo': 'AR', 'nombre': 'Argentina', 'codigotelefono': '+54', 'codigoidioma': 'es', 'timezone': 'America/Argentina/Buenos_Aires', 'provincia': 'Buenos Aires', 'ciudad': 'Buenos Aires'},
    {'codigo': 'BO', 'nombre': 'Bolivia', 'codigotelefono': '+591', 'codigoidioma': 'es', 'timezone': 'America/La_Paz', 'provincia': 'La Paz', 'ciudad': 'La Paz'},
    {'codigo': 'PY', 'nombre': 'Paraguay', 'codigotelefono': '+595', 'codigoidioma': 'es', 'timezone': 'America/Asuncion', 'provincia': 'Central', 'ciudad': 'Asunción'},
    {'codigo': 'UY', 'nombre': 'Uruguay', 'codigotelefono': '+598', 'codigoidioma': 'es', 'timezone': 'America/Montevideo', 'provincia': 'Montevideo', 'ciudad': 'Montevideo'},
    {'codigo': 'VE', 'nombre': 'Venezuela', 'codigotelefono': '+58', 'codigoidioma': 'es', 'timezone': 'America/Caracas', 'provincia': 'Distrito Capital', 'ciudad': 'Caracas'},
    {'codigo': 'BR', 'nombre': 'Brasil', 'codigotelefono': '+55', 'codigoidioma': 'pt', 'timezone': 'America/Sao_Paulo', 'provincia': 'Distrito Federal', 'ciudad': 'Brasília'},
    {'codigo': 'MX', 'nombre': 'México', 'codigotelefono': '+52', 'codigoidioma': 'es', 'timezone': 'America/Mexico_City', 'provincia': 'Ciudad de México', 'ciudad': 'Ciudad de México'},
    {'codigo': 'GT', 'nombre': 'Guatemala', 'codigotelefono': '+502', 'codigoidioma': 'es', 'timezone': 'America/Guatemala', 'provincia': 'Guatemala', 'ciudad': 'Ciudad de Guatemala'},
    {'codigo': 'HN', 'nombre': 'Honduras', 'codigotelefono': '+504', 'codigoidioma': 'es', 'timezone': 'America/Tegucigalpa', 'provincia': 'Francisco Morazán', 'ciudad': 'Tegucigalpa'},
    {'codigo': 'SV', 'nombre': 'El Salvador', 'codigotelefono': '+503', 'codigoidioma': 'es', 'timezone': 'America/El_Salvador', 'provincia': 'San Salvador', 'ciudad': 'San Salvador'},
    {'codigo': 'NI', 'nombre': 'Nicaragua', 'codigotelefono': '+505', 'codigoidioma': 'es', 'timezone': 'America/Managua', 'provincia': 'Managua', 'ciudad': 'Managua'},
    {'codigo': 'CR', 'nombre': 'Costa Rica', 'codigotelefono': '+506', 'codigoidioma': 'es', 'timezone': 'America/Costa_Rica', 'provincia': 'San José', 'ciudad': 'San José'},
    {'codigo': 'PA', 'nombre': 'Panamá', 'codigotelefono': '+507', 'codigoidioma': 'es', 'timezone': 'America/Panama', 'provincia': 'Panamá', 'ciudad': 'Ciudad de Panamá'},
    {'codigo': 'DO', 'nombre': 'República Dominicana', 'codigotelefono': '+1', 'codigoidioma': 'es', 'timezone': 'America/Santo_Domingo', 'provincia': 'Distrito Nacional', 'ciudad': 'Santo Domingo'},
    {'codigo': 'CU', 'nombre': 'Cuba', 'codigotelefono': '+53', 'codigoidioma': 'es', 'timezone': 'America/Havana', 'provincia': 'La Habana', 'ciudad': 'La Habana'},
    {'codigo': 'PR', 'nombre': 'Puerto Rico', 'codigotelefono': '+1', 'codigoidioma': 'es', 'timezone': 'America/Puerto_Rico', 'provincia': 'San Juan', 'ciudad': 'San Juan'},
    {'codigo': 'US', 'nombre': 'Estados Unidos', 'codigotelefono': '+1', 'codigoidioma': 'en', 'timezone': 'America/New_York', 'provincia': 'Distrito de Columbia', 'ciudad': 'Washington D.C.'},
    {'codigo': 'CA', 'nombre': 'Canadá', 'codigotelefono': '+1', 'codigoidioma': 'en', 'timezone': 'America/Toronto', 'provincia': 'Ontario', 'ciudad': 'Ottawa'},
]

PAISES_EUROPA = [
    {'codigo': 'ES', 'nombre': 'España', 'codigotelefono': '+34', 'codigoidioma': 'es', 'timezone': 'Europe/Madrid', 'provincia': 'Madrid', 'ciudad': 'Madrid'},
    {'codigo': 'FR', 'nombre': 'Francia', 'codigotelefono': '+33', 'codigoidioma': 'fr', 'timezone': 'Europe/Paris', 'provincia': 'Isla de Francia', 'ciudad': 'París'},
    {'codigo': 'DE', 'nombre': 'Alemania', 'codigotelefono': '+49', 'codigoidioma': 'de', 'timezone': 'Europe/Berlin', 'provincia': 'Berlín', 'ciudad': 'Berlín'},
    {'codigo': 'IT', 'nombre': 'Italia', 'codigotelefono': '+39', 'codigoidioma': 'it', 'timezone': 'Europe/Rome', 'provincia': 'Lacio', 'ciudad': 'Roma'},
    {'codigo': 'GB', 'nombre': 'Reino Unido', 'codigotelefono': '+44', 'codigoidioma': 'en', 'timezone': 'Europe/London', 'provincia': 'Inglaterra', 'ciudad': 'Londres'},
    {'codigo': 'PT', 'nombre': 'Portugal', 'codigotelefono': '+351', 'codigoidioma': 'pt', 'timezone': 'Europe/Lisbon', 'provincia': 'Lisboa', 'ciudad': 'Lisboa'},
    {'codigo': 'NL', 'nombre': 'Países Bajos', 'codigotelefono': '+31', 'codigoidioma': 'nl', 'timezone': 'Europe/Amsterdam', 'provincia': 'Holanda del Norte', 'ciudad': 'Ámsterdam'},
    {'codigo': 'BE', 'nombre': 'Bélgica', 'codigotelefono': '+32', 'codigoidioma': 'fr', 'timezone': 'Europe/Brussels', 'provincia': 'Bruselas Capital', 'ciudad': 'Bruselas'},
    {'codigo': 'CH', 'nombre': 'Suiza', 'codigotelefono': '+41', 'codigoidioma': 'de', 'timezone': 'Europe/Zurich', 'provincia': 'Berna', 'ciudad': 'Berna'},
    {'codigo': 'AT', 'nombre': 'Austria', 'codigotelefono': '+43', 'codigoidioma': 'de', 'timezone': 'Europe/Vienna', 'provincia': 'Viena', 'ciudad': 'Viena'},
    {'codigo': 'PL', 'nombre': 'Polonia', 'codigotelefono': '+48', 'codigoidioma': 'pl', 'timezone': 'Europe/Warsaw', 'provincia': 'Mazovia', 'ciudad': 'Varsovia'},
    {'codigo': 'SE', 'nombre': 'Suecia', 'codigotelefono': '+46', 'codigoidioma': 'sv', 'timezone': 'Europe/Stockholm', 'provincia': 'Estocolmo', 'ciudad': 'Estocolmo'},
    {'codigo': 'NO', 'nombre': 'Noruega', 'codigotelefono': '+47', 'codigoidioma': 'no', 'timezone': 'Europe/Oslo', 'provincia': 'Oslo', 'ciudad': 'Oslo'},
    {'codigo': 'DK', 'nombre': 'Dinamarca', 'codigotelefono': '+45', 'codigoidioma': 'da', 'timezone': 'Europe/Copenhagen', 'provincia': 'Hovedstaden', 'ciudad': 'Copenhague'},
    {'codigo': 'GR', 'nombre': 'Grecia', 'codigotelefono': '+30', 'codigoidioma': 'el', 'timezone': 'Europe/Athens', 'provincia': 'Ática', 'ciudad': 'Atenas'},
    {'codigo': 'IE', 'nombre': 'Irlanda', 'codigotelefono': '+353', 'codigoidioma': 'en', 'timezone': 'Europe/Dublin', 'provincia': 'Leinster', 'ciudad': 'Dublín'},
]


def log(msg):
    print(msg)


def crear_paises(lista, region):
    from area_geografica.models import Pais, Provincia, Ciudad

    paises_creados, paises_existian = 0, 0
    provincias_creadas, ciudades_creadas = 0, 0
    for datos in lista:
        pais, creado = Pais.objects.get_or_create(
            nombre=datos['nombre'].upper(),
            defaults={
                'codigo': datos['codigo'],
                'codigotelefono': datos['codigotelefono'],
                'codigoidioma': datos['codigoidioma'],
                'timezone': datos['timezone'],
            },
        )
        if creado:
            paises_creados += 1
        else:
            paises_existian += 1

        provincia, provincia_creada = Provincia.objects.get_or_create(
            nombre=datos['provincia'].upper(),
            pais=pais,
        )
        if provincia_creada:
            provincias_creadas += 1

        ciudad, ciudad_creada = Ciudad.objects.get_or_create(
            nombre=datos['ciudad'].upper(),
            provincia=provincia,
        )
        if ciudad_creada:
            ciudades_creadas += 1

    log(f'  {region}: {paises_creados} paises creados, {paises_existian} ya existian '
        f'({len(lista)} total) -- {provincias_creadas} provincias y {ciudades_creadas} ciudades nuevas.')


def run(dry_run):
    total = len(PAISES_AMERICA) + len(PAISES_EUROPA)
    log(f'Sembrando {total} paises (América + Europa) con su provincia y ciudad capital...')

    if dry_run:
        log('DRY RUN -- no se escribe nada.')
        for datos in PAISES_AMERICA + PAISES_EUROPA:
            log(f"  {datos['codigo']:<3} {datos['nombre']} -- {datos['ciudad']}, {datos['provincia']}")
        return

    with transaction.atomic():
        crear_paises(PAISES_AMERICA, 'América')
        crear_paises(PAISES_EUROPA, 'Europa')

    log('Listo.')


def main():
    parser = argparse.ArgumentParser(description='Carga los principales países de América y Europa, con su provincia y ciudad capital.')
    parser.add_argument('--dry-run', action='store_true', help='No escribe cambios, solo reporta.')
    args = parser.parse_args()
    run(dry_run=args.dry_run)


if __name__ == '__main__':
    main()
