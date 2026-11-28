# -*- coding: utf-8 -*-
"""Acceso centralizado a las credenciales de las APIs de aseguradoras.

Prioridad de lectura (``get_credencial``):
    1. BD — ``seguridad.ConfiguracionCredenciales`` (fila activa con valor).
    2. Fallback — el valor de ``credenciales.json`` que se pasa como default
       (los settings ya lo cargaron al arrancar).

La BD gana solo si hay una fila activa con valor no vacío, así el sistema
sigue funcionando igual mientras no se registre nada en la pantalla de
Configuración. Los lookups se cachean en el cache 'general' y se invalidan
al guardar desde ``ConfiguracionCredenciales.save()``.
"""
import logging

from django.core.cache import caches

logger = logging.getLogger('django.request')

_CACHE_PREFIX = 'credencial_api:'
_CACHE_TTL = 600  # 10 minutos; save() invalida de inmediato.

# Sentinela para distinguir "no hay fila en BD" de "fila con valor vacío".
_SIN_REGISTRO = '__SIN_REGISTRO__'

# Catálogo de claves conocidas por aseguradora: alimenta el datalist del
# formulario y documenta qué clave de credenciales.json sobreescribe cada una.
CLAVES_CONOCIDAS = (
    ('CONSULTA_PERSONAS', 'CONSULTA_CEDULA.URL', 'Endpoint POST de consulta por cédula del cotizador público', False),
    ('CONSULTA_PERSONAS', 'CONSULTA_CEDULA.USUARIO', 'Usuario del endpoint de consulta por cédula', False),
    ('CONSULTA_PERSONAS', 'CONSULTA_CEDULA.PASSWORD', 'Password del endpoint de consulta por cédula', True),
    ('VIDA_BUENA_AM', 'VIDA_BUENA_AM.Host', 'URL base API Vida Buena (ej: https://portaltest.vidasana.ec) — SIN /api/v1 al final', False),
    ('VIDA_BUENA_AM', 'VIDA_BUENA_AM.Token', 'Bearer token de emisión en línea Vida Buena. Es POR BRÓKER: cada uno tiene su cuenta con la aseguradora.', True),
)


def _cache():
    return caches['general']


def _tenant_id(empresa):
    """Normaliza el empresa a un id (int) o None. Acepta Schema, id o None."""
    if empresa is None:
        return None
    if isinstance(empresa, int):
        return empresa
    return getattr(empresa, 'pk', None) or getattr(empresa, 'id', None)


def _cache_key(clave, tid):
    return '{}{}{}'.format(_CACHE_PREFIX, ('t{}:'.format(tid) if tid else ''), clave or '')


def invalidar_cache_credencial(clave, empresa=None):
    """Invalida la clave para el empresa indicado y también la global (NULL),
    porque get_credencial compone empresa→global."""
    try:
        cache = _cache()
        cache.delete(_cache_key(clave, None))
        tid = _tenant_id(empresa)
        if tid:
            cache.delete(_cache_key(clave, tid))
    except Exception:
        pass


def _lookup_bd(clave, tid):
    """Valor de UNA fila (empresa=tid, o global si tid es None), o _SIN_REGISTRO.

    Nunca lanza: si la tabla aún no existe (migración pendiente) o la BD
    falla, se comporta como si no hubiera registro.
    """
    try:
        cache = _cache()
        cache_key = _cache_key(clave, tid)
        valor = cache.get(cache_key)
        if valor is not None:
            return valor
        from seguridad.models import ConfiguracionCredenciales
        qs = ConfiguracionCredenciales.todos.filter(clave=clave, status=True)
        qs = qs.filter(empresa_id=tid) if tid else qs.filter(empresa__isnull=True)
        fila = qs.exclude(valor='').order_by('pk').first()
        valor = fila.valor.strip() if fila and (fila.valor or '').strip() else _SIN_REGISTRO
        cache.set(cache_key, valor, _CACHE_TTL)
        return valor
    except Exception as ex:
        logger.debug('get_credencial(%s): fallback a credenciales.json (%s)', clave, ex)
        return _SIN_REGISTRO


def get_credencial(clave, default=None, empresa=None):
    """Credencial por clave. Resolución: fila del empresa → fila global (NULL) →
    default (credenciales.json). Sin ``empresa`` se comporta igual que antes
    (solo global), preservando todos los llamados existentes.
    """
    tid = _tenant_id(empresa)
    if tid:
        valor = _lookup_bd(clave, tid)
        if valor != _SIN_REGISTRO:
            return valor
    valor = _lookup_bd(clave, None)
    return default if valor == _SIN_REGISTRO else valor


def origen_credencial(clave, empresa=None):
    """'BD (empresa)' / 'BD' si está sobreescrita en BD, si no 'credenciales.json'."""
    tid = _tenant_id(empresa)
    if tid and _lookup_bd(clave, tid) != _SIN_REGISTRO:
        return 'BD (empresa)'
    return 'BD' if _lookup_bd(clave, None) != _SIN_REGISTRO else 'credenciales.json'


def detalle_http(response, limite=3000):
    """'[HTTP xxx] cuerpo' recortado, para mostrar la respuesta real de la API."""
    try:
        return '[HTTP {}] {}'.format(response.status_code, (response.text or '')[:limite])
    except Exception:
        return '(respuesta no legible)'


def _mascarar(valor, mostrar=4):
    """'abcd••••wxyz (long. N)' — deja auditar el valor sin exponerlo."""
    v = str(valor or '')
    if len(v) <= mostrar * 2:
        return '•••• (long. {})'.format(len(v))
    return '{}••••{} (long. {})'.format(v[:mostrar], v[-mostrar:], len(v))


def _es_clave_sensible(nombre):
    n = (nombre or '').lower()
    return any(s in n for s in ('password', 'secret', 'key', 'authorization', 'token'))


def curl_equivalente(metodo, url, headers=None, data=None, json_body=None, auth=None):
    """Comando curl equivalente al request que se ejecutó, con secretos
    enmascarados, para poder reproducirlo/compararlo (ej. contra Postman)."""
    import json as _json
    partes = ["curl -X {} '{}'".format(metodo.upper(), url)]
    if auth:
        partes.append("-u '{}:{}'".format(auth[0], _mascarar(auth[1])))
    for k, v in (headers or {}).items():
        partes.append("-H '{}: {}'".format(k, _mascarar(v) if _es_clave_sensible(k) else v))
    if json_body is not None:
        body = {k: (_mascarar(v) if _es_clave_sensible(k) else v) for k, v in json_body.items()}
        partes.append("-d '{}'".format(_json.dumps(body, ensure_ascii=False)))
    if data is not None:
        campos = ['{}={}'.format(k, _mascarar(v) if _es_clave_sensible(k) else v)
                  for k, v in data.items()]
        partes.append("--data '{}'".format('&'.join(campos)))
    return ' \\\n  '.join(partes)


def _detalle_ejecucion(curl, response):
    return 'EJECUTADO:\n{}\n\nRESPUESTA:\n{}'.format(curl, detalle_http(response))


def validar_login_api(api, empresa=None):
    """Prueba en vivo el token contra la API de la aseguradora, con las credenciales
    EFECTIVAS (BD por empresa > BD global > credenciales.json).

    Solo Vida Buena: es la única integración de este proyecto. Las de Zurich, AIG,
    Generali, Chubb, Aseguradora del Sur y Atlántida vinieron con el port de mgaseguros,
    importaban `mgaseguros.settings` —que acá no existe— y devolvían "Error al validar"
    para las seis. Este es un cotizador de asistencia médica: si algún día entra otra
    aseguradora, entra con su rama nueva, no resucitando la de un ramo ajeno.

    El detalle SIEMPRE trae la respuesta HTTP real (también cuando sale bien), para poder
    auditar qué contestó la API.
    """
    import requests as _requests
    try:
        if api == 'VIDA_BUENA_AM':
            host = get_credencial('VIDA_BUENA_AM.Host', None, empresa=empresa)
            token = get_credencial('VIDA_BUENA_AM.Token', None, empresa=empresa)
            faltan = []
            if not host:
                faltan.append('VIDA_BUENA_AM.Host')
            if not token:
                faltan.append('VIDA_BUENA_AM.Token')
            if faltan:
                return {'result': False, 'mensaje': 'Faltan credenciales',
                        'detalle': 'Configurar: {} → Seguridad → Configuración → Credenciales APIs '
                                   '(una sola credencial global, Tenant vacío)'.format(' / '.join(faltan))}
            url = '{}/api/v1/online-issuance/plans'.format(host.rstrip('/'))
            headers = {'Accept': 'application/json', 'Authorization': 'Bearer {}'.format(token)}
            r = _requests.get(url, headers=headers, timeout=60)
            ok = False
            try:
                ok = r.status_code == 200 and isinstance(r.json().get('data'), list)
            except Exception:
                pass
            detalle = _detalle_ejecucion(curl_equivalente('GET', url, headers=headers), r)
            detalle += ('\n\nCREDENCIALES EFECTIVAS (empresa > global > json):'
                        '\nHost ({}): {}\nToken ({}): {}').format(
                origen_credencial('VIDA_BUENA_AM.Host', empresa), host,
                origen_credencial('VIDA_BUENA_AM.Token', empresa), _mascarar(token))
            if not ok:
                detalle += ('\n\nSi es 401/403: el token del empresa no es válido o expiró → '
                            'pedir a Vida Buena (Freddy) un token vigente para ese broker.')
            return {'result': ok,
                    'mensaje': 'Planes respondieron correctamente' if ok else 'No se obtuvieron planes',
                    'detalle': detalle}
        return {'result': False, 'mensaje': 'API desconocida', 'detalle': ''}
    except Exception as ex:
        return {'result': False, 'mensaje': 'Error al validar', 'detalle': str(ex)}
