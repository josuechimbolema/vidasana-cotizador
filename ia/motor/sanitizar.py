# -*- coding: utf-8 -*-
"""Saneo de la pregunta del cliente antes de entrar al motor.

El chat es público (clientes finales, sin login): llegan pegados de HTML,
caracteres de control, espacios de ancho cero (que rompen los regex de
saludos/meta y ensucian el RAG de aprendizaje) y payloads de prompt injection
maquillados con formato. Se limpia el FORMATO, no el contenido: el texto que
queda es lo que el cliente quiso escribir. Portado de backmanageria
(motor_moodle/sanitizar.py).
"""

import re
import unicodedata

_TAG_RE = re.compile(r'<[^>]{0,200}>')
_ESPACIOS_RE = re.compile(r'[ \t\f\v]+')
_SALTOS_RE = re.compile(r'\n{3,}')


def sanitizar_entrada(texto, max_chars=1000):
    """Texto plano, sin HTML ni caracteres invisibles, colapsado y truncado."""
    if not texto:
        return ''
    texto = _TAG_RE.sub(' ', str(texto))
    # Fuera caracteres de control (Cc) y de formato invisible (Cf: zero-width,
    # bidi overrides…), conservando saltos de línea y tabs legítimos.
    texto = ''.join(
        ch for ch in texto
        if ch in '\n\t' or unicodedata.category(ch) not in ('Cc', 'Cf'))
    texto = _ESPACIOS_RE.sub(' ', texto)
    texto = _SALTOS_RE.sub('\n\n', texto)
    return texto.strip()[:max_chars]


# ---------------------------------------------------------------------------
# Saneo de lo que se GUARDA en trazas (metadatos del consumo). Portado de
# backmanageria (agents_ai/texto_seguro.py, 2026-09-24).
# ---------------------------------------------------------------------------

# Postgres rechaza NUL (U+0000) en text y en jsonb; los sustitutos sueltos
# rompen al serializar. Los LLM emiten NUL de vez en cuando en respuestas
# largas y la fila de consumo se perdía (registrar_consumo nunca lanza).
_PROHIBIDOS = re.compile('[\x00\ud800-\udfff]')

_BEARER = re.compile(r'(?i)\b(Bearer\s+)[A-Za-z0-9._\-]{8,}')
_CLAVE_VALOR = re.compile(
    r'(?i)\b((?:token|api[_-]?key|apikey|secret|password|contrasena|contraseña)'
    r'\s*[=:]\s*["\']?)[A-Za-z0-9._\-]{8,}')
_CLAVES_SUELTAS = re.compile(r'\bsk-[A-Za-z0-9_\-]{16,}|\bAIza[0-9A-Za-z_\-]{20,}|\b[a-f0-9]{32}\b')
_CORREO = re.compile(r'\b[\w.+-]+@([\w-]+\.)+[\w-]{2,}\b')
_TELEFONO = re.compile(r'(?<![\w/$])\+?\d[\d\s().-]{7,}\d(?![\w/])')
_CAMPOS_SECRETOS = re.compile(
    r'(?i)(authorization|cookie|password|passwd|contrasena|contraseña|secret|'
    r'api[_-]?key|apikey|access[_-]?token|refresh[_-]?token|^token$|^key$)')
_URL_LOG = re.compile(r'https?://[^\s<>"\']+', re.IGNORECASE)
_UUID_TRAZA = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$')


def _url_sin_secretos(coincidencia):
    from urllib.parse import urlsplit, urlunsplit
    try:
        partes = urlsplit(coincidencia.group(0))
        return urlunsplit((partes.scheme, partes.netloc.rsplit('@', 1)[-1], partes.path, '', ''))
    except ValueError:
        return '[url]'


def sin_nulos(valor):
    """Copia de `valor` sin los caracteres que Postgres no acepta (recorre dict/list)."""
    if isinstance(valor, str):
        return _PROHIBIDOS.sub('', valor)
    if isinstance(valor, dict):
        return {k: sin_nulos(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [sin_nulos(v) for v in valor]
    return valor


def sin_secretos(valor):
    """Copia de `valor` con claves de API, tokens, correos y teléfonos/cédulas
    enmascarados — para trazas (metadatos del consumo: pregunta, respuesta,
    prompt_sistema). No toca montos con $ ni ids."""
    if isinstance(valor, str):
        texto = _URL_LOG.sub(_url_sin_secretos, valor)
        texto = _BEARER.sub(r'\1[secreto]', texto)
        texto = _CLAVE_VALOR.sub(r'\1[secreto]', texto)
        texto = _CLAVES_SUELTAS.sub('[secreto]', texto)
        texto = _CORREO.sub('[correo]', texto)
        return _TELEFONO.sub('[teléfono]', texto)
    if isinstance(valor, dict):
        return {k: (v if k == 'traza_id' and isinstance(v, str) and _UUID_TRAZA.fullmatch(v)
                    else '[secreto]' if _CAMPOS_SECRETOS.search(str(k)) else sin_secretos(v))
                for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [sin_secretos(v) for v in valor]
    return valor
