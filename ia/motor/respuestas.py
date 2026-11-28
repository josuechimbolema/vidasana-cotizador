# -*- coding: utf-8 -*-
"""Lectura de las respuestas de un LLM (común a todos los agentes)."""
import json
import logging
import re

logger = logging.getLogger(__name__)


def _cerrar_json_truncado(texto):
    """Cierra un JSON cortado a mitad conservando los objetos ya completos.

    Corta en el último ``}`` completo y cierra los corchetes/llaves que quedaron
    abiertos. Si ese corte cayó dentro de una cadena, prueba con el ``}``
    anterior (hasta 20 intentos) antes de rendirse.
    """
    intentos = 0
    fin = texto.rfind('}')
    while fin != -1 and intentos < 20:
        recorte = texto[:fin + 1]
        pila, en_cadena, escape = [], False, False
        for ch in recorte:
            if escape:
                escape = False
                continue
            if en_cadena:
                if ch == '\\':
                    escape = True
                elif ch == '"':
                    en_cadena = False
                continue
            if ch == '"':
                en_cadena = True
            elif ch in '{[':
                pila.append(ch)
            elif ch in '}]' and pila:
                pila.pop()
        if not en_cadena:
            cierre = ''.join(']' if c == '[' else '}' for c in reversed(pila))
            try:
                return json.loads(recorte + cierre)
            except ValueError:
                pass
        intentos += 1
        fin = texto.rfind('}', 0, fin)
    raise ValueError('la respuesta no contiene JSON válido')


def json_de_respuesta(texto):
    """Convierte la respuesta del LLM en un objeto Python.

    Tolera lo típico de los LLM: envoltorio ```json ... ```, texto antes/después,
    o el objeto/arreglo suelto. Lanza ValueError si no hay JSON parseable."""
    if not texto:
        raise ValueError('respuesta vacía')
    limpio = texto.strip()
    # Quitar cercas de código ```json ... ``` / ``` ... ```
    if limpio.startswith('```'):
        limpio = re.sub(r'^```[a-zA-Z]*\s*', '', limpio)
        limpio = re.sub(r'\s*```$', '', limpio).strip()
    try:
        return json.loads(limpio)
    except ValueError:
        pass
    # Último recurso: recortar al primer bloque {...} o [...] balanceado por extremos.
    inicio = min([i for i in (limpio.find('{'), limpio.find('[')) if i != -1] or [-1])
    fin = max(limpio.rfind('}'), limpio.rfind(']'))
    if inicio != -1 and fin != -1 and fin > inicio:
        try:
            return json.loads(limpio[inicio:fin + 1])
        except ValueError:
            pass
    # Respuesta cortada por el tope de tokens de salida (típico en flotas de
    # cientos de vehículos): se rescatan los elementos completos en vez de
    # perder la lectura entera. El llamador marca el resultado como truncado.
    if inicio != -1:
        datos = _cerrar_json_truncado(limpio[inicio:])
        # Marca para que la pantalla avise que faltan ítems por revisar.
        if isinstance(datos, dict):
            datos['_truncado'] = True
        logger.warning('Extracción: la respuesta del LLM venía cortada; se rescataron '
                       'los elementos completos y se marcó como truncada.')
        return datos
    raise ValueError('la respuesta no contiene JSON válido')
