# -*- coding: utf-8 -*-
"""Biblioteca de avatares de voz, versionada.

Cada avatar es `familia@versión` (el dibujo vive en static/ia/voz/avatar.js y
avatar.css; aquí solo el catálogo). Un valor sin `@` es la versión 1, así lo
guardado antes de versionar sigue igual. Una versión nueva NO reemplaza a la
anterior: se agrega al catálogo y cada agente elige cuál usa en su Laboratorio
de voz. `agentes` dice en qué laboratorios aparece (vacío = en todos).

Para sumar un avatar: dibujarlo en avatar.js (familia o versión nueva), agregar
su fila aquí y correr makemigrations (cambian los choices).
"""

AGENTE_AM = 'asistencia_medica'
AGENTE_ADVISOR = 'advisor'

CATALOGO = (
    {'valor': 'asistente', 'nombre': 'Asistente', 'nota': 'Ilustrada, habla y sigue el mouse con la mirada.',
     'agentes': ()},
    {'valor': 'asistente_hombre', 'nombre': 'Asistente (hombre)', 'nota': 'La misma ilustración, versión hombre.',
     'agentes': ()},
    {'valor': 'esfera', 'nombre': 'Esfera de conocimiento', 'nota': 'Partículas que se conectan al pensar.',
     'agentes': ()},
    {'valor': 'orbe', 'nombre': 'Orbe de voz', 'nota': 'Cian a magenta, siete barras que siguen la voz.',
     'agentes': ()},
    {'valor': 'orbe@2', 'nombre': 'Orbe de marca', 'nota': 'Con los colores de la página, anillo que gira y cinco barras.',
     'agentes': ()},
)


def _version(valor):
    familia, _, version = (valor or '').partition('@')
    return familia, int(version) if version.isdigit() else 1


def _fila(item):
    familia, version = _version(item['valor'])
    return dict(item, familia=familia, version=version)


def choices():
    """Todos los avatares (para el campo del modelo)."""
    return tuple((a['valor'], '%s · v%s' % (a['nombre'], _version(a['valor'])[1])) for a in CATALOGO)


def para_agente(agente):
    """Los avatares que puede elegir un agente, con familia y versión."""
    return [_fila(a) for a in CATALOGO if not a['agentes'] or agente in a['agentes']]


def valido(valor, agente):
    return any(a['valor'] == valor for a in para_agente(agente))
