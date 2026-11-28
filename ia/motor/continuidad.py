# -*- coding: utf-8 -*-
"""Serializa únicamente la resolución del hilo, nunca la llamada al proveedor."""
import hashlib
from django.db import connection


def bloquear_sesion(ramo, empresa_id, session_key):
    clave = '%s:%s:%s' % (ramo, empresa_id, session_key)
    numero = int.from_bytes(hashlib.sha256(clave.encode()).digest()[:8], 'big', signed=True)
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_advisory_xact_lock(%s)', [numero])
