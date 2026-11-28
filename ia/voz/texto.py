# -*- coding: utf-8 -*-
"""Utilidades de texto de la voz.

- Leer JSON enviado por el navegador sin reventar.
- Comparar lo que el navegador manda a leer con lo que el asistente dijo. El
  navegador limpia cada frase antes de leerla (`hablable()` en chatbot-voz.js:
  sin markdown, viñetas, emojis ni URLs); `normalizar_para_comparar` deja los
  dos lados iguales: minúsculas, solo palabras de letras o dígitos y un espacio
  entre ellas.
"""
import json
import re

_URL = re.compile(r'(https?://|www\.)\S+', re.IGNORECASE)
_PALABRA = re.compile(r'[^\W_]+', re.UNICODE)


def json_o_vacio(valor):
    try:
        dato = json.loads(valor or '{}')
        return dato if isinstance(dato, dict) else {}
    except (TypeError, ValueError):
        return {}


def normalizar_para_comparar(texto):
    """"**Plan Magno** — $80 👍 (https://x.com)" → "plan magno 80"."""
    return ' '.join(_PALABRA.findall(_URL.sub(' ', texto or '').lower()))
