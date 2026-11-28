"""Clientes HTTP contra la API de Vida Buena (emisión en línea AM).

Patrón análogo a ``aseguradora_del_sur/api_requests.py``: una clase por endpoint.
El host y el token se resuelven POR TENANT (``urls_de_api``). Cada llamada se
registra en la trazabilidad AM (``registrar_traza_emision_am``).

Auth: Bearer token en el header ``Authorization``.
"""
import logging

import requests
from django.core.cache import caches

from cotizador_am.vidabuena.api_classes import PlanVB, EnfermedadVB, BancoVB, ItemVB
from cotizador_am.vidabuena.trazabilidad import registrar_traza_emision_am, MAX_LEN
from cotizador_am.vidabuena import urls_de_api as u

logger = logging.getLogger('django.request')

TIMEOUT = 120


class RequestVidaBuena:
    """Base: headers con Bearer + GET/POST con logging de trazabilidad."""

    def __init__(self, empresa=None):
        self.empresa = empresa if empresa is not None else u.empresa_actual()

    @property
    def _headers(self):
        return {
            'Accept': 'application/json',
            'Authorization': 'Bearer {}'.format(u.token_vidabuena(self.empresa) or ''),
        }

    def _get(self, url, params=None, accion=None):
        accion = accion or 'GET {}'.format(url)
        try:
            r = requests.get(url, headers=self._headers, params=params, timeout=TIMEOUT)
        except requests.RequestException as ex:
            logger.exception('Vida Buena GET %s falló: %s', url, ex)
            registrar_traza_emision_am(url=url, accion=accion, datos=params,
                                       respuesta='EXCEPCIÓN: {}'.format(ex),
                                       con_error=True, empresa=self.empresa)
            return {}
        con_error = not (200 <= r.status_code < 300)
        registrar_traza_emision_am(
            url=url, accion=accion, datos=params,
            respuesta='[HTTP {}] {}'.format(r.status_code, (r.text or '')[:MAX_LEN]),
            con_error=con_error, empresa=self.empresa)
        if con_error:
            return {}
        try:
            return r.json()
        except ValueError:
            logger.exception('Vida Buena GET %s respuesta no-JSON', url)
            return {}

    def _post_multipart(self, url, data, files=None, accion=None,
                        emision_id=None, cotizacion_am_id=None):
        """POST multipart/form-data. ``data`` ya viene aplanado a claves tipo
        ``contractor[name]``. ``files`` = lista de (clave, (nombre, fileobj, mime))."""
        accion = accion or 'POST {}'.format(url)
        try:
            r = requests.post(url, headers=self._headers, data=data,
                              files=files or None, timeout=TIMEOUT)
        except requests.RequestException as ex:
            logger.exception('Vida Buena POST %s falló: %s', url, ex)
            registrar_traza_emision_am(url=url, accion=accion, datos=data,
                                       respuesta='EXCEPCIÓN: {}'.format(ex), con_error=True,
                                       empresa=self.empresa, emision_id=emision_id,
                                       cotizacion_am_id=cotizacion_am_id)
            return {'ok': False, 'status_code': 0, 'json': {}, 'text': str(ex)}
        con_error = not (200 <= r.status_code < 300)
        registrar_traza_emision_am(
            url=url, accion=accion, datos=data,
            respuesta='[HTTP {}] {}'.format(r.status_code, (r.text or '')[:MAX_LEN]),
            con_error=con_error, empresa=self.empresa, emision_id=emision_id,
            cotizacion_am_id=cotizacion_am_id)
        try:
            body = r.json()
        except ValueError:
            body = {}
        return {'ok': not con_error, 'status_code': r.status_code,
                'json': body, 'text': r.text or ''}


class RequestPlanesVB(RequestVidaBuena):
    """GET /online-issuance/plans → [{id, text}]. Cacheado por empresa."""

    def _cache_key(self):
        tid = getattr(self.empresa, 'pk', None) or getattr(self.empresa, 'id', None)
        return 'vidabuena:planes:t{}'.format(tid or 'x')

    def get_list(self):
        cache = caches['catalogos']
        data = cache.get(self._cache_key())
        if data is None:
            data = (self._get(u.url_planes(self.empresa), accion='PLANES') or {}).get('data') or []
            cache.set(self._cache_key(), data)
        return data

    def get(self):
        return [PlanVB(x) for x in self.get_list()]


class RequestBancosVB(RequestVidaBuena):
    """GET /online-issuance/banks → [{id, text}]. Cacheado por empresa."""

    def _cache_key(self):
        tid = getattr(self.empresa, 'pk', None) or getattr(self.empresa, 'id', None)
        return 'vidabuena:bancos:t{}'.format(tid or 'x')

    def get_list(self):
        cache = caches['catalogos']
        data = cache.get(self._cache_key())
        if data is None:
            data = (self._get(u.url_bancos(self.empresa), accion='BANCOS') or {}).get('data') or []
            cache.set(self._cache_key(), data)
        return data

    def get(self):
        return [BancoVB(x) for x in self.get_list()]


class RequestEnfermedadesVB(RequestVidaBuena):
    """GET /online-issuance/disease?filter[search]=... → grupos con children.

    Devuelve la lista YA APLANADA de hojas (``EnfermedadVB``). No se cachea:
    depende del término de búsqueda (autocomplete).
    """

    def __init__(self, search, empresa=None):
        super().__init__(empresa=empresa)
        self.search = search or ''

    def get_list(self):
        params = {'filter[search]': self.search} if self.search else None
        data = (self._get(u.url_enfermedades(self.empresa), params=params,
                          accion='ENFERMEDADES') or {}).get('data') or []
        hojas = []
        for grupo in data:
            categoria = grupo.get('text') or ''
            for hijo in (grupo.get('children') or []):
                hojas.append(EnfermedadVB(hijo, categoria=categoria))
        return hojas

    def get(self):
        return self.get_list()


class RequestCrearEmisionVB(RequestVidaBuena):
    """POST de creación de emisión (multipart). ``data`` ya aplanado a claves
    ``contractor[...]`` / ``dependents[0][...]`` / ``plan[...]`` / ``payment[...]``.
    """

    def __init__(self, data, files=None, empresa=None, emision_id=None, cotizacion_am_id=None):
        super().__init__(empresa=empresa)
        self.data = data or {}
        self.files = files or []
        self.emision_id = emision_id
        self.cotizacion_am_id = cotizacion_am_id

    def crear(self):
        return self._post_multipart(
            u.url_emision(self.empresa), data=self.data, files=self.files,
            accion='CREAR EMISION', emision_id=self.emision_id,
            cotizacion_am_id=self.cotizacion_am_id)
