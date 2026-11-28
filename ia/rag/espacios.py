# -*- coding: utf-8 -*-
"""Espacios RAG por ramo — fuente única de verdad de los namespaces.

Cada ramo vive en un espacio propio y AISLADO: sus vectorstores nunca se mezclan.
Antes el aislamiento era pura convención — el nombre del directorio se armaba a
mano en varios archivos y un `vectorstore_path` mal grabado dejaba que un
asistente leyera el conocimiento de otro sin que nada lo bloqueara.

Aquí se centraliza:
- cómo se llama el directorio de cada RAG (`nombre_espacio`),
- a qué ramo pertenece una ruta ya existente (`ramo_de_path`),
- la guardia que cada asistente debe aplicar (`es_del_ramo`).

Los nombres de directorio se mantienen EXACTAMENTE como estaban en producción
para no invalidar los índices FAISS ya construidos.

Para sumar un ramo (vida, hogar, viajes) basta con registrar su entrada en
ESPACIOS — no hay que clonar la app.
"""

import os

RAMO_AM = 'am'

# tipo de scope dentro de un ramo
SCOPE_GENERAL = 'general'        # conocimiento transversal + aprendizaje por 👍
SCOPE_ASEGURADORA = 'aseguradora'  # un RAG por aseguradora del ramo
SCOPE_EMPRESA = 'empresa'          # histórico privado de cada entorno

ESPACIOS = {
    RAMO_AM: {
        'etiqueta': 'Asistencia médica',
        'plantillas': {
            SCOPE_GENERAL: 'rag_am_general',
            SCOPE_ASEGURADORA: 'rag_am_aseguradora_%s',
            SCOPE_EMPRESA: 'rag_am_empresa_%s',
        },
    },
}

RAMO_CHOICES = tuple((clave, cfg['etiqueta']) for clave, cfg in ESPACIOS.items())


def nombre_espacio(ramo, scope, ident=None):
    """Nombre del directorio del vectorstore. Único constructor válido.

    nombre_espacio('am', 'aseguradora', 7) -> 'rag_am_aseguradora_7'
    """
    try:
        plantilla = ESPACIOS[ramo]['plantillas'][scope]
    except KeyError:
        raise ValueError('Espacio RAG desconocido: ramo=%s scope=%s' % (ramo, scope))
    if '%s' in plantilla:
        if ident is None:
            raise ValueError('El espacio %s/%s exige identificador' % (ramo, scope))
        return plantilla % ident
    return plantilla


def path_espacio(ramo, scope, ident=None):
    """Ruta absoluta del vectorstore del espacio."""
    from ia.rag.vectorstore import base_dir_vectorstores
    return os.path.join(base_dir_vectorstores(), nombre_espacio(ramo, scope, ident))


def path_valido(vectorstore_path, ramo, scope, ident=None):
    """Devuelve la ruta que hay que usar de verdad para este espacio.

    `RagAseguradora.vectorstore_path` guarda una ruta ABSOLUTA, y una base movida de
    maquina se la trae puesta: el RAG General de este servidor tenia grabado
    `C:\\DESARROLLO_PROYECTOS\\...\\rag_am_general`, de la maquina Windows donde se
    construyo. Con esa ruta `tiene_rag()` daba False —la carpeta no existe— y el
    aprendizaje por 👍 escribia en un lugar que nadie lee.

    Regla: la ruta guardada solo se respeta si apunta DENTRO del directorio de
    vectorstores de esta instalacion. Si no, se recalcula conservando el nombre del
    espacio, que es lo que identifica al RAG.
    """
    from ia.rag.vectorstore import base_dir_vectorstores

    esperada = path_espacio(ramo, scope, ident)
    guardada = (vectorstore_path or '').strip()
    if not guardada:
        return esperada
    try:
        base = os.path.abspath(base_dir_vectorstores())
        if os.path.abspath(guardada).startswith(base):
            return guardada
    except Exception:
        pass
    return esperada


def ramo_de_path(vectorstore_path):
    """Ramo al que pertenece una ruta existente, o None si no reconoce ninguno.

    Se resuelve por el nombre base del directorio y se prefiere la coincidencia
    MÁS LARGA, para que un prefijo corto no le reclame el espacio a uno largo."""
    if not vectorstore_path:
        return None
    base = os.path.basename(str(vectorstore_path).rstrip('/\\'))
    if not base:
        return None
    ganador, largo_ganador = None, -1
    for ramo, cfg in ESPACIOS.items():
        for plantilla in cfg['plantillas'].values():
            prefijo = plantilla.split('%s')[0]
            coincide = base == plantilla if '%s' not in plantilla else base.startswith(prefijo)
            if coincide and len(prefijo) > largo_ganador:
                ganador, largo_ganador = ramo, len(prefijo)
    return ganador


def es_del_ramo(vectorstore_path, ramo):
    """Guardia ESTRICTA: la ruta tiene que ser reconociblemente de este ramo.

    Descarta también las rutas de nombre desconocido. Úsala donde el catálogo
    de nombres ya está normalizado (asistencia médica, que nació con esta
    convención)."""
    return ramo_de_path(vectorstore_path) == ramo


def etiqueta_ramo(ramo):
    return (ESPACIOS.get(ramo) or {}).get('etiqueta', ramo or '')
