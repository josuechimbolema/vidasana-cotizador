import ast
import io
import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MGA = os.path.join(os.path.dirname(BASE), 'mgaseguros')

ORIGEN_AM = os.path.join(MGA, 'cotizacion_am_ia', 'models.py')
ORIGEN_INFRA = os.path.join(MGA, 'cotizacion_ia', 'models.py')
DESTINO = os.path.join(BASE, 'ia', 'models.py')

DE_AM = ('RagAseguradoraAM', 'DocumentoRagAseguradoraAM', 'ConversacionIAAM', 'MensajeIAAM')
DE_INFRA = ('CredencialIA', 'ConfiguracionIATenant', 'TrazaRAG', 'ConsumoIACotizacion', 'LogIACotizacion')


def extraer(ruta, nombres):
    fuente = io.open(ruta, encoding='utf-8').read()
    lineas = fuente.split('\n')
    arbol = ast.parse(fuente)
    trozos = {}
    for nodo in arbol.body:
        if isinstance(nodo, ast.ClassDef) and nodo.name in nombres:
            inicio = nodo.lineno - 1
            if nodo.decorator_list:
                inicio = min(d.lineno for d in nodo.decorator_list) - 1
            trozos[nodo.name] = '\n'.join(lineas[inicio:nodo.end_lineno])
    faltan = [n for n in nombres if n not in trozos]
    if faltan:
        raise SystemExit('no se encontraron en {}: {}'.format(ruta, faltan))
    return [trozos[n] for n in nombres]


CABECERA = '''from django.core.validators import FileExtensionValidator
from django.db import models

from core.managers_empresa import EmpresaManager
from core.validadores import FileMaxSizeInMbValidator
from seguridad.models import ModeloBase

from .constantes.proveedores import (
    MODELOS_IA_DISPONIBLES, PROVEEDOR_EMBEDDINGS_CHOICES, PROVEEDOR_IA_CHOICES,
)
from .constantes.prompt import BOT_NOMBRE_DEFAULT

'''

if __name__ == '__main__':
    partes = [CABECERA]
    partes += extraer(ORIGEN_INFRA, DE_INFRA[:2])
    partes += extraer(ORIGEN_AM, DE_AM)
    partes += extraer(ORIGEN_INFRA, DE_INFRA[2:])
    texto = '\n\n\n'.join(p.strip('\n') for p in partes) + '\n'
    io.open(DESTINO, 'w', encoding='utf-8').write(texto)
    ast.parse(texto)
    print('  ia/models.py armado: {} lineas'.format(len(texto.split('\n'))))
