# -*- coding: utf-8 -*-
"""El asistente pasa a llamarse ALMA en todos los tenants.

El nombre del bot vive en `ConfiguracionIAEmpresa.nombre_bot` y viaja al prompt,
al saludo de bienvenida y al encabezado de la ventana de chat. El default de
fábrica ya es ALMA (migración 0012), pero las configuraciones que se crearon
antes quedaron con el nombre genérico anterior: sin esto, un bróker viejo sigue
mostrando "Asistente VidaSana" y el cliente nunca escucha el nombre.

Solo toca las que están con un nombre GENÉRICO: si un bróker renombró su
asistente a propósito, ese nombre se respeta.

Idempotente: se puede correr todas las veces que haga falta.

    .venv/Scripts/python.exe scripts/renombrar_bot_alma.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')

import django
django.setup()

from ia.models import ConfiguracionIAEmpresa
from ia.am.prompts import BOT_NOMBRE_DEFAULT

NOMBRES_GENERICOS = (
    'Asistente VidaSana',
    'Asistente de Asistencia Médica',
    'Asistente',
    '',
)


def main():
    cambiados = 0
    for config in ConfiguracionIAEmpresa.todos.all():
        actual = (config.nombre_bot or '').strip()
        if actual not in NOMBRES_GENERICOS:
            print('  = %s: se respeta "%s"' % (config.empresa, actual))
            continue
        if actual == BOT_NOMBRE_DEFAULT:
            continue
        config.nombre_bot = BOT_NOMBRE_DEFAULT
        config.save()
        cambiados += 1
        print('  + %s: "%s" -> "%s"' % (config.empresa, actual, BOT_NOMBRE_DEFAULT))
    print('Configuraciones renombradas: %d' % cambiados)


if __name__ == '__main__':
    main()
