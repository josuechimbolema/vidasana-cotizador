# -*- coding: utf-8 -*-
"""Limpieza del texto de los PDF antes de trocearlo para el índice.

Los condicionados escaneados que devuelve Tika (con o sin OCR) traen ruido: letras
sueltas de los títulos espaciados («C O N D I C I O N E S»), la misma etiqueta
repetida de los formularios y «Página N de M» en cada hoja. Ese ruido gasta
embeddings, infla el BM25 y ocupa el presupuesto de caracteres del contexto.

Portado de backmanagercne (vectorstore/limpieza.py, 104c158) con una diferencia de
dominio: aquí NO se borran filas de números ni valores repetidos, porque en un
condicionado son las tablas de primas, tasas y deducibles. Por lo mismo, un
fragmento se descarta solo si no tiene ni prosa ni cifras.

Dos niveles: `limpiar` borra el ruido dentro del texto y `filtrar_fragmentos`
descarta lo que quedó vacío de contenido; este último solo en documentos largos y
nunca en el primer fragmento. Interruptor: IA_RAG_LIMPIEZA (default '1'; aplica al
reconstruir el RAG).
"""
import re

# 6+ "palabras" de 1-2 letras seguidas (sin dígitos: "10 20 30" es una tabla).
_LETRAS_SUELTAS = re.compile(r'(?:\b[A-ZÁÉÍÓÚÑ]{1,2}\b[ \t]+){5,}[A-ZÁÉÍÓÚÑ]{1,2}\b')
# La misma etiqueta (1 a 3 palabras que empiezan con letra) 3+ veces seguidas.
_REPETIDO = re.compile(r'\b([^\W\d_][^\s]*(?:[ \t]+[^\W\d_][^\s]*){0,2}?)(?:\s+\1\b){2,}')
# Pie o encabezado de paginación en una línea propia.
_PAGINACION = re.compile(r'^[ \t]*(?:p[áa]g(?:ina)?\.?[ \t]*)?\d{1,4}[ \t]*(?:de|/)[ \t]*\d{1,4}[ \t]*$',
                         re.IGNORECASE | re.MULTILINE)
_PALABRA_DE_PROSA = re.compile(r'\b[a-záéíóúñü]{3,}\b')
_CIFRA = re.compile(r'\d+(?:[.,]\d+)?')

MIN_PALABRAS_PROSA = 9
MIN_CIFRAS_TABLA = 6
LARGO_DOCUMENTO = 5000


def activo():
    try:
        from ia.operacion.flags import flag_activo
        return flag_activo('IA_RAG_LIMPIEZA', '1')
    except Exception:
        return True


def limpiar(texto):
    texto = _LETRAS_SUELTAS.sub(' ', texto or '')
    texto = _PAGINACION.sub('', texto)
    for _ in range(2):
        texto = _REPETIDO.sub(r'\1', texto)
    texto = re.sub(r'[ \t]{2,}', ' ', texto)
    return re.sub(r'\n{3,}', '\n\n', texto)


def fragmento_util(texto):
    """Tiene prosa (una cláusula) o cifras suficientes (una tabla)."""
    texto = texto or ''
    return (len(_PALABRA_DE_PROSA.findall(texto)) >= MIN_PALABRAS_PROSA
            or len(_CIFRA.findall(texto)) >= MIN_CIFRAS_TABLA)


def filtrar_fragmentos(docs, largo_original):
    """Quita los fragmentos sin contenido de un documento largo; el primero se queda siempre."""
    if largo_original < LARGO_DOCUMENTO:
        return docs
    return [d for n, d in enumerate(docs) if n == 0 or fragmento_util(d.page_content)]
