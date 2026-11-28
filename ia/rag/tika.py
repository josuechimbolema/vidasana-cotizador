# -*- coding: utf-8 -*-
"""Extracción de texto de los PDFs de la cotización vía Apache Tika Server.

Cuando el cliente abre la ventana del chat, si los planes de su cotización ya
tienen PDF generado (`pdf_zurich_generado`, `pdf_aig`), se extrae el texto UNA
sola vez por conversación (queda cacheado en `ConversacionIACotizacion.contexto_pdf`)
para enriquecer el contexto del asistente. Si Tika no responde, el chat sigue
funcionando solo con el contexto dinámico + RAG.

La URL de Tika se resuelve en get_tika_url() (constantes): Configuración del
Sistema (tab "Configuración IA") → credenciales.json ("TIKA_URL") → default.
"""

import logging
import re

from ia.red.http import solicitar_http

from ia.red.urls import get_tika_url

logger = logging.getLogger(__name__)

TIKA_TIMEOUT_SEGUNDOS = 20
TIKA_TIMEOUT_OCR_SEGUNDOS = 120  # el OCR de Tesseract es lento en pólizas largas
MAX_CHARS_POR_PDF = 4000
MAX_CHARS_TOTAL_PDFS = 9000

# Un PDF "de texto" real nunca devuelve tan poco POR PÁGINA: por debajo se asume
# PDF ESCANEADO (imagen) y se reintenta con OCR. Umbral portado de backmanageria,
# ahora por página: un condicionado escaneado con pie de página de texto en cada
# hoja pasaba el umbral absoluto y nunca iba a OCR.
MIN_CHARS_SIN_OCR = 80
_PAGINA_RE = re.compile(rb'/Type\s*/Page(?![A-Za-z])')


def estado_tika():
    """Ping al servidor Tika (GET /version): ¿la lectura de PDFs está operativa?
    dict {result, mensaje}."""
    url = get_tika_url()
    if not url:
        return {'result': False,
                'mensaje': 'La URL de Tika no está configurada. Regístrela en '
                           'IA Administrador → Parámetros IA.'}
    try:
        resp = solicitar_http('GET', url + '/version', timeout=8)
        if resp.status_code == 200:
            return {'result': True, 'mensaje': 'Tika ACTIVO en %s — %s' % (
                url, (resp.text or '').strip()[:80])}
        return {'result': False, 'mensaje': 'Tika respondió HTTP %s en %s' % (resp.status_code, url)}
    except Exception as ex:
        return {'result': False, 'mensaje': 'Tika NO responde en %s: %s' % (url, ex)}


def _tika_url():
    return get_tika_url()


def _tika_pdf_bytes(contenido, max_chars, nombre='', forzar_ocr=False):
    """PUT /tika (API estándar) sobre bytes de un PDF. '' si Tika no responde."""
    return (_tika_pdf_completo(contenido, nombre, forzar_ocr) or '')[:max_chars]


def _tika_pdf_completo(contenido, nombre='', forzar_ocr=False):
    """Texto completo (sin recortar) del PDF, '' si Tika respondió sin texto y None
    si Tika no respondió: un PDF que es solo imagen también da '' y es justo el
    que necesita OCR, así que no se puede confundir con la caída de Tika.

    `forzar_ocr` agrega `X-Tika-PDFOcrStrategy: ocr_and_text` (requiere Tesseract
    en la imagen de Tika; si no está, el header se ignora sin romper)."""
    url = _tika_url()
    if not url or not contenido:
        return None
    headers = {'Accept': 'text/plain', 'Content-Type': 'application/pdf'}
    if forzar_ocr:
        headers['X-Tika-PDFOcrStrategy'] = 'ocr_and_text'
        headers['X-Tika-OCRLanguage'] = 'spa+eng'
    try:
        resp = solicitar_http('PUT',
            url + '/tika', data=contenido, headers=headers,
            timeout=TIKA_TIMEOUT_OCR_SEGUNDOS if forzar_ocr else TIKA_TIMEOUT_SEGUNDOS,
        )
        if resp.status_code != 200:
            logger.warning('Tika HTTP %s para %s', resp.status_code, nombre)
            return None
        # Tika responde `text/plain` SIN charset y su salida SIEMPRE es UTF-8.
        # requests, siguiendo la regla del RFC 2616 para text/*, cae entonces a
        # ISO-8859-1 y `resp.text` devuelve mojibake ('aÃ©rea' por 'aérea').
        # Ese texto corrupto terminaba embebido en los RAG y en el contexto del
        # chat. Forzamos UTF-8 salvo que el header declare explícitamente otro.
        if 'charset=' not in (resp.headers.get('Content-Type') or '').lower():
            resp.encoding = 'utf-8'
        return (resp.text or '').strip()
    except Exception as e:
        logger.warning('Tika no disponible (%s): %s', url, e)
        return None


def paginas_pdf(contenido):
    """Páginas del PDF contadas en los bytes (1 si no se pueden contar: PDFs con los
    objetos comprimidos no las exponen)."""
    try:
        return max(1, len(_PAGINA_RE.findall(contenido or b'')))
    except Exception:
        return 1


def _tika_con_ocr_fallback(contenido, max_chars, nombre=''):
    """Tika normal; si el texto sale casi vacío para las páginas que tiene (PDF
    escaneado), reintenta con OCR y se queda con el resultado más largo. No
    reintenta si Tika directamente no respondió: la segunda pasada solo sumaría
    otra espera."""
    texto = _tika_pdf_completo(contenido, nombre)
    if texto is None:
        return ''
    paginas = paginas_pdf(contenido)
    if len(texto) < MIN_CHARS_SIN_OCR * paginas:
        logger.info('PDF %s con %s chars de texto en %s páginas: se asume escaneado, reintento con OCR',
                    nombre, len(texto), paginas)
        con_ocr = _tika_pdf_completo(contenido, nombre, forzar_ocr=True) or ''
        if len(con_ocr) > len(texto):
            texto = con_ocr
    return texto[:max_chars]


def extraer_texto_pdf_tika_desde_bytes(contenido, max_chars=MAX_CHARS_POR_PDF, nombre=''):
    """Extrae texto plano de un PDF ya leído en memoria (bytes) vía Tika.

    Pensado para la extracción de datos de importación (pólizas/cotizaciones),
    donde el PDF llega en el request y se necesita el texto COMPLETO (max_chars
    grande) para que el LLM lo estructure. Las pólizas ESCANEADAS (texto casi
    vacío) se reintentan con OCR. '' si Tika no responde."""
    return _tika_con_ocr_fallback(contenido, max_chars, nombre)


def extraer_texto_pdf_tika(file_field, max_chars=MAX_CHARS_POR_PDF):
    """Extrae texto plano de un FileField PDF vía Tika."""
    if not file_field:
        return ''
    try:
        file_field.open('rb')
        contenido = file_field.read()
        file_field.close()
    except Exception as e:
        logger.warning('No se pudo leer %s: %s', getattr(file_field, 'name', ''), e)
        return ''
    return _tika_pdf_bytes(contenido, max_chars, getattr(file_field, 'name', ''))


def extraer_texto_pdf_tika_desde_path(file_path, max_chars=300000):
    """Extrae texto de un PDF en disco vía Tika (para documentos de RAG —
    condiciones generales largas, sin el cap chico del contexto de chat).
    Documentos escaneados se reintentan con OCR."""
    try:
        with open(file_path, 'rb') as f:
            contenido = f.read()
    except OSError as e:
        logger.warning('No se pudo leer %s: %s', file_path, e)
        return ''
    return _tika_con_ocr_fallback(contenido, max_chars, file_path)


def construir_contexto_pdfs(conversacion):
    """Extrae (una sola vez) el texto de los PDFs de los planes de la cotización.

    Un fallo no marca el PDF como procesado. Los reintentos se espacian cinco
    minutos y se evita ejecutar dos extracciones para la misma conversación.
    """
    if conversacion.contexto_pdf_procesado:
        return conversacion.contexto_pdf

    from django.core.cache import caches
    cache = caches['general']
    llave = 'ia:tika:contexto:%s' % conversacion.pk
    if not cache.add(llave, True, timeout=300):
        return conversacion.contexto_pdf or ''

    partes = []
    fallos = False
    try:
        detalles = conversacion.cotizacion.cotizaciondetalle_set.all()
        for det in detalles:
            for campo in ('pdf_zurich_generado', 'pdf_aig'):
                archivo = getattr(det, campo, None)
                if not archivo:
                    continue
                texto = extraer_texto_pdf_tika(archivo)
                if texto:
                    partes.append('## PDF del plan %s (%s) ##\n%s' % (
                        det.get_producto_nombre() or det.tipo_plan, det.nombre_api, texto))
                else:
                    fallos = True
            if sum(len(p) for p in partes) >= MAX_CHARS_TOTAL_PDFS:
                break
    except Exception as e:
        fallos = True
        from ia.funciones.registros import registrar_log_ia
        registrar_log_ia('tika', 'Error extrayendo PDFs de cotización %s: %s' % (
            conversacion.cotizacion_id, e), empresa=conversacion.empresa, nivel='warning')

    texto_total = '\n\n'.join(partes)[:MAX_CHARS_TOTAL_PDFS]
    conversacion.contexto_pdf = texto_total
    conversacion.contexto_pdf_procesado = not fallos
    conversacion.save(update_fields=['contexto_pdf', 'contexto_pdf_procesado'])
    return texto_total
