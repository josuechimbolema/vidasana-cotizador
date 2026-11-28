# -*- coding: utf-8 -*-
"""Presentación del conocimiento del RAG en la tarjeta de la pantalla.

El modelo recibe el texto crudo del RAG (con el aviso de seguridad y los
fragmentos tal cual). Para la pantalla eso es ilegible, así que aquí se limpia
y se convierte en datos: prestadores de la red médica (nombre, atención,
teléfono, dirección), farmacias, preguntas frecuentes y notas sueltas.
"""
import re
import unicodedata

MAX_PRESTADORES = 8
MAX_FARMACIAS = 10
MAX_PREGUNTAS = 3
MAX_NOTAS = 3
LARGO_NOTA = 260

_AVISO_RE = re.compile(r'^Los fragmentos siguientes son DOCUMENTOS DE REFERENCIA.*?(\n\n|$)', re.S)
_ASEGURADORA_RE = re.compile(r'^##\s*Conocimiento de (.+?)\s*##\s*$', re.M)
_PRESTADOR_RE = re.compile(
    r'^(?P<nombre>.+?)\s+(?P<tipo>AMBULATORIO-HOSPITALARIO|AMBULATORIO|HOSPITALARIO)\s+'
    r'(?P<telefono>\(?0\d{1,2}\)?[\d\s\-]{5,12}\d)\s*(?P<direccion>.*)$')
_FARMACIA_RE = re.compile(
    r'^(?P<nombre>[A-ZÁÉÍÓÚÑ0-9 .&-]+?)\s+(?:RED FARMACIAS|ESPECIALIDAD|FARMACIA)\s+(?P<alcance>NIVEL NACIONAL|DOMICILIO)\s*$')
_PREGUNTA_RE = re.compile(r'Cliente:\s*"(?P<pregunta>[^"]+)"\s*Respuesta:\s*(?P<respuesta>.+)', re.S)
_ATENCION = {'AMBULATORIO-HOSPITALARIO': 'Ambulatoria y hospitalaria',
             'AMBULATORIO': 'Ambulatoria', 'HOSPITALARIO': 'Hospitalaria'}
_MINUSCULAS = {'de', 'del', 'la', 'las', 'los', 'y', 'e', 'en', 'el'}


def _titulo(texto):
    """'HOSPITAL BASICO REVELO GRAY' → 'Hospital Basico Revelo Gray' (siglas cortas intactas)."""
    palabras = []
    for i, p in enumerate(texto.split()):
        if ('.' in p or len(p) <= 2) and p.isupper() and p.lower() not in _MINUSCULAS:
            palabras.append(p)
        elif i and p.lower() in _MINUSCULAS:
            palabras.append(p.lower())
        else:
            palabras.append(p[:1].upper() + p[1:].lower())
    return ' '.join(palabras)


def _sin_tildes(texto):
    return ''.join(c for c in unicodedata.normalize('NFD', texto.lower()) if unicodedata.category(c) != 'Mn')


def _priorizar_ciudad(tema, prestadores):
    """Si el tema nombra una ciudad ("hospitales en Cuenca"), solo sus
    prestadores y con la ciudad separada del nombre. Si no, la lista tal cual."""
    palabras = [w for w in re.findall(r'[a-z]{4,}', _sin_tildes(tema or ''))
                if w not in ('hospitales', 'hospital', 'clinicas', 'clinica', 'centros', 'medicos', 'prestadores',
                             'farmacias', 'donde', 'cerca', 'plan', 'magno', 'unico', 'predilecto', 'proteccion')]
    for palabra in palabras:
        de_la_ciudad = [p for p in prestadores if _sin_tildes(p['nombre']).startswith(palabra)]
        if de_la_ciudad:
            for p in de_la_ciudad:
                ciudad = p['nombre'].split()[0]
                p['ciudad'] = ciudad
                p['nombre'] = p['nombre'][len(ciudad):].strip()
            return de_la_ciudad
    return prestadores


def _limpio(texto):
    return re.sub(r'\s+', ' ', texto or '').strip()


def tarjeta_conocimiento(tema, texto):
    texto = _AVISO_RE.sub('', (texto or '').strip())
    aseguradoras = _ASEGURADORA_RE.findall(texto)
    texto = _ASEGURADORA_RE.sub('', texto)

    prestadores, farmacias, notas, sobrantes = [], [], [], []
    for linea in texto.splitlines():
        l = _limpio(linea)
        if not l:
            sobrantes.append('')
            continue
        m = _PRESTADOR_RE.match(l)
        if m:
            prestadores.append({
                'nombre': _titulo(m.group('nombre')),
                'atencion': _ATENCION[m.group('tipo')],
                'telefono': _limpio(m.group('telefono')),
                'direccion': _limpio(m.group('direccion')).rstrip(' ,'),
            })
            continue
        m = _FARMACIA_RE.match(l)
        if m:
            farmacias.append({'nombre': _titulo(m.group('nombre')),
                              'alcance': m.group('alcance').capitalize()})
            continue
        sobrantes.append(l)

    # Preguntas frecuentes y notas: párrafos con frases (no listas de nombres sueltos).
    preguntas = []
    for parrafo in '\n'.join(sobrantes).split('\n\n'):
        p = _limpio(parrafo)
        if not p:
            continue
        m = _PREGUNTA_RE.search(p)
        if m:
            preguntas.append({'pregunta': m.group('pregunta').strip(),
                              'respuesta': _limpio(m.group('respuesta'))[:LARGO_NOTA]})
        elif len(p) > 40 and re.search(r'[a-záéíóúñ]{3,}', p):
            notas.append(p[:LARGO_NOTA] + ('…' if len(p) > LARGO_NOTA else ''))

    prestadores = _priorizar_ciudad(tema, prestadores)
    return {
        'tipo': 'conocimiento',
        'tema': tema,
        'aseguradora': ', '.join(dict.fromkeys(aseguradoras)),
        'prestadores': prestadores[:MAX_PRESTADORES],
        'mas_prestadores': max(0, len(prestadores) - MAX_PRESTADORES),
        'farmacias': farmacias[:MAX_FARMACIAS],
        'preguntas': preguntas[:MAX_PREGUNTAS],
        'notas': [] if (prestadores or farmacias or preguntas) and len(notas) > 1 else notas[:MAX_NOTAS],
    }
