# -*- coding: utf-8 -*-
"""Troceo del material del RAG por los TÍTULOS del documento, no por tamaño.

El corte clásico parte cada ~1.200 caracteres: la frontera cae donde cae, y en un
condicionado de póliza eso significa que la mitad de una exclusión queda en un
fragmento y la otra mitad en el siguiente, sin decir de qué cláusula habla. El
retrieval recupera medias ideas y el asistente contesta con medias verdades.

Acá se corta donde corta el documento — sus propios títulos — así un fragmento es
una cláusula completa. Portado de backcotizador (`ia/rag/chunk_semantico.py`,
a su vez de backmanageria) 2026-09-24, con el vocabulario de seguros: cláusula,
artículo, exclusiones, carencias, preexistencias.

Esto NO toca el catálogo (planes, coberturas, tarifas, dental, reglas, histórico):
ese ya sale armado en bloques desde `motores/rag.py`, un bloque por dato. Aplica
solo al material que sube el administrador: condicionados en PDF/TXT y textos
pegados (`docs_desde_archivo` y `docs_desde_texto(..., semantico=True)`).

Interruptor `IA_CHUNK_SEMANTICO` (default '0'). Actúa al INDEXAR: al encenderlo
hay que reconstruir los RAGs para que aplique; medir antes/después con
`python qa_gold_retrieval_ia.py`.

Garantías, para que no rompa nada:

- Documento sin títulos reconocibles (menos de `MIN_TITULOS`) → devuelve None y el
  llamador usa el corte clásico. Nada queda sin indexar ni peor cortado que antes.
- La detección es CONSERVADORA. Un falso positivo solo agrega una frontera de más;
  jamás pierde texto.
- Una sección enana se fusiona con la anterior: fragmentos de dos líneas solo meten
  ruido en el ranking.
- Una sección gigante se re-parte con el splitter clásico, repitiendo su título en
  cada parte, para que ninguna pierda el contexto de a qué cláusula pertenece.
"""
import logging
import re

logger = logging.getLogger(__name__)

MIN_TITULOS = 2
# 120 y no 250 como en el original academico: en un condicionado una exclusion de tres
# lineas ya es un fragmento util, y con el umbral alto se fusionaban todas en una sola
# seccion — el troceo por titulo terminaba devolviendo un unico fragmento y no servia.
MIN_SECCION_CHARS = 120
MAX_TITULO_CHARS = 110

_RE_MD = re.compile(r'^(#{1,4})\s+\S')
_RE_NUM = re.compile(r'^(\d{1,2}(?:\.\d{1,2}){0,3})[.)]?\s+[A-ZÁÉÍÓÚÑÜ]')
_RE_ROTULO = re.compile(
    r'^(cl[aá]usula|art[ií]culo|secci[oó]n|cap[ií]tulo|anexo|ap[eé]ndice|t[ií]tulo|'
    r'literal|numeral)\s+(n[°º.]?\s*)?(\d{1,3}|[ivxlc]{1,6})\b', re.IGNORECASE)
# Encabezados que un condicionado usa sin numerar: son los que más pregunta el cliente.
_RE_SECCION_SEGUROS = re.compile(
    r'^(exclusiones|coberturas?|condiciones\s+(generales|particulares)|beneficios|'
    r'definiciones|glosario|requisitos|vigencia|carencias?|per[ií]odos?\s+de\s+carencia|'
    r'preexistencias?|deducibles?|copagos?|red\s+de\s+prestadores|'
    r'procedimiento\s+de\s+reclamos?|exclusiones\s+generales|'
    r'obligaciones\s+del\s+asegurado)\b', re.IGNORECASE)
_RE_TIENE_LETRAS = re.compile(r'[A-Za-zÁÉÍÓÚÑÜáéíóúñü]')
_RE_MINUSCULAS = re.compile(r'[a-záéíóúñü]')


def nivel_de_titulo(linea):
    """(nivel, texto) si la línea es un título; None si no lo es.

    Nivel menor = más jerárquico: un «CLÁUSULA 3» abre sección madre, un «3.2 …»
    abre subsección.
    """
    linea = (linea or '').strip()
    if not linea or len(linea) > MAX_TITULO_CHARS or '|' in linea:
        return None
    if linea.endswith((',', ';')) or not _RE_TIENE_LETRAS.search(linea):
        return None
    marca = _RE_MD.match(linea)
    if marca:
        return len(marca.group(1)), linea.lstrip('#').strip()
    numerado = _RE_NUM.match(linea)
    if numerado:
        return min(numerado.group(1).count('.') + 2, 4), linea
    if _RE_ROTULO.match(linea) or _RE_SECCION_SEGUROS.match(linea):
        return 1, linea
    # Línea corta EN MAYÚSCULAS: en un condicionado son casi siempre encabezados.
    if len(linea) >= 6 and not _RE_MINUSCULAS.search(linea):
        return 2, linea
    return None


def _secciones_de(texto):
    """[{'ruta', 'texto'}] cortadas por título, o None si el documento no tiene estructura."""
    secciones = [{'ruta': '', 'lineas': []}]
    pila = []
    titulos = 0
    for linea in texto.split('\n'):
        candidato = nivel_de_titulo(linea)
        if candidato is None:
            secciones[-1]['lineas'].append(linea)
            continue
        nivel, rotulo = candidato
        titulos += 1
        while pila and pila[-1][0] >= nivel:
            pila.pop()
        pila.append((nivel, rotulo))
        secciones.append({'ruta': ' › '.join(t for _, t in pila), 'lineas': [linea]})
    if titulos < MIN_TITULOS:
        return None

    armadas = []
    for seccion in secciones:
        cuerpo = '\n'.join(seccion['lineas']).strip()
        if not cuerpo:
            continue
        if armadas and len(cuerpo) < MIN_SECCION_CHARS:
            armadas[-1]['texto'] += '\n\n' + cuerpo
            continue
        armadas.append({'ruta': seccion['ruta'], 'texto': cuerpo})
    return armadas if len(armadas) >= 2 else None


def trocear_semantico(texto, metadata, splitter, chunk_chars):
    """Documentos cortados por título, o None cuando corresponde el corte clásico.

    `splitter` es el del manager (se usa solo para las secciones gigantes) y
    `chunk_chars` su tamaño, para decidir cuándo una sección necesita partirse.
    """
    texto = (texto or '').strip()
    if not texto:
        return None
    secciones = _secciones_de(texto)
    if secciones is None:
        return None

    try:
        from langchain.docstore.document import Document
    except ImportError:
        from langchain_core.documents import Document

    documentos = []
    for seccion in secciones:
        meta = dict(metadata or {})
        if seccion['ruta']:
            meta['titulo_seccion'] = seccion['ruta'][:200]
        if len(seccion['texto']) <= chunk_chars:
            documentos.append(Document(page_content=seccion['texto'], metadata=meta))
            continue
        # Sección gigante: se parte SIN su línea de título — si no, el splitter deja un
        # fragmento que es solo el título y ese compite en el ranking sin decir nada.
        cuerpo = seccion['texto']
        if seccion['ruta']:
            primera, _, resto = cuerpo.partition('\n')
            if nivel_de_titulo(primera) is not None and resto.strip():
                cuerpo = resto.strip()
        for parte in splitter.split_text(cuerpo):
            contenido = ('[%s]\n%s' % (seccion['ruta'], parte)) if seccion['ruta'] else parte
            documentos.append(Document(page_content=contenido, metadata=dict(meta)))

    logger.info('chunk_semantico: %s secciones -> %s fragmentos',
                len(secciones), len(documentos))
    return documentos
