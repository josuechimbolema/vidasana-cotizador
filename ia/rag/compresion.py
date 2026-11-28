# -*- coding: utf-8 -*-
"""Compresión EXTRACTIVA de los fragmentos del RAG (flag IA_RAG_COMPRESION).

Portado de backmanageria (rag_core._comprimir_chunk): de cada fragmento se
conservan solo las oraciones con overlap léxico contra la pregunta MÁS una
vecina de cada lado (contexto local), con `…` en los saltos. Deliberadamente
conservador — ante la duda, el fragmento viaja completo:

  - fragmento corto (≤ MIN_CHARS_PARA_COMPRIMIR) → intacto;
  - menos de 4 oraciones → intacto;
  - ninguna oración puntúa contra la pregunta → intacto;
  - el recorte quedaría demasiado chico (< MIN_CHARS_RESULTADO) → intacto.

Solo aplica al contexto de CHAT (donde el fragmento es apoyo); nunca a flujos
que redactan contenido a partir del documento.
"""
import re

MIN_CHARS_PARA_COMPRIMIR = 600
MIN_ORACIONES = 4
MIN_CHARS_RESULTADO = 120

_SEPARADOR_ORACIONES = re.compile(r'(?<=[.!?])\s+|\n{2,}')
_RE_TOKEN = re.compile(r'[a-záéíóúñü0-9]+')


def _tokens(texto):
    return {t for t in _RE_TOKEN.findall((texto or '').lower()) if len(t) > 2}


def comprimir_fragmento(texto, pregunta):
    """Versión comprimida del fragmento orientada a la pregunta, o el texto
    original si no conviene comprimir. Nunca lanza."""
    try:
        texto = texto or ''
        if len(texto) <= MIN_CHARS_PARA_COMPRIMIR:
            return texto
        oraciones = [o for o in _SEPARADOR_ORACIONES.split(texto) if o.strip()]
        if len(oraciones) < MIN_ORACIONES:
            return texto

        tokens_pregunta = _tokens(pregunta)
        if not tokens_pregunta:
            return texto
        elegidas = set()
        for i, oracion in enumerate(oraciones):
            if tokens_pregunta & _tokens(oracion):
                # La oración que puntúa + una vecina de cada lado: sin las
                # vecinas, la oración suelta pierde el antecedente ("este
                # deducible", "dicha cobertura") y confunde más de lo que ahorra.
                elegidas.update(j for j in (i - 1, i, i + 1)
                                if 0 <= j < len(oraciones))
        if not elegidas:
            return texto
        elegidas.add(0)  # la oración 0 suele traer el título/encabezado del tema

        partes, anterior = [], None
        for i in sorted(elegidas):
            if anterior is not None and i > anterior + 1:
                partes.append('…')
            partes.append(oraciones[i].strip())
            anterior = i
        resultado = ' '.join(partes)
        if len(resultado) < MIN_CHARS_RESULTADO or len(resultado) >= len(texto):
            return texto
        return resultado
    except Exception:
        return texto
