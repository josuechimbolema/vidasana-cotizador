"""Devuelve la marca del broker al Tenant y deja Configuracion como registro unico.

Correccion de diseno: `Configuracion` es la configuracion GLOBAL del sistema, un solo
registro. Los datos propios de cada broker (su nombre comercial, su logo, su contacto)
van en su Tenant, que es `seguridad.Empresa`.

Antes de borrar la FK, este script mueve a cada Empresa lo que su fila de Configuracion
tenia distinto de la global, y borra las filas por empresa.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')

import django
django.setup()

from django.db import transaction

from seguridad.models import Configuracion, Empresa

# (campo en Configuracion, campo en Empresa)
EQUIVALENCIAS = (
    ('nombre_empresa', 'nombre_comercial'),
    ('email', 'correo_contacto'),
    ('telefono', 'telefono'),
    ('direccion', 'direccion'),
    ('logo_sistema', 'logo'),
    ('logo_sistema_white', 'logo_blanco'),
)


def main():
    global_ = Configuracion.objects.filter(empresa__isnull=True).first()
    propias = Configuracion.objects.filter(empresa__isnull=False).select_related('empresa')

    if not propias.exists():
        print('  no hay configuraciones por empresa que mover')
        return

    movidas = 0
    with transaction.atomic():
        for config in propias:
            empresa = config.empresa
            aplicados = []
            for origen, destino in EQUIVALENCIAS:
                if not hasattr(empresa, destino):
                    continue
                valor = getattr(config, origen, None)
                if valor in (None, ''):
                    continue
                # Solo lo que el broker personalizo: si es igual a la global, no es suyo.
                if global_ is not None and valor == getattr(global_, origen, None):
                    continue
                setattr(empresa, destino, valor)
                aplicados.append(destino)
            if aplicados:
                empresa.save()
                movidas += 1
            print('  {:<24} -> {}'.format(empresa.nombre, ', '.join(aplicados) or 'nada propio'))

        borradas = propias.count()
        propias.delete()

    print('  {} empresa(s) con datos movidos | {} fila(s) de configuracion borradas'.format(
        movidas, borradas))
    print('  quedan {} fila(s) de Configuracion (debe ser 1)'.format(
        Configuracion.objects.count()))


if __name__ == '__main__':
    main()
