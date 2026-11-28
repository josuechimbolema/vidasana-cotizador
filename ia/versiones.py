# -*- coding: utf-8 -*-
"""Versiones de los agentes de IA (núcleo común).

Una versión es un JSON por secciones: {'identidad': {...}, 'voz': {...},
'textos': {...}, 'prompt': {...}, 'parametros': {...}}. Cada agente declara
las suyas en un módulo `versionado.py` registrado en `AGENTES_VERSIONADOS`:

    SECCIONES = (                       # lo editable con el editor genérico
        {'clave': 'textos', 'titulo': 'Textos de la pantalla', 'campos': (
            {'clave': 'hero_titulo', 'etiqueta': 'Título', 'tipo': 'texto', 'defecto': '...'},
            ...)},
        ...)
    SECCIONES_PROPIAS = ('identidad', 'voz')   # con formulario propio en el lab
    def capturar(): -> dict              # lo que hoy está guardado (para la v1)
    def aplicar(datos): -> None          # escribe lo que otros módulos leen
                                         # (p. ej. ConfiguracionAdvisor) al activar

Tipos de campo: texto, texto_largo, numero (int), decimal (float), lista
(lista de textos, una por línea). Opcionales: min, max, ayuda, max_largo.

Flujo: el laboratorio guarda en el BORRADOR (numero 0, uno por agente; nace
como copia de la activa) → "Publicar" crea la versión siguiente, la activa y
llama a aplicar() → "Activar vN" vuelve a cualquier versión publicada.
Quien atiende lee `datos_activos(agente)` / `valor(agente, seccion, campo)`:
valores de fábrica (los `defecto`) completados con la versión activa.
"""
import copy
import importlib
import json

from django.db import transaction
from django.utils import timezone

AGENTES_VERSIONADOS = {
    'asistencia_medica': 'ia.am.versionado',
}
TIPOS = ('texto', 'texto_largo', 'numero', 'decimal', 'lista')
_CACHE_SEG = 300


def definicion(agente):
    if agente not in AGENTES_VERSIONADOS:
        raise ValueError('El agente "%s" no tiene versiones.' % agente)
    return importlib.import_module(AGENTES_VERSIONADOS[agente])


def secciones(agente):
    return tuple(getattr(definicion(agente), 'SECCIONES', ()))


def campo(agente, seccion, clave):
    for s in secciones(agente):
        if s['clave'] == seccion:
            for c in s['campos']:
                if c['clave'] == clave:
                    return c
    return None


def defectos(agente):
    """{seccion: {campo: defecto}} de las secciones editables (valores de fábrica)."""
    return {s['clave']: {c['clave']: copy.deepcopy(c.get('defecto')) for c in s['campos']}
            for s in secciones(agente)}


def _modelo():
    from ia.models import VersionAgente
    return VersionAgente


def _qs(agente):
    return _modelo().objects.filter(agente=agente, status=True)


def _clave_cache(agente):
    return 'ia_version_activa_%s' % agente


def _cache():
    from django.core.cache import caches
    return caches['general']


def _combinar(base, encima):
    res = copy.deepcopy(base)
    for seccion, valores in (encima or {}).items():
        if isinstance(valores, dict):
            res.setdefault(seccion, {}).update(copy.deepcopy(valores))
        else:
            res[seccion] = copy.deepcopy(valores)
    return res


# --- lectura (quien atiende) --------------------------------------------------------
def usar_borrador(request, *agentes):
    """Solo los laboratorios: en esta petición los agentes atienden con su BORRADOR
    (textos, instrucciones y parámetros sin publicar). Vive en el request, que el
    middleware deja en el hilo también mientras sale la respuesta en streaming."""
    request.ia_versiones_borrador = set(getattr(request, 'ia_versiones_borrador', None) or ()) | set(agentes)


def en_laboratorio(agente):
    from core.custom_middleware import get_current_request
    request = get_current_request()
    if agente not in (getattr(request, 'ia_versiones_borrador', None) or ()):
        return None
    memo = request.__dict__.setdefault('_ia_versiones_memo', {})
    if agente not in memo:
        b = borrador(agente, crear=False)
        datos = datos_borrador(agente)
        datos['_numero'] = 0 if b else (getattr(activa(agente), 'numero', None))
        datos['_huella'] = ('b%s' % _hash(b.datos)) if b else 'v%s' % (datos['_numero'] or 0)
        memo[agente] = datos
    return memo[agente]


def _hash(datos):
    import hashlib
    return hashlib.md5(json.dumps(datos, sort_keys=True, default=str).encode('utf-8')).hexdigest()[:8]


def activa(agente):
    return _qs(agente).filter(estado=_modelo().PUBLICADA, activa=True).order_by('-numero').first()


def numero_activo(agente):
    """Número de la versión con la que se atiende (0 = borrador del laboratorio)."""
    return datos_activos(agente).get('_numero')


def huella(agente):
    """'v3' para una versión publicada; 'b' + hash del contenido para el borrador
    del laboratorio (cambia con cada edición: sirve de clave de caché)."""
    return datos_activos(agente).get('_huella') or 'v%s' % (numero_activo(agente) or 0)


def datos_activos(agente):
    """Fábrica + versión activa (o el borrador, en el laboratorio). La activa va
    cacheada; publicar o activar la invalida."""
    en_lab = en_laboratorio(agente)
    if en_lab is not None:
        return copy.deepcopy(en_lab)
    cache = _cache()
    datos = cache.get(_clave_cache(agente))
    if datos is None:
        try:
            v = activa(agente)
        except Exception:   # tabla aún sin migrar: valores de fábrica
            v = None
        datos = _combinar(defectos(agente), v.datos if v else {})
        datos['_numero'] = v.numero if v else None
        cache.set(_clave_cache(agente), datos, _CACHE_SEG)
    return copy.deepcopy(datos)


def valor(agente, seccion, clave, defecto=None):
    v = datos_activos(agente).get(seccion, {}).get(clave)
    return defecto if v in (None, '') else v


class LectorVersion(object):
    """Lectura de la versión activa de UN agente, igual para todos: cada versionado.py
    crea el suyo y expone sus métodos (antes cada agente copiaba estas funciones)."""

    ENCABEZADO_INSTRUCCIONES = ('INSTRUCCIONES ADICIONALES DEL BROKER (aplícalas sin romper ninguna de '
                                'las reglas anteriores; si chocan, mandan las reglas):\n%s')

    def __init__(self, agente):
        self.agente = agente

    def defecto(self, seccion, clave):
        return copy.deepcopy(next((c.get('defecto') for s in secciones(self.agente) if s['clave'] == seccion
                                   for c in s['campos'] if c['clave'] == clave), None))

    def valor(self, seccion, clave):
        """Valor de la versión activa; si el núcleo falla (tabla sin migrar, caché
        caída), el de fábrica: atender nunca se cae por las versiones."""
        defecto = self.defecto(seccion, clave)
        try:
            return valor(self.agente, seccion, clave, defecto)
        except Exception:
            return defecto

    def texto(self, clave, **reemplazos):
        """Texto al cliente. `{nombre}` y demás marcas se reemplazan a mano (un texto
        con llaves sueltas no rompe como lo haría str.format)."""
        t = self.valor('textos', clave) or self.defecto('textos', clave) or ''
        for k, v in reemplazos.items():
            t = t.replace('{%s}' % k, str(v))
        return t

    def textos(self, *claves, **reemplazos):
        return {k: self.texto(k, **reemplazos) for k in claves}

    def parametro(self, clave, tipo=None):
        v = self.valor('parametros', clave)
        if tipo is None:
            return v
        try:
            return tipo(v)
        except (TypeError, ValueError):
            return tipo(self.defecto('parametros', clave))

    def bloque_instrucciones(self):
        """Instrucciones del broker para el prompt ('' si no hay)."""
        t = (self.valor('prompt', 'instrucciones') or '').strip()
        return self.ENCABEZADO_INSTRUCCIONES % t if t else ''

    def numero_activo(self):
        """Número de la versión activa (para sellar las conversaciones) o None."""
        try:
            return numero_activo(self.agente)
        except Exception:
            return None


# --- borrador (laboratorio) --------------------------------------------------------
def borrador(agente, crear=True, request=None):
    Modelo = _modelo()
    b = _qs(agente).filter(estado=Modelo.BORRADOR).first()
    if b is None and crear:
        asegurar_inicial(agente, request)
        base = activa(agente)
        b = Modelo(agente=agente, numero=0, estado=Modelo.BORRADOR,
                   datos=copy.deepcopy(base.datos if base else {}))
        b.save(request=request)
    return b


def datos_borrador(agente, request=None):
    """Lo que el laboratorio muestra: fábrica + borrador (o activa si no hay borrador)."""
    b = borrador(agente, crear=False)
    fuente = b.datos if b else (getattr(activa(agente), 'datos', None) or {})
    return _combinar(defectos(agente), fuente)


def limpiar(agente, seccion, valores):
    """Valores de una sección editable, validados contra su definición.
    (dict limpio, error). Campos que no existen se ignoran."""
    limpio = {}
    for s in secciones(agente):
        if s['clave'] != seccion:
            continue
        for c in s['campos']:
            if c['clave'] not in valores:
                continue
            v, tipo = valores[c['clave']], c.get('tipo', 'texto')
            try:
                if tipo in ('numero', 'decimal'):
                    v = (int if tipo == 'numero' else float)(str(v).replace(',', '.'))
                    if 'min' in c and v < c['min'] or 'max' in c and v > c['max']:
                        return None, '%s: debe estar entre %s y %s.' % (c['etiqueta'], c.get('min'), c.get('max'))
                elif tipo == 'lista':
                    v = [x.strip() for x in (v if isinstance(v, list) else str(v).splitlines()) if str(x).strip()]
                else:
                    v = str(v).strip()[:c.get('max_largo', 4000 if tipo == 'texto_largo' else 300)]
            except (TypeError, ValueError):
                return None, '%s: valor no válido.' % c['etiqueta']
            limpio[c['clave']] = v
        return limpio, ''
    return None, 'Sección desconocida.'


def guardar_en_borrador(agente, seccion, valores, request=None):
    """Mezcla `valores` en la sección del borrador (sin validar: para secciones
    propias que el lab ya validó, como identidad o voz)."""
    with transaction.atomic():
        b = borrador(agente, request=request)
        datos = copy.deepcopy(b.datos or {})
        datos.setdefault(seccion, {}).update(json.loads(json.dumps(valores, default=str)))
        b.datos = datos
        b.save(request=request)
    return b


def cambios(agente):
    """[(seccion, campo, activo, borrador)] de lo que el borrador cambia."""
    b = borrador(agente, crear=False)
    if b is None:
        return []
    act = _combinar(defectos(agente), getattr(activa(agente), 'datos', None) or {})
    nuevo = _combinar(defectos(agente), b.datos)
    res = []
    for seccion in sorted(set(act) | set(nuevo)):
        a, n = act.get(seccion) or {}, nuevo.get(seccion) or {}
        if not isinstance(a, dict) or not isinstance(n, dict):
            if a != n:
                res.append((seccion, '', a, n))
            continue
        for k in sorted(set(a) | set(n)):
            if a.get(k) != n.get(k):
                res.append((seccion, k, a.get(k), n.get(k)))
    return res


def descartar_borrador(agente):
    _qs(agente).filter(estado=_modelo().BORRADOR).delete()


# --- publicar y activar -------------------------------------------------------------
def _invalidar(agente):
    _cache().delete(_clave_cache(agente))


def _aplicar(agente, datos):
    fn = getattr(definicion(agente), 'aplicar', None)
    if fn:
        fn(_combinar(defectos(agente), datos))


def asegurar_inicial(agente, request=None):
    """Si el agente no tiene versiones, crea la v1 con lo que hoy está guardado."""
    Modelo = _modelo()
    if _qs(agente).filter(estado=Modelo.PUBLICADA).exists():
        return None
    capturar = getattr(definicion(agente), 'capturar', None)
    datos = _combinar(defectos(agente), capturar() if capturar else {})
    v = Modelo(agente=agente, numero=1, estado=Modelo.PUBLICADA, activa=True, nota='Configuración inicial',
               datos=json.loads(json.dumps(datos, default=str)), publicada_en=timezone.now(),
               activada_en=timezone.now())
    v.save(request=request)
    _invalidar(agente)
    return v


def _bloquear(agente):
    """Bloquea las versiones del agente hasta el fin de la transacción: dos publicaciones
    a la vez tomaban el mismo número y podían quedar dos versiones activas."""
    list(_qs(agente).select_for_update().values_list('pk', flat=True))


def publicar(agente, nota='', request=None):
    """El borrador pasa a ser la versión siguiente y queda activa."""
    Modelo = _modelo()
    with transaction.atomic():
        _bloquear(agente)
        b = borrador(agente, crear=False)
        if b is None:
            raise ValueError('No hay cambios para publicar.')
        ultimo = _qs(agente).filter(estado=Modelo.PUBLICADA).order_by('-numero').values_list('numero', flat=True).first()
        _qs(agente).filter(activa=True).update(activa=False)
        b.numero = (ultimo or 0) + 1
        b.estado = Modelo.PUBLICADA
        b.activa = True
        b.nota = (nota or '').strip()[:200]
        b.publicada_en = b.activada_en = timezone.now()
        user = getattr(request, 'user', None)
        b.publicada_por = user if getattr(user, 'is_authenticated', False) else None
        b.save(request=request)
        _aplicar(agente, b.datos)
    _invalidar(agente)
    return b


def activar(agente, numero, request=None):
    Modelo = _modelo()
    with transaction.atomic():
        _bloquear(agente)
        v = _qs(agente).filter(estado=Modelo.PUBLICADA, numero=numero).first()
        if v is None:
            raise ValueError('No existe la versión %s.' % numero)
        _qs(agente).filter(activa=True).update(activa=False)
        v.activa = True
        v.activada_en = timezone.now()
        v.save(request=request)
        _aplicar(agente, v.datos)
    _invalidar(agente)
    return v


def publicar_seccion(agente, seccion, valores, nota='', request=None):
    """Publica YA una versión nueva que solo cambia `seccion` sobre la activa (para lo
    que se edita fuera del laboratorio, como Parámetros IA): no arrastra cambios del
    borrador que sigan sin publicar, y el mismo cambio se copia al borrador para que
    publicarlo después no lo deshaga. (versión, error)."""
    limpio, error = limpiar(agente, seccion, valores)
    if error:
        return None, error
    Modelo = _modelo()
    with transaction.atomic():
        asegurar_inicial(agente, request)
        _bloquear(agente)
        base = activa(agente)
        datos = copy.deepcopy(getattr(base, 'datos', None) or {})
        datos.setdefault(seccion, {}).update(limpio)
        ultimo = _qs(agente).filter(estado=Modelo.PUBLICADA).order_by('-numero').values_list('numero', flat=True).first()
        _qs(agente).filter(activa=True).update(activa=False)
        user = getattr(request, 'user', None)
        v = Modelo(agente=agente, numero=(ultimo or 0) + 1, estado=Modelo.PUBLICADA, activa=True,
                   nota=(nota or '')[:200], datos=json.loads(json.dumps(datos, default=str)),
                   publicada_en=timezone.now(), activada_en=timezone.now(),
                   publicada_por=user if getattr(user, 'is_authenticated', False) else None)
        v.save(request=request)
        b = borrador(agente, crear=False)
        if b is not None:
            bd = copy.deepcopy(b.datos or {})
            bd.setdefault(seccion, {}).update(limpio)
            b.datos = bd
            b.save(request=request)
        _aplicar(agente, v.datos)
    _invalidar(agente)
    return v, ''


def historial(agente, limite=30):
    return list(_qs(agente).filter(estado=_modelo().PUBLICADA).select_related('publicada_por')
                .order_by('-numero')[:limite])
