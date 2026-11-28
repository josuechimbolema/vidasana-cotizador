# -*- coding: utf-8 -*-
"""Caché de respuestas COMPLETAS por similitud (0 tokens de LLM).

Portado de backmanageria (`motor_moodle/cache_semantico.py`) y backmanagercne
(`cne/funciones_preguntas.py`), 2026-09-24. En cne las preguntas repetidas con
otras palabras eran más de la mitad del gasto ("¿cómo ingreso?" 1.095 veces al
modelo); con la caché por similitud el 20% de los turnos sale sin LLM.

Qué agrega sobre lo que ya había:
- La caché exacta (`_cache_key_respuesta`) solo pega si la pregunta es idéntica
  y en la MISMA cotización.
- La fuente de verdad (`fuente_verdad.py`) solo sirve respuestas con 👍, y los
  clientes casi nunca marcan 👍.
Esta capa guarda automáticamente las respuestas de CONOCIMIENTO GENERAL ("¿qué
es el deducible?", "¿qué cubre la asistencia en viaje de X?") y las sirve a
otra pregunta equivalente de otra cotización con las mismas aseguradoras.

Guardas (un seguro no admite "respuesta parecida"):
- Alcance = ramo + aseguradoras de la cotización + SELLO del conocimiento (la
  última `rag_actualizado_en` de los RAGs del ramo): reconstruir o alimentar un
  RAG invalida toda la caché del ramo sin tocar nada.
- Solo turnos limpios: primera pregunta, o pregunta larga (seguimiento de al
  menos MAX_CHARS_SEGUIMIENTO caracteres) que se entiende sola: sin deícticos
  ("eso", "el anterior"), sin conector de arranque ("y…", "pero…") y sin
  referencias personales ("mi carro", "mi hijo").
- Solo respuestas SIN DÍGITOS (ni montos, ni porcentajes, ni edades: dependen
  del plan y del cliente) y sin marcas temporales ("faltan", "vence", "hoy").
- Match en dos pasos: candidato léxico (Dice sobre términos sin stopwords,
  mismos números en ambas preguntas) y confirmación semántica (coseno ≥0,96,
  calibrado en cne: paráfrasis 0,972–0,984, intención distinta 0,960). Sin
  embeddings solo se acepta un match léxico casi exacto.

Las entradas guardan texto; el vector de cada pregunta va aparte, en la misma
caché compartida (`ia_csem_vec:*`, float16), así la confirmación no vuelve a pagar
el embedding de las candidatas en cada worker (antes: hasta 3 embeddings por
búsqueda, porque el LRU es por proceso). Guardar toma un candado corto: dos turnos
a la vez ya no se pisan la lista. `estadisticas()` cuenta consultas, aciertos y
guardados por día para medir antes de encenderlo en todos lados.

Interruptor `IA_CACHE_SEMANTICO` (default '0', nace apagado: medir con los
metadatos `cache_semantico` del consumo antes de encenderlo en todos lados).
"""

import base64
import hashlib
import logging
import math
import re
import struct
import time

logger = logging.getLogger(__name__)

FLAG = 'IA_CACHE_SEMANTICO'
TTL_SEGUNDOS = 7 * 24 * 3600
MAX_ENTRADAS = 120
UMBRAL_CANDIDATO = 0.60      # Dice léxico para considerar una entrada
UMBRAL_LEXICO_SOLO = 0.85    # sin embeddings, el léxico tiene que ser casi exacto
UMBRAL_SEMANTICO = 0.96
MIN_CHARS_RESPUESTA = 30
MAX_CHARS_RESPUESTA = 2500
MAX_CHARS_SEGUIMIENTO = 40
TTL_ESTADISTICAS = 40 * 24 * 3600
_CONECTOR_RE = re.compile(r'^\s*(y|e|pero|entonces|o|tambi[eé]n|adem[aá]s)\b', re.IGNORECASE | re.UNICODE)

_DIGITO_RE = re.compile(r'\d')
_NUMERO_RE = re.compile(r'\d+')
_TEMPORAL_RE = re.compile(
    r'\b(hoy|mañana|manana|ayer|esta\s+semana|este\s+mes|faltan?|quedan?|vence|vencid|'
    r'vigente\s+hasta|promoci[oó]n|descuento\s+especial|por\s+tiempo\s+limitado)\b',
    re.IGNORECASE | re.UNICODE)
_DEICTICO_RE = re.compile(
    r'\b(eso|esto|ese|esa|esos|esas|aquel|aquella|anterior|arriba|lo\s+que\s+(dijiste|mencionaste)|'
    r'el\s+primero|el\s+segundo|el\s+tercero|el\s+[uú]ltimo|ese\s+plan|este\s+plan)\b',
    re.IGNORECASE | re.UNICODE)
_PERSONAL_RE = re.compile(
    r'\b(mi|mis|me|m[ií]o|m[ií]a|tengo|soy|nac[ií]|mi\s+(carro|auto|veh[ií]culo|hijo|hija|'
    r'esposa?|esposo|familia|mam[aá]|pap[aá]|cotizaci[oó]n))\b',
    re.IGNORECASE | re.UNICODE)


def activo():
    try:
        from ia.operacion.flags import flag_activo
        return flag_activo(FLAG, '0')
    except Exception:
        return False


def _cache():
    from django.core.cache import caches
    try:
        return caches['general']
    except Exception:
        from django.core.cache import cache
        return cache


def sello_conocimiento(modelo_rag):
    """Última actualización de cualquier RAG del ramo (str). Nunca lanza."""
    try:
        from django.db.models import Max
        valor = modelo_rag.objects.filter(status=True).aggregate(m=Max('rag_actualizado_en'))['m']
        from ia.models import ConocimientoEditorialIA
        from django.db.models import Sum, Count
        editorial = ConocimientoEditorialIA.objects.filter(status=True, estado='aprobado').aggregate(n=Count('id'), r=Sum('revision'), i=Sum('id'))
        return '%s|%s' % (valor.isoformat() if valor else '-', editorial)
    except Exception:
        return '-'


def _huella_prompt(prompt):
    """Cambia con las reglas del prompt del agente: una respuesta guardada con
    reglas viejas no se sirve después de corregirlas."""
    return hashlib.md5((prompt or '').encode('utf-8')).hexdigest()[:10] if prompt else '-'


def clave_alcance(ramo, aseguradoras, sello, prompt=''):
    nombres = ','.join(sorted(set((a or '').strip().lower() for a in (aseguradoras or []))))
    from ia.consumo.tarifas import VERSION
    base = '%s|%s|%s|%s|%s' % (VERSION, ramo, nombres, sello, _huella_prompt(prompt))
    return 'ia_csem_' + hashlib.md5(base.encode('utf-8')).hexdigest()


def _terminos(texto):
    from ia.rag.vectorstore import _terminos_consulta
    return set(_terminos_consulta(texto))


def _dice(a, b):
    if not a or not b:
        return 0.0
    return 2.0 * len(a & b) / float(len(a) + len(b))


def _coseno(u, v):
    num = sum(x * y for x, y in zip(u, v))
    den = math.sqrt(sum(x * x for x in u)) * math.sqrt(sum(y * y for y in v))
    return num / den if den else 0.0


def pregunta_cacheable(pregunta, historial):
    """Turno limpio: la pregunta se entiende sola y no es sobre el cliente. Antes
    solo valía la primera pregunta y la caché casi nunca acertaba; un seguimiento
    largo y autónomo ("¿qué cubre la asistencia en viaje de Zurich?") también vale."""
    texto = (pregunta or '').strip()
    if len(texto) < 8 or _PERSONAL_RE.search(texto):
        return False
    if not historial:
        return True
    return (len(texto) >= MAX_CHARS_SEGUIMIENTO and not _DEICTICO_RE.search(texto)
            and not _CONECTOR_RE.search(texto))


def respuesta_cacheable(respuesta):
    texto = (respuesta or '').strip()
    return (MIN_CHARS_RESPUESTA <= len(texto) <= MAX_CHARS_RESPUESTA
            and not _DIGITO_RE.search(texto) and not _TEMPORAL_RE.search(texto))


def _contar(evento):
    """Suma 1 a `evento` ('consultas', 'aciertos', 'guardados') del día. Nunca lanza."""
    try:
        cache = _cache()
        clave = 'ia_csem_stats:%s:%s' % (time.strftime('%Y%m%d'), evento)
        cache.add(clave, 0, TTL_ESTADISTICAS)
        cache.incr(clave)
    except Exception:
        pass


def estadisticas(dias=7):
    """{'consultas', 'aciertos', 'guardados', 'tasa'} de los últimos `dias`."""
    cache = _cache()
    total = {'consultas': 0, 'aciertos': 0, 'guardados': 0}
    hoy = time.time()
    for n in range(max(1, int(dias))):
        fecha = time.strftime('%Y%m%d', time.localtime(hoy - n * 86400))
        for evento in ('consultas', 'aciertos', 'guardados'):
            try:
                total[evento] += int(cache.get('ia_csem_stats:%s:%s' % (fecha, evento)) or 0)
            except Exception:
                pass
    total['tasa'] = round(100.0 * total['aciertos'] / total['consultas'], 1) if total['consultas'] else 0.0
    return total


def _clave_vector(embeddings, texto):
    modelo = getattr(embeddings, 'model', '') or ''
    return 'ia_csem_vec:%s' % hashlib.md5(('%s|%s' % (modelo, texto)).encode('utf-8')).hexdigest()


def _vector(embeddings, texto):
    """Vector de `texto`, primero desde la caché compartida (float16: la mitad de
    espacio y sin cambio que importe para un coseno >= 0,96)."""
    from ia.rag.vectorstore import embedding_query_cacheado
    cache = _cache()
    clave = _clave_vector(embeddings, texto)
    try:
        crudo = cache.get(clave)
        if crudo:
            datos = base64.b64decode(crudo)
            return list(struct.unpack('<%de' % (len(datos) // 2), datos))
    except Exception:
        pass
    vec = embedding_query_cacheado(embeddings, texto)
    try:
        cache.set(clave, base64.b64encode(struct.pack('<%de' % len(vec), *vec)).decode('ascii'), TTL_SEGUNDOS)
    except Exception:
        pass
    return vec


def buscar(alcance, pregunta, embeddings=None):
    """(respuesta, info) si hay una entrada equivalente en el alcance, o None.
    Nunca lanza."""
    _contar('consultas')
    resultado = _buscar(alcance, pregunta, embeddings)
    if resultado is not None:
        _contar('aciertos')
    return resultado


def _buscar(alcance, pregunta, embeddings):
    try:
        entradas = _cache().get(alcance) or []
        if not entradas:
            return None
        terminos = _terminos(pregunta)
        numeros = set(_NUMERO_RE.findall(pregunta))
        candidatos = []
        for entrada in entradas:
            if set(entrada.get('n') or []) != numeros:
                continue  # "plan 3" ≠ "plan 4"
            score = _dice(terminos, set(entrada.get('t') or []))
            if score >= UMBRAL_CANDIDATO:
                candidatos.append((score, entrada))
        if not candidatos:
            return None
        candidatos.sort(key=lambda par: par[0], reverse=True)

        if embeddings is None:
            score, entrada = candidatos[0]
            if score >= UMBRAL_LEXICO_SOLO:
                return entrada['r'], {'modo': 'lexico', 'lexico': round(score, 3)}
            return None

        vec = _vector(embeddings, pregunta)
        for score, entrada in candidatos[:3]:
            sim = _coseno(vec, _vector(embeddings, entrada['q']))
            if sim >= UMBRAL_SEMANTICO:
                return entrada['r'], {'modo': 'semantico', 'lexico': round(score, 3),
                                      'coseno': round(sim, 4)}
    except Exception as e:
        logger.debug('Caché semántico: búsqueda falló: %s', e)
    return None


def guardar(alcance, pregunta, respuesta, embeddings=None):
    """Agrega la entrada si pasa las guardas. Con `embeddings` deja también el
    vector de la pregunta en la caché compartida (ya está calculado: la búsqueda
    del mismo turno lo pidió). Nunca lanza."""
    if not respuesta_cacheable(respuesta):
        return False
    cache = _cache()
    candado = alcance + ':lock'
    try:
        # Lectura-modificación-escritura de una lista: sin candado, dos turnos a la
        # vez se pisaban y se perdían entradas. Si está tomado, se omite (best effort).
        if not cache.add(candado, 1, 10):
            return False
        try:
            entradas = [e for e in (cache.get(alcance) or [])
                        if (e.get('q') or '').strip().lower() != pregunta.strip().lower()]
            entradas.append({
                'q': pregunta.strip()[:500],
                'r': respuesta.strip(),
                't': sorted(_terminos(pregunta)),
                'n': sorted(set(_NUMERO_RE.findall(pregunta))),
                'ts': int(time.time()),
            })
            cache.set(alcance, entradas[-MAX_ENTRADAS:], TTL_SEGUNDOS)
        finally:
            cache.delete(candado)
        if embeddings is not None:
            _vector(embeddings, pregunta.strip()[:500])
        _contar('guardados')
        return True
    except Exception as e:
        logger.debug('Caché semántico: guardado falló: %s', e)
        return False


def embeddings_del_ramo(modelo_rag):
    """Embedder del RAG general del ramo (el mismo que usa la fuente de verdad),
    o None si no hay key → la caché trabaja solo léxica."""
    try:
        rag = modelo_rag.get_general()
        if rag is None:
            return None
        proveedor, key, url = rag.credenciales_embeddings_completas()
        if not key:
            return None
        from ia.rag.vectorstore import VectorStoreManagerCotizacion
        return VectorStoreManagerCotizacion(proveedor, key, base_url=url).embeddings
    except Exception:
        return None
