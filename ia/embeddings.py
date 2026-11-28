# -*- coding: utf-8 -*-
"""API Key y modelo de EMBEDDINGS de todos los RAG (vehículos, Asistencia Médica,
AI Advisor), desde el pool de API Keys.

Se declara en Asistente IA → ApiKeys IA con uso "Embeddings (RAG)" (llave, proveedor,
endpoint y MODELO) y se elige en «IA del sistema» (`predeterminada_embeddings`;
sin marcar = la primera activa de ese uso). Así ningún RAG guarda su propia copia de la llave ni el modelo queda
fijo en el código del proveedor.

Cambiar el MODELO invalida los índices semánticos ya construidos: cada índice
guarda la firma del modelo con que se hizo (vectorstore.firma_compatible) y,
si no coincide, la búsqueda cae a texto (BM25) hasta reconstruir el RAG.
"""


def credencial():
    """CredencialIA de embeddings vigente, o None (los RAG usan su cascada vieja).

    Manda la marcada en «IA del sistema» (`predeterminada_embeddings`); si no hay,
    la primera activa de uso Embeddings."""
    try:
        from ia.models import CredencialIA, USO_EMBEDDINGS
        activas = CredencialIA.objects.filter(status=True, activo=True).exclude(api_key='')
        return (activas.filter(predeterminada_embeddings=True).first()
                or activas.filter(uso=USO_EMBEDDINGS).order_by('id').first())
    except Exception:
        return None


def proveedor_y_llave():
    """(proveedor, api_key) de la credencial central, o None."""
    cred = credencial()
    return (cred.proveedor, cred.api_key) if cred else None


def modelo_para(api_key):
    """Modelo de embeddings de la credencial central si `api_key` es la suya;
    None = el de fábrica del proveedor (índices de antes de centralizar)."""
    cred = credencial()
    if cred is not None and api_key and cred.api_key == api_key:
        return (cred.modelo or '').strip() or None
    return None
