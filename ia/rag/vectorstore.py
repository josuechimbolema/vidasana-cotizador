# -*- coding: utf-8 -*-
"""Manejo de vector stores FAISS de los RAGs por aseguradora.

Construcción (documentos → chunks → embeddings → FAISS en disco), carga con
cache LRU por proceso y alta incremental de pares pregunta→respuesta aprendidos
por feedback (👍 del cliente).
"""

import logging
import os
import threading
import functools
import tempfile
import shutil
from collections import OrderedDict

logger = logging.getLogger(__name__)

from django.conf import settings

from ia.rag.indices import bloqueo_indice, publicar_faiss
from ia.providers import get_provider
from ia.rag.constantes import BM25_RATIO_MIN, RRF_K, RRF_MIN_TRAS_UMBRAL, SCORE_MIN_SEMANTICO

CHUNK_SIZE = 1200
CHUNK_OVERLAP = 150

# Cache LRU de FAISS por proceso — keyed por path, invalidado por mtime.
_FAISS_CACHE_MAX = 16
_faiss_cache = OrderedDict()
_cache_lock = threading.Lock()

# Cache del EMBEDDING DE LA CONSULTA: el contexto multi-RAG (tenant + N
# aseguradoras + general) embebía la misma pregunta N veces por turno — N-1
# llamadas de red al proveedor y N-1 filas de consumo de más. Clave por
# (modelo, base_url, consulta): el vector es el mismo para cualquier RAG que
# use ese modelo, sin importar con qué key se pague. LRU corto: un turno.
_QUERY_EMB_CACHE_MAX = 32
_query_emb_cache = OrderedDict()
_query_emb_lock = threading.Lock()


def embedding_query_cacheado(embeddings, query):
    """Vector de `query` con el embedder dado, reutilizado dentro del proceso
    mientras la consulta sea idéntica. Nunca lanza distinto de lo que lanzaría
    `embed_query`."""
    clave = (getattr(embeddings, 'model', '') or '',
             str(getattr(embeddings, 'openai_api_base', '') or getattr(embeddings, 'base_url', '') or ''),
             query)
    with _query_emb_lock:
        vec = _query_emb_cache.get(clave)
        if vec is not None:
            _query_emb_cache.move_to_end(clave)
            return vec
    vec = embeddings.embed_query(query)
    # LangChain devuelve solo el vector; el uso del SDK no llega al llamador.
    # Registrar la consulta que realmente salió a red, nunca un acierto del LRU.
    # Se identifica como estimación para no confundirla con tokens facturados.
    try:
        from ia.operacion.trazabilidad import datos_traza_actual
        from ia.models import CredencialIA
        from ia.consumo.registro import registrar_consumo
        from ia.providers import PROVEEDOR_ID_TO_NAME
        from seguridad.models import Empresa
        modelo = getattr(embeddings, 'model', '') or ''
        secreto = getattr(embeddings, 'openai_api_key', None)
        llave = secreto.get_secret_value() if hasattr(secreto, 'get_secret_value') else str(secreto or '')
        credencial = CredencialIA.objects.filter(status=True, api_key=llave).first() if llave else None
        proveedor = PROVEEDOR_ID_TO_NAME.get(credencial.proveedor) if credencial else None
        if not proveedor:
            proveedor = 'gemini' if modelo.startswith('gemini-embedding') else 'openai' if modelo.startswith('text-embedding') else 'central'
        empresa_id = datos_traza_actual().get('empresa_id')
        empresa = Empresa.objects.filter(pk=empresa_id).first() if empresa_id else None
        registrar_consumo(empresa=empresa, origen='embedding', tokens_entrada=max(1, (len(query)+3)//4),
            tokens_salida=0, modelo=modelo, proveedor=proveedor, credencial=credencial,
            metadatos={'tokens_estimados': True, 'medicion_uso': 'caracteres_divididos_4',
                       'modo': 'embedding_consulta', 'cache_hit': False})
    except Exception:
        logger.exception('No se pudo registrar la estimación del embedding de consulta.')
    with _query_emb_lock:
        _query_emb_cache[clave] = vec
        while len(_query_emb_cache) > _QUERY_EMB_CACHE_MAX:
            _query_emb_cache.popitem(last=False)
    return vec


def base_dir_vectorstores():
    path = os.path.join(settings.MEDIA_ROOT, 'cotizacion_ia', 'vectorstores')
    os.makedirs(path, exist_ok=True)
    return path


def _escritura_indice(construccion=False):
    """Serializa las modificaciones de un mismo RAG entre workers."""
    def decorar(funcion):
        @functools.wraps(funcion)
        def ejecutar(self, *args, **kwargs):
            if construccion:
                nombre = args[1] if len(args) > 1 else kwargs['nombre_directorio']
                ruta = os.path.join(base_dir_vectorstores(), nombre)
            else:
                ruta = args[0] if args else kwargs['vector_path']
            with bloqueo_indice(ruta, escritor=True):
                return funcion(self, *args, **kwargs)
        return ejecutar
    return decorar


def get_vectorstore_cached(path, embeddings):
    """Carga un FAISS desde disco con cache LRU basado en mtime del índice."""
    from langchain_community.vectorstores import FAISS

    index_file = os.path.join(path, 'index.faiss')
    try:
        mtime = os.path.getmtime(index_file)
    except OSError:
        return None

    # Double-checked locking (portado de backmanageria): la CARGA del índice —
    # I/O pesado de disco — corre FUERA del lock. Antes `load_local` se hacía
    # con el lock tomado y bloqueaba a TODOS los hilos del worker (incluidos los
    # que solo leían el cache de chunks/BM25, que comparten este mismo lock).
    # Costo aceptado: dos requests simultáneos del mismo path sin cachear pueden
    # cargarlo en paralelo una vez; gana el segundo en escribir y no pasa nada.
    with _cache_lock:
        cached = _faiss_cache.get(path)
        if cached is not None and cached[0] == mtime:
            _faiss_cache.move_to_end(path)
            return cached[1]

    vs = FAISS.load_local(path, embeddings, allow_dangerous_deserialization=True)

    with _cache_lock:
        cached = _faiss_cache.get(path)
        if cached is not None and cached[0] == mtime:
            _faiss_cache.move_to_end(path)
            return cached[1]  # otro hilo ganó la carrera: usar el suyo
        _faiss_cache[path] = (mtime, vs)
        _faiss_cache.move_to_end(path)
        while len(_faiss_cache) > _FAISS_CACHE_MAX:
            _faiss_cache.popitem(last=False)
    return vs


def _es_unitario(vector, tolerancia=0.02):
    """¿El embedder devuelve vectores normalizados? Gemini y OpenAI sí; Ollama
    (nomic, bge…) y otros compatibles, no siempre."""
    try:
        return abs(_math.sqrt(sum(x * x for x in vector)) - 1.0) <= tolerancia
    except Exception:
        return True


def _relevancia_por_coseno(vs, vector, k):
    """[(doc, relevancia)] con la MISMA escala que la relevancia de LangChain sobre
    vectores unitarios (1 - distancia/√2), pero calculada desde el coseno real.

    La relevancia por defecto de FAISS supone vectores normalizados: con un embedder
    que no los normaliza el puntaje no significa nada, SCORE_MIN_SEMANTICO descartaba
    fragmentos buenos y, con IA_RAG_ABSTENCION, el contexto quedaba vacío. Aquí se
    leen los vectores del índice (plano: IndexFlatL2, el que arma LangChain) y se
    convierte el coseno: distancia unitaria = √(2 - 2·cos)."""
    import numpy as np
    consulta = np.asarray([vector], dtype='float32')
    _distancias, indices = vs.index.search(consulta, k)
    norma_q = float(np.linalg.norm(consulta[0])) or 1.0
    salida = []
    for i in indices[0]:
        if i < 0:
            continue
        doc = vs.docstore.search(vs.index_to_docstore_id[int(i)])
        if doc is None or isinstance(doc, str):
            continue
        v = vs.index.reconstruct(int(i))
        norma_v = float(np.linalg.norm(v)) or 1.0
        coseno = float(np.dot(consulta[0], v)) / (norma_q * norma_v)
        salida.append((doc, 1.0 - _math.sqrt(max(0.0, 2.0 - 2.0 * coseno)) / _math.sqrt(2.0)))
    return salida


def invalidate_vectorstore_cache(path):
    with _cache_lock:
        _faiss_cache.pop(path, None)


# ---------------------------------------------------------------------------
# Firma del índice semántico (embeddings.json junto al FAISS).
#
# Dos modelos de embeddings con la MISMA dimensión devuelven vecinos sin
# sentido sin lanzar ningún error — el fallo es silencioso. La firma graba con
# qué modelo se construyó el FAISS; si el que consulta es otro, se ignora el
# índice semántico (BM25 sigue) y se deja log para el admin. Portado de
# backmanageria (vectorstore/firma.py). Stores sin firma (construidos antes de
# esto) se tratan como compatibles.
# ---------------------------------------------------------------------------
FIRMA_FILENAME = 'embeddings.json'


def escribir_firma(vector_path, modelo):
    try:
        with open(os.path.join(vector_path, FIRMA_FILENAME), 'w') as f:
            _json.dump({'modelo': modelo or ''}, f)
    except OSError as e:
        logger.warning('No se pudo escribir la firma de %s: %s', vector_path, e)


def firma_compatible(vector_path, modelo):
    """(compatible, modelo_del_indice). Sin firma ⇒ compatible."""
    try:
        with open(os.path.join(vector_path, FIRMA_FILENAME)) as f:
            guardado = (_json.load(f) or {}).get('modelo') or ''
    except (OSError, ValueError):
        return True, ''
    if not guardado or not modelo:
        return True, guardado
    return guardado == modelo, guardado


# ---------------------------------------------------------------------------
# Índice de TEXTO local (chunks.jsonl + búsqueda BM25 en Python puro).
# NO necesita IA ni keys: leer tablas/documentos y buscarlos es gratis.
# Los embeddings/FAISS son una MEJORA opcional (búsqueda semántica) encima.
# ---------------------------------------------------------------------------
import json as _json
import math as _math
import re as _re
import unicodedata as _unicodedata

CHUNKS_FILENAME = 'chunks.jsonl'
_chunks_cache = OrderedDict()  # path -> (mtime, chunks)
_CHUNKS_CACHE_MAX = 24


def guardar_chunks(vector_path, docs, agregar=False):
    """Persiste los fragmentos como JSONL (repositorio local, sin IA)."""
    os.makedirs(vector_path, exist_ok=True)
    ruta = os.path.join(vector_path, CHUNKS_FILENAME)
    temporal = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=vector_path,
                                         prefix='.chunks-', delete=False) as archivo:
            temporal = archivo.name
            if agregar and os.path.exists(ruta):
                with open(ruta, encoding='utf-8') as anterior:
                    shutil.copyfileobj(anterior, archivo)
            for d in docs:
                archivo.write(_json.dumps({'c': d.page_content, 'm': d.metadata or {}},
                                          ensure_ascii=False) + '\n')
        # NamedTemporaryFile crea en 0600: el worker (www-data) no podría leerlo
        # si lo escribió un comando de root.
        os.chmod(temporal, 0o664)
        os.replace(temporal, ruta)
    finally:
        if temporal and os.path.exists(temporal):
            os.remove(temporal)
    with _cache_lock:
        _chunks_cache.pop(vector_path, None)
    return ruta


def cargar_chunks(vector_path):
    """Lee los fragmentos del índice de texto (con cache por mtime)."""
    ruta = os.path.join(vector_path, CHUNKS_FILENAME)
    try:
        mtime = os.path.getmtime(ruta)
    except OSError:
        return []
    with _cache_lock:
        cached = _chunks_cache.get(vector_path)
        if cached is not None and cached[0] == mtime:
            return cached[1]
    chunks = []
    with open(ruta, encoding='utf-8') as f:
        for linea in f:
            try:
                chunk = _json.loads(linea)
                if conocimiento_publicable(chunk.get('m') or {}):
                    chunks.append(chunk)
            except ValueError:
                continue
    with _cache_lock:
        _chunks_cache[vector_path] = (mtime, chunks)
        while len(_chunks_cache) > _CHUNKS_CACHE_MAX:
            _chunks_cache.popitem(last=False)
    return chunks


def conocimiento_publicable(metadata):
    """Los votos antiguos no equivalen a una aprobación editorial del RAG."""
    if metadata.get('tipo') == 'editorial':
        from ia.models import ConocimientoEditorialIA
        from core.custom_middleware import get_current_request
        request = get_current_request()
        if request is not None:
            aprobados = getattr(request, '_ia_editorial_aprobados', None)
            if aprobados is None:
                aprobados = dict(ConocimientoEditorialIA.objects.filter(status=True, estado='aprobado').values_list('pk', 'revision'))
                request._ia_editorial_aprobados = aprobados
            return metadata.get('editorial_id') in aprobados and aprobados[metadata['editorial_id']] == metadata.get('revision')
        return ConocimientoEditorialIA.objects.filter(pk=metadata.get('editorial_id'),
            revision=metadata.get('revision'), status=True, estado='aprobado').exists()
    return metadata.get('tipo') != 'qa_feedback' or metadata.get('aprobado_editorial') is True


def _sin_tildes(texto):
    """Minúsculas y sin acentos. `sección` y `seccion`, `médica` y `medica`,
    `cirugía` y `cirugia` tienen que puntuar igual: los documentos de las
    aseguradoras vienen bien acentuados y el cliente escribe sin tildes desde
    el celular, así que el término coincidente se perdía en el BM25."""
    plano = _unicodedata.normalize('NFKD', (texto or '').lower())
    return plano.encode('ascii', 'ignore').decode('ascii')


def _tokenizar(texto):
    # Índice y consulta pasan por acá: cambiar la normalización NO obliga a
    # reindexar (el índice invertido se arma en memoria desde chunks.jsonl).
    return [t for t in _re.findall(r'[a-z0-9]+', _sin_tildes(texto)) if len(t) > 2]


# Stopwords ES para la CONSULTA BM25 (portado de backmanageria). Solo se filtra
# la consulta, no el índice: las palabras vacías de la pregunta ("qué cubre para
# los casos de...") inflaban el score de fragmentos que solo comparten muletillas.
# El índice queda igual (el idf ya castiga términos frecuentes); esto quita el
# ruido de raíz sin re-indexar nada.
# Se normalizan igual que los tokens: si quedaran acentuadas, 'qué' o 'cómo'
# nunca coincidirían con el token ya sin tildes y volverían a colarse al ranking.
_STOPWORDS_ES = frozenset(_sin_tildes(_p) for _p in (
    'que', 'qué', 'los', 'las', 'del', 'con', 'por', 'para', 'una', 'uno',
    'unos', 'unas', 'este', 'esta', 'estos', 'estas', 'ese', 'esa', 'esos',
    'esas', 'como', 'cómo', 'cuando', 'cuándo', 'donde', 'dónde', 'cual',
    'cuál', 'cuales', 'cuáles', 'quien', 'quién', 'pero', 'mas', 'más',
    'muy', 'son', 'ser', 'está', 'esta', 'están', 'hay', 'fue', 'sus',
    'les', 'nos', 'mis', 'tus', 'ellos', 'ellas', 'usted', 'ustedes',
    'tengo', 'tiene', 'tienen', 'puedo', 'puede', 'pueden', 'quiero',
    'quisiera', 'sobre', 'entre', 'hasta', 'desde', 'también', 'tambien',
    'porque', 'entonces', 'ahora', 'algo', 'algún', 'alguna', 'todo',
    'toda', 'todos', 'todas', 'otro', 'otra', 'otros', 'otras', 'sea',
    'ver', 'hace', 'hacer', 'decir', 'dime', 'sabes', 'saber', 'favor',
))


def _terminos_consulta(query):
    """Tokens de la consulta sin stopwords; si el filtro vaciara la consulta
    ("¿qué es esto?") se conservan los originales — mejor ruido que nada."""
    terminos = _tokenizar(query)
    filtrados = [t for t in terminos if t not in _STOPWORDS_ES]
    return filtrados or terminos


# Índice invertido BM25 por RAG, cacheado por mtime del chunks.jsonl.
# ANTES se retokenizaba el corpus ENTERO en cada pregunta (O(N) de CPU dentro
# del request del cliente, ~5 RAGs por turno). Ahora se tokeniza una sola vez
# por versión del archivo y la consulta solo recorre los postings de sus
# términos.
_bm25_cache = OrderedDict()  # vector_path -> (mtime, indice)
_BM25_CACHE_MAX = 24


def _indice_bm25(vector_path):
    """Devuelve el índice invertido del RAG (o None si no hay fragmentos)."""
    ruta = os.path.join(vector_path, CHUNKS_FILENAME)
    try:
        mtime = os.path.getmtime(ruta)
    except OSError:
        return None

    with _cache_lock:
        cached = _bm25_cache.get(vector_path)
        if cached is not None and cached[0] == mtime:
            _bm25_cache.move_to_end(vector_path)
            return cached[1]

    chunks = cargar_chunks(vector_path)
    if not chunks:
        return None

    postings, longitudes = {}, []
    for idx, ch in enumerate(chunks):
        tokens = _tokenizar(ch.get('c'))
        longitudes.append(len(tokens) or 1)
        frecuencias = {}
        for token in tokens:
            frecuencias[token] = frecuencias.get(token, 0) + 1
        for token, tf in frecuencias.items():
            postings.setdefault(token, []).append((idx, tf))

    indice = {
        'postings': postings,
        'longitudes': longitudes,
        'n': len(chunks),
        'promedio': (sum(longitudes) / float(len(longitudes))) if longitudes else 1.0,
        'textos': [ch.get('c') or '' for ch in chunks],
    }
    with _cache_lock:
        _bm25_cache[vector_path] = (mtime, indice)
        _bm25_cache.move_to_end(vector_path)
        while len(_bm25_cache) > _BM25_CACHE_MAX:
            _bm25_cache.popitem(last=False)
    return indice


def buscar_bm25_puntuado(vector_path, query, k=4, solo=None):
    """BM25 sobre el índice invertido. Devuelve [(texto, puntaje)] ordenado.
    `solo`: conjunto de índices de fragmentos admitidos (búsqueda acotada)."""
    indice = _indice_bm25(vector_path)
    if indice is None:
        return []
    terminos = _terminos_consulta(query)
    if not terminos:
        return []

    n, promedio = indice['n'], indice['promedio'] or 1.0
    longitudes, postings = indice['longitudes'], indice['postings']
    acumulado = {}
    for termino in set(terminos):
        lista = postings.get(termino)
        if not lista:
            continue
        df = len(lista)
        idf = _math.log(1 + (n - df + 0.5) / (df + 0.5))
        for idx, tf in lista:
            if solo is not None and idx not in solo:
                continue
            norma = 0.25 + 0.75 * (longitudes[idx] / promedio)
            acumulado[idx] = acumulado.get(idx, 0.0) + idf * (tf * 2.2) / (tf + 1.2 * norma)

    if not acumulado:
        return []
    mejores = sorted(acumulado.items(), key=lambda par: par[1], reverse=True)

    # Corte por ruido: un fragmento muy por debajo del mejor no aporta nada.
    tope = mejores[0][1]
    minimo = tope * BM25_RATIO_MIN
    return [(indice['textos'][idx], puntaje) for idx, puntaje in mejores[:k]
            if puntaje >= minimo]


def buscar_bm25(vector_path, query, k=4):
    """Compatibilidad: solo los textos, sin puntajes."""
    return [texto for texto, _ in buscar_bm25_puntuado(vector_path, query, k=k)]


def candidatos_por_tokens(vector_path, texto, limite=200):
    """Índices de fragmentos que comparten al menos un token con `texto`,
    ordenados por cantidad de tokens compartidos.

    Sirve para prefiltrar barreduras que antes recorrían el RAG entero (p.ej.
    el cache de respuestas aprendidas): un fragmento sin tokens en común no
    puede tener similitud > 0, así que ni se mira."""
    indice = _indice_bm25(vector_path)
    if indice is None:
        return []
    terminos = set(_tokenizar(texto))
    if not terminos:
        return []
    compartidos = {}
    for termino in terminos:
        for idx, _tf in indice['postings'].get(termino, ()):
            compartidos[idx] = compartidos.get(idx, 0) + 1
    mejores = sorted(compartidos.items(), key=lambda par: par[1], reverse=True)
    return [idx for idx, _ in mejores[:limite]]


def _fusionar_rrf(*listas):
    """Reciprocal Rank Fusion: score(d) = Σ 1/(RRF_K + rank).

    Premia al fragmento bien rankeado en VARIAS listas por encima del que solo
    lidera una. Reemplaza la concatenación FAISS→BM25 con dedup por string,
    que dejaba entrar el top-1 léxico aunque fuera irrelevante."""
    puntajes, orden = {}, []
    for lista in listas:
        for rank, texto in enumerate(lista, start=1):
            if not texto:
                continue
            if texto not in puntajes:
                puntajes[texto] = 0.0
                orden.append(texto)
            puntajes[texto] += 1.0 / (RRF_K + rank)
    orden.sort(key=lambda t: puntajes[t], reverse=True)
    return orden


# Dedup de CASI-duplicados por Jaccard (portado de backmanageria, umbral 0.90):
# el mismo párrafo con distinto formato (re-indexado, versión vieja del PDF,
# Q&A aprendido que repite el documento) entraba dos veces al contexto y pagaba
# tokens dobles. El dedup exacto por string del RRF no lo atrapaba.
DEDUP_JACCARD_UMBRAL = 0.90


def _dedup_jaccard(textos, umbral=DEDUP_JACCARD_UMBRAL):
    """Filtra textos casi idénticos conservando el mejor rankeado. Nunca deja
    MENOS resultados de los que había si todo resultó duplicado entre sí."""
    unicos, conjuntos = [], []
    for texto in textos:
        tokens = frozenset(_tokenizar(texto))
        if not tokens:
            continue
        es_dup = any(
            len(tokens & previo) / float(len(tokens | previo) or 1) >= umbral
            for previo in conjuntos)
        if not es_dup:
            unicos.append(texto)
            conjuntos.append(tokens)
    return unicos or textos


_metas_cache = OrderedDict()  # vector_path -> (id de la lista de chunks, {texto: metadata})
MAX_CHARS_ETIQUETA = 80


def _metas(vector_path):
    """{texto del fragmento: [metadatas]}, cacheado mientras no cambien los chunks.
    Es lista porque varios productos comparten fragmentos idénticos (misma
    cobertura redactada igual): quedarse con uno solo etiquetaba mal."""
    chunks = cargar_chunks(vector_path)
    with _cache_lock:
        cached = _metas_cache.get(vector_path)
        if cached is not None and cached[0] is chunks:
            return cached[1]
    mapa = {}
    for c in chunks:
        if c.get('c'):
            mapa.setdefault(c['c'].strip(), []).append(c.get('m') or {})
    with _cache_lock:
        _metas_cache[vector_path] = (chunks, mapa)
        while len(_metas_cache) > _CHUNKS_CACHE_MAX:
            _metas_cache.popitem(last=False)
    return mapa


def productos_de(vector_path, texto):
    """Ids de EmpresaProducto de las fichas de catálogo que contienen este fragmento
    (vacío si el fragmento no es de una ficha de producto)."""
    return {_producto_id(m) for m in (_metas(vector_path).get((texto or '').strip()) or [])} - {None}


def fuentes_de(vector_path, textos):
    """[(texto, descripcion del documento, página | None)] de los fragmentos
    encontrados, para citar de dónde sale cada dato."""
    metas = _metas(vector_path)
    salida = []
    for t in textos:
        m = (metas.get(t.strip()) or [{}])[0]
        salida.append((t, m.get('descripcion') or '', m.get('pagina')))
    return salida


def _producto_id(metadata):
    try:
        return int((metadata or {}).get('producto_id'))
    except (TypeError, ValueError):
        return None


def _etiqueta(metadatas, nombres_productos=None, preferidos=()):
    """Origen legible de un fragmento (lista de metadatas si su texto se repite en
    varios documentos/productos), o None si su texto ya lo dice. Con texto
    compartido gana el producto cotizado (`preferidos`) y se nombran hasta dos."""
    metadatas = metadatas if isinstance(metadatas, list) else [metadatas or {}]
    descripciones = [d for d in (_descripcion(m) for m in metadatas) if d]
    if descripciones:
        return 'Documento: %s' % ' / '.join(sorted(set(descripciones)))[:MAX_CHARS_ETIQUETA]
    ids = [i for i in (_producto_id(m) for m in metadatas) if i is not None]
    if ids and nombres_productos:
        ids = sorted(set(ids), key=lambda i: (i not in preferidos, i))
        nombres = [str(nombres_productos[i]) for i in ids if i in nombres_productos][:2]
        if nombres:
            return 'Producto: %s' % ' / '.join(nombres)[:MAX_CHARS_ETIQUETA * 2]
    if any((m or {}).get('tipo') == 'comparativa' for m in metadatas):
        return 'Comparativa general de la aseguradora'
    return None


def etiquetar_fragmentos(vector_path, textos, nombres_productos=None, preferidos=()):
    """Antepone "[Documento: …]" / "[Producto: …]" a cada fragmento según su
    origen. Sin esto el LLM no sabía de qué plan o producto era una fila suelta
    (p. ej. "Cirugía plástica reconstructiva $1.000,00" o la continuación de la
    ficha de un producto) y no podía cumplir la regla de no usar la cifra de
    otro plan. `nombres_productos`: {producto_id: nombre}. Nunca lanza."""
    try:
        metas = _metas(vector_path)
    except Exception:
        return textos
    res = []
    for t in textos:
        etiqueta = _etiqueta(metas.get(t.strip()) or [], nombres_productos, preferidos)
        res.append('[%s]\n%s' % (etiqueta, t) if etiqueta else t)
    return res


PRIORIDAD_K = 2   # fragmentos de los planes/productos cotizados que van primero


def _tokens_nombre(texto):
    """'Predilecto 20.000' y 'PREDILECTO 20000' → {'predilecto', '20000'}."""
    return set(_sin_tildes(str(texto or '')).lower().replace('.', '').replace(',', '').split())


def _descripcion(metadata):
    return ' '.join(str((metadata or {}).get('descripcion') or '').split())


def descripciones_de_planes(vector_path, planes):
    """Descripciones de los documentos del RAG que corresponden a esos planes: todas
    las palabras del nombre del plan están en la descripción del documento
    ("Único 10.000" ↔ "producto unico 10000"). No hay FK documento→plan."""
    buscados = [t for t in (_tokens_nombre(p) for p in (planes or ())) if t]
    if not buscados:
        return set()
    return {d for d in {_descripcion(c.get('m')) for c in cargar_chunks(vector_path)} if d and
            any(t <= _tokens_nombre(d) for t in buscados)}


def buscar_en_documentos(vector_path, query, descripciones=(), k=PRIORIDAD_K, manager=None, productos=()):
    """Búsqueda híbrida (BM25 + semántica si hay `manager`) SOLO dentro de los
    fragmentos de esos documentos (`descripciones`) o productos (`productos`,
    ids del catálogo). Nunca lanza."""
    descripciones, productos = set(descripciones or ()), set(productos or ())

    def admitido(metadata):
        return _descripcion(metadata) in descripciones or _producto_id(metadata) in productos
    try:
        chunks = cargar_chunks(vector_path)
        solo = {i for i, c in enumerate(chunks) if admitido(c.get('m'))}
        if not solo:
            return []
        lexicos = [t for t, _ in buscar_bm25_puntuado(vector_path, query, k=k, solo=solo)]
        semanticos = []
        if manager is not None and manager.embeddings is not None:
            vs = manager.cargar(vector_path)
            if vs is not None:
                vector = embedding_query_cacheado(manager.embeddings, query)
                docs = vs.similarity_search_by_vector(vector, k=k, fetch_k=vs.index.ntotal, filter=admitido)
                semanticos = [d.page_content for d in docs if conocimiento_publicable(d.metadata or {})]
        if semanticos and lexicos:
            return _dedup_jaccard(_fusionar_rrf(semanticos, lexicos))[:k]
        return _dedup_jaccard(semanticos or lexicos)[:k]
    except Exception:
        return []


def buscar_conocimiento(vector_path, query, k=4, proveedor=None, api_key=None,
                        umbral=None, base_url=None, etiquetar=False, planes=None, productos=None,
                        prioridad_k=PRIORIDAD_K):
    """Búsqueda híbrida en un RAG: BM25 local SIEMPRE (gratis) + semántica FAISS
    si hay key de embeddings, fusionadas por RRF y depuradas de casi-duplicados.

    `umbral` (0..1) descarta fragmentos semánticos flojos; por defecto usa
    SCORE_MIN_SEMANTICO. `etiquetar`: antepone el documento de origen (para el
    contexto del chat). `planes`: nombres de los planes cotizados; lo mejor de
    SUS documentos va primero (antes una pregunta traía la tabla de otro plan y
    no la del cotizado). `productos`: {producto_id: nombre} de los productos
    cotizados (vehículos): sus fichas van primero y nombran el producto.
    Devuelve lista de textos."""
    semanticos, manager = [], None
    if api_key:
        try:
            manager = VectorStoreManagerCotizacion(proveedor, api_key, base_url=base_url)
            docs = manager.buscar(vector_path, query, k=k, umbral=umbral)
            semanticos = [d.page_content for d in docs]
        except Exception as e:
            # Sin búsqueda semántica la respuesta sale igual (BM25); que quede rastro.
            logger.warning('Búsqueda semántica falló en %s; queda BM25: %s', vector_path, e)
    lexicos = buscar_bm25(vector_path, query, k=k)
    if not semanticos:
        resultado = _dedup_jaccard(lexicos)[:k]
    elif not lexicos:
        resultado = _dedup_jaccard(semanticos)[:k]
    else:
        resultado = _dedup_jaccard(_fusionar_rrf(semanticos, lexicos))[:k]
    # Segunda pasada por sinónimos del ramo SOLO si esto vino casi vacío
    # (ver `funciones/lexico.py`): el cliente dice "franquicia" y el
    # condicionado dice "deducible". No cuesta tokens y no pisa lo encontrado.
    from ia.rag.lexico import completar_por_sinonimos
    resultado = completar_por_sinonimos(vector_path, query, resultado, k)
    descripciones = descripciones_de_planes(vector_path, planes) if planes else set()
    if descripciones or productos:
        primeros = buscar_en_documentos(vector_path, query, descripciones, k=prioridad_k, manager=manager,
                                        productos=set(productos or ()))
        vistos = {t.strip() for t in primeros}
        resultado = primeros + [t for t in resultado if t.strip() not in vistos]
    if not etiquetar:
        return resultado
    # Fichas de catálogo presentes (cotizadas o no): cada una con su nombre.
    nombres = _nombres_productos(vector_path, resultado)
    nombres.update(productos or {})
    return etiquetar_fragmentos(vector_path, resultado, nombres, preferidos=set(productos or ()))


def _nombres_productos(vector_path, textos):
    """{producto_id: nombre} de las fichas de catálogo presentes en `textos`."""
    try:
        metas = _metas(vector_path)
        ids = {_producto_id(m) for t in textos for m in (metas.get(t.strip()) or [])} - {None}
        if not ids:
            return {}
        from seguridad.models import EmpresaProducto
        return dict(EmpresaProducto.objects.filter(pk__in=ids).values_list('pk', 'nombre'))
    except Exception:
        return {}


def _chunk_semantico_activo():
    try:
        from ia.operacion.flags import flag_activo
        return flag_activo('IA_CHUNK_SEMANTICO', '0')
    except Exception:
        return False


class VectorStoreManagerCotizacion:
    """Construye y consulta el índice de un RAG.

    SIN key de embeddings: solo índice de texto (chunks + BM25) — gratis.
    CON key: además el índice semántico FAISS (mejor recuperación)."""

    error_embeddings = ''   # motivo si la vectorización falló (índice solo-texto)
    # Caracteres realmente enviados al proveedor de embeddings en la última
    # construcción. Es la base para poder cobrar ese consumo: hasta ahora los
    # embeddings se registraban con 0 tokens y su gasto no aparecía en ningún
    # reporte, pese a que el proveedor sí los factura.
    chars_embebidos = 0
    # Modelo real de embeddings usado (gemini-embedding-001, text-embedding-3-small…),
    # para que el consumo se tarife con el precio correcto en vez del genérico.
    modelo_embeddings = ''

    def __init__(self, proveedor=None, apikey=None, base_url=None):
        if apikey:
            self._provider_obj = get_provider(proveedor)
            # `base_url` es obligatorio en la práctica para Ollama/gateways: sin
            # él se apunta al servidor por defecto y la vectorización da 404.
            from ia.embeddings import modelo_para
            self.embeddings = self._provider_obj.get_embeddings(apikey, base_url=base_url,
                                                                modelo=modelo_para(apikey))
            self.modelo_embeddings = getattr(self.embeddings, 'model', '') or ''
        else:
            self._provider_obj = None
            self.embeddings = None
            self.modelo_embeddings = ''

    @property
    def nombre_proveedor(self):
        """Código del proveedor de embeddings ('gemini', 'openai'…), el mismo que usa el
        resto del consumo; 'local' si solo hay índice de texto."""
        return getattr(self._provider_obj, 'name', '') or 'local'

    # -- construcción -------------------------------------------------------

    def _splitter(self):
        from langchain_text_splitters import RecursiveCharacterTextSplitter
        return RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)

    def _trocear(self, docs, semantico=False):
        """Fragmenta `docs`. Con `semantico` y el flag IA_CHUNK_SEMANTICO
        encendido, corta por los títulos del documento (cláusulas, exclusiones…)
        y cae al splitter clásico si el documento no tiene estructura."""
        splitter = self._splitter()
        if not semantico or not _chunk_semantico_activo():
            return splitter.split_documents(docs)
        from ia.rag.chunk_semantico import trocear_semantico
        salida = []
        for doc in docs:
            partes = None
            try:
                partes = trocear_semantico(doc.page_content, doc.metadata, splitter, CHUNK_SIZE)
            except Exception as e:
                logger.warning('chunk_semantico falló, se usa el corte clásico: %s', e)
            if partes:
                for parte in partes:
                    parte.metadata['chunker'] = 'semantico'
                salida.extend(partes)
            else:
                salida.extend(splitter.split_documents([doc]))
        return salida

    def docs_desde_pdf_por_pagina(self, file_path, metadata=None):
        """PDF fragmentado conservando la PÁGINA de cada fragmento (metadata
        `pagina`), para poder citar "documento, pág. N". Usa pypdf página por
        página; si el PDF no trae texto (escaneado), cae a docs_desde_archivo
        (Tika, sin página)."""
        from langchain_core.documents import Document
        docs = []
        try:
            from pypdf import PdfReader
            for numero, pagina in enumerate(PdfReader(file_path).pages, 1):
                texto = (pagina.extract_text() or '').strip()
                if texto:
                    docs.append(Document(page_content=texto, metadata=dict(metadata or {}, pagina=numero)))
        except Exception:
            docs = []
        if not docs:
            return self.docs_desde_archivo(file_path, metadata=metadata)
        return self._trocear_pdf(docs)

    def docs_desde_texto(self, texto, metadata=None, semantico=False):
        """`semantico=True` solo para material del admin (texto pegado); el
        catálogo armado por código NO debe pasar por el corte por títulos."""
        from langchain_core.documents import Document
        doc = Document(page_content=texto, metadata=metadata or {})
        return self._trocear([doc], semantico=semantico)

    def docs_desde_archivo(self, file_path, metadata=None):
        """Extrae y fragmenta un PDF/CSV/XLSX/TXT.

        PDFs: primero Tika (mismo motor que los PDF de cotización — mejor
        extracción en PDFs escaneados/complejos); si Tika no responde, cae a
        pypdf. XLSX vía pandas (sin `unstructured`)."""
        ext = os.path.splitext(file_path)[1].lower()
        if ext == '.pdf':
            docs = self._docs_desde_pdf(file_path)
        elif ext == '.csv':
            from langchain_community.document_loaders import CSVLoader
            docs = CSVLoader(file_path, encoding='utf-8').load()
        elif ext == '.xlsx':
            docs = self._docs_desde_xlsx(file_path)
        elif ext == '.txt':
            from langchain_core.documents import Document
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                docs = [Document(page_content=f.read(), metadata={})]
        else:
            raise ValueError('Formato de archivo no soportado: %s' % ext)

        for d in docs:
            d.metadata.update(metadata or {})
        if ext == '.pdf':
            return self._trocear_pdf(docs)
        # TXT es documento del admin → corte por títulos (si el flag está
        # encendido). CSV/XLSX ya vienen por fila/hoja.
        return self._trocear(docs, semantico=ext == '.txt')

    def _trocear_pdf(self, docs):
        """PDF (condicionados, a veces escaneados): limpia el ruido de OCR antes de
        trocear y descarta los fragmentos sin contenido (ia/rag/limpieza.py)."""
        from ia.rag import limpieza
        if not limpieza.activo():
            return self._trocear(docs, semantico=True)
        largo = 0
        for d in docs:
            largo += len(d.page_content or '')
            d.page_content = limpieza.limpiar(d.page_content)
        docs = [d for d in docs if (d.page_content or '').strip()]
        return limpieza.filtrar_fragmentos(self._trocear(docs, semantico=True), largo)

    @staticmethod
    def _docs_desde_pdf(file_path):
        from langchain_core.documents import Document
        try:
            from ia.rag.tika import extraer_texto_pdf_tika_desde_path
            texto = extraer_texto_pdf_tika_desde_path(file_path)
        except Exception:
            texto = ''
        if texto:
            return [Document(page_content=texto, metadata={'extractor': 'tika'})]
        from langchain_community.document_loaders import PyPDFLoader
        return PyPDFLoader(file_path).load()

    @staticmethod
    def _docs_desde_xlsx(file_path):
        import pandas as pd
        from langchain_core.documents import Document
        docs = []
        hojas = pd.read_excel(file_path, sheet_name=None, dtype=str)
        for nombre_hoja, df in hojas.items():
            df = df.fillna('')
            lineas = []
            for _, fila in df.iterrows():
                celdas = ['%s: %s' % (col, val) for col, val in fila.items() if str(val).strip()]
                if celdas:
                    lineas.append(' | '.join(celdas))
            if lineas:
                docs.append(Document(
                    page_content='Hoja: %s\n%s' % (nombre_hoja, '\n'.join(lineas)),
                    metadata={'hoja': nombre_hoja},
                ))
        return docs

    @_escritura_indice(construccion=True)
    def construir_y_guardar(self, docs, nombre_directorio):
        """Guarda SIEMPRE el índice de texto (chunks.jsonl, sin IA) y, si hay key
        de embeddings, también el índice semántico FAISS. Devuelve (path, total).

        Si la vectorización falla (proveedor caído, endpoint sin embeddings, key
        vencida) NO se pierde la construcción: el índice de texto ya quedó en
        disco y el RAG funciona con BM25. El motivo queda en
        `self.error_embeddings` para que la pantalla lo informe. Antes cualquier
        404 del proveedor tiraba abajo el RAG completo, dejando al asistente sin
        conocimiento en vez de con conocimiento a medias."""
        vector_path = os.path.join(base_dir_vectorstores(), nombre_directorio)
        guardar_chunks(vector_path, docs)
        self.error_embeddings = ''
        self.chars_embebidos = 0
        if self.embeddings is not None:
            try:
                # El import va DENTRO del try a propósito: si el entorno no tiene
                # faiss/langchain, el RAG igual queda usable en modo texto.
                from langchain_community.vectorstores import FAISS
                vs = FAISS.from_documents(docs, self.embeddings)
                publicar_faiss(vs, vector_path, lambda: escribir_firma(vector_path, self.modelo_embeddings))
                invalidate_vectorstore_cache(vector_path)
                # Sólo se contabiliza si la vectorización llegó al final. Si
                # revienta a mitad no sabemos cuánto alcanzó a procesar el
                # proveedor, y es preferible no registrar nada a inventar cifra.
                self.chars_embebidos = sum(
                    len(getattr(d, 'page_content', '') or '') for d in docs)
            except Exception as e:
                self.error_embeddings = str(e)[:500]
                # El FAISS viejo (de otro modelo de embeddings) ya no corresponde
                # a estos chunks: se descarta para no mezclar conocimiento.
                self._descartar_faiss(vector_path)
        return vector_path, len(docs)

    @staticmethod
    def _descartar_faiss(vector_path):
        with bloqueo_indice(vector_path):
            for nombre in ('index.faiss', 'index.pkl'):
                try:
                    os.remove(os.path.join(vector_path, nombre))
                except OSError:
                    pass
        invalidate_vectorstore_cache(vector_path)

    # -- consulta ------------------------------------------------------------

    def cargar(self, vector_path):
        if self.embeddings is None or not vector_path or not os.path.exists(vector_path):
            return None
        with bloqueo_indice(vector_path, lectura=True):
            ok, guardado = firma_compatible(vector_path, self.modelo_embeddings)
            if not ok:
                # Consultar con un modelo distinto al que construyó el índice da
                # vecinos aleatorios sin error — mejor caer a BM25 y avisar.
                logger.warning(
                    'FAISS de %s construido con %s pero consultado con %s: se ignora el '
                    'índice semántico (queda BM25). Reconstruir el RAG lo arregla.',
                    vector_path, guardado, self.modelo_embeddings)
                return None
            return get_vectorstore_cached(vector_path, self.embeddings)

    def buscar(self, vector_path, query, k=4, umbral=None):
        """Búsqueda MMR (balance relevancia/diversidad) con puerta de relevancia.

        MMR da diversidad pero NO filtra: devuelve los top-k aunque no tengan
        nada que ver. Con `umbral` > 0 se cruza contra los puntajes de
        similitud y se descarta lo flojo. Si la puerta dejaría el contexto casi
        vacío se ignora — mejor un fragmento flojo que ninguno."""
        vs = self.cargar(vector_path)
        if vs is None:
            return []
        # Se embebe la consulta UNA vez (y cacheada por turno) y se busca por
        # vector: antes MMR + puntajes embebían la misma pregunta dos veces por
        # RAG, y el turno consulta hasta 3+ RAGs con la misma pregunta.
        try:
            vector = embedding_query_cacheado(self.embeddings, query)
        except Exception:
            vector = None
        if vector is None:
            docs = vs.max_marginal_relevance_search(query, k=k, fetch_k=k * 4, lambda_mult=0.5)
        else:
            docs = vs.max_marginal_relevance_search_by_vector(
                vector, k=k, fetch_k=k * 4, lambda_mult=0.5)

        docs = [d for d in docs if conocimiento_publicable(d.metadata or {})]
        umbral = SCORE_MIN_SEMANTICO if umbral is None else umbral
        if not umbral or not docs:
            return docs
        try:
            if vector is None:
                puntuados = vs.similarity_search_with_relevance_scores(query, k=k * 4)
            elif not _es_unitario(vector):
                puntuados = _relevancia_por_coseno(vs, vector, k * 4)
            else:
                fn_relevancia = vs._select_relevance_score_fn()
                puntuados = [(d, fn_relevancia(score)) for d, score in
                             vs.similarity_search_with_score_by_vector(vector, k=k * 4)]
        except Exception:
            return docs
        admitidos = {d.page_content for d, score in puntuados if score is not None and score >= umbral}
        filtrados = [d for d in docs if d.page_content in admitidos]
        if len(filtrados) >= RRF_MIN_TRAS_UMBRAL:
            return filtrados
        # ABSTENCIÓN (CRAG, flag IA_RAG_ABSTENCION): si casi nada supera el
        # umbral, con el flag encendido se devuelve SOLO lo que pasó (puede ser
        # nada) en vez de reinyectar los fragmentos flojos. Es el opuesto del
        # default histórico ("mejor un fragmento flojo que ninguno") — se
        # enciende midiendo, porque cambia el tono de las respuestas sin datos.
        from ia.operacion.flags import flag_activo
        if flag_activo('IA_RAG_ABSTENCION'):
            return filtrados
        return docs

    # -- aprendizaje incremental ----------------------------------------------

    @_escritura_indice()
    def agregar_documentos(self, vector_path, docs):
        """Agrega fragmentos a un índice existente (o lo crea): índice de texto
        siempre; FAISS solo si hay key de embeddings."""
        self._sumar_documentos(vector_path, docs)
        return len(docs)

    def _sumar_documentos(self, vector_path, docs):
        """FAISS primero y el texto después: si el embedding falla no queda texto
        sin vector (la idempotencia mira chunks.jsonl y nunca reintentaría)."""
        self.chars_embebidos = 0
        if self.embeddings is not None:
            from langchain_community.vectorstores import FAISS
            index_file = os.path.join(vector_path, 'index.faiss')
            ok, guardado = firma_compatible(vector_path, self.modelo_embeddings)
            if os.path.exists(index_file) and not ok:
                # Mezclar vectores de dos modelos deja el índice sin sentido.
                logger.warning(
                    'FAISS de %s construido con %s; no se suman vectores de %s. '
                    'Reconstruir el RAG lo arregla.', vector_path, guardado, self.modelo_embeddings)
            else:
                if os.path.exists(index_file):
                    vs = FAISS.load_local(vector_path, self.embeddings,
                                          allow_dangerous_deserialization=True)
                    vs.add_documents(docs)
                else:
                    vs = FAISS.from_documents(docs, self.embeddings)
                publicar_faiss(vs, vector_path,
                               lambda: escribir_firma(vector_path, self.modelo_embeddings))
                self.chars_embebidos = sum(len(getattr(d, 'page_content', '') or '') for d in docs)
        guardar_chunks(vector_path, docs, agregar=True)
        invalidate_vectorstore_cache(vector_path)

    @_escritura_indice()
    def agregar_qa(self, vector_path, pregunta, respuesta, metadata=None):
        """Agrega un par pregunta→respuesta al RAG (aprendizaje cross-tenant).

        Siempre al índice de texto; al FAISS solo si hay key de embeddings."""
        from langchain_core.documents import Document

        texto = 'Pregunta frecuente de clientes: %s\nRespuesta validada: %s' % (
            pregunta.strip(), respuesta.strip())
        doc = Document(page_content=texto, metadata=dict(metadata or {}, tipo='qa_feedback'))
        docs = self._splitter().split_documents([doc])

        self._sumar_documentos(vector_path, docs)
        return True
