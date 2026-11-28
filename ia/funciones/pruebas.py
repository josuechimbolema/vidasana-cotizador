# -*- coding: utf-8 -*-
"""Prueba en vivo de una ApiKey contra su proveedor, y clasificación del error.

Por qué existe: en el listado una llave vencida se ve igual que una sana. La única
forma de saberlo es golpear al proveedor, y el resultado hay que interpretarlo —
no todo error significa "credencial mala":

    auth / quota / error  → la llave no va a andar sola: se apaga.
    modelo                → la llave está bien, el modelo elegido no existe para ella.
    contenido             → la llave está bien, el proveedor filtró ESE texto.

Apagar una llave por un filtro de contenido fue un bug real en `mgaseguros`: un
texto que al proveedor no le gustó dejaba sin asistente a todos los brókers que
apuntaban a esa llave.
"""
import time

from django.utils import timezone

from ia.constantes.proveedores import (ESTADO_PRUEBA_AUTH, ESTADO_PRUEBA_CONTENIDO,
                                       ESTADO_PRUEBA_ERROR, ESTADO_PRUEBA_MODELO,
                                       ESTADO_PRUEBA_OK, ESTADO_PRUEBA_QUOTA,
                                       ESTADOS_PRUEBA_APAGAN)

PROMPT_PRUEBA = 'Responde solo: ok'
TOKENS_PRUEBA = 10


def _es_modelo_de_imagen(modelo):
    """Un modelo de imágenes no sirve para probar el chat: se cae al default."""
    texto = (modelo or '').strip().lower()
    return any(t in texto for t in ('image', 'imagen', 'dall-e'))


def clasificar_error(ex):
    """(estado, mensaje) a partir de la excepción que devolvió el proveedor."""
    crudo = str(ex)
    texto = crudo.lower()

    from ia.red.errores import SENALES_CONTENIDO
    if any(t in texto for t in SENALES_CONTENIDO):
        return ESTADO_PRUEBA_CONTENIDO, ('El proveedor bloqueó la respuesta por filtro de '
                                         'contenido. La llave sigue activa: reintentá.')
    if any(t in crudo for t in ('429',)) or any(t in texto for t in (
            'quota', 'rate limit', 'too many requests', 'resource has been exhausted',
            'insufficient_quota', 'insufficient balance', 'insufficient_balance',
            'credit balance is too low')):
        return ESTADO_PRUEBA_QUOTA, 'Sin cupo o saldo en el proveedor.'
    if any(t in crudo for t in ('401', '403')) or any(t in texto for t in (
            'unauthenticated', 'permission denied', 'invalid x-api-key')) or (
            'api key' in texto and ('invalid' in texto or 'not valid' in texto)):
        return ESTADO_PRUEBA_AUTH, 'Llave inválida o sin permisos.'
    if '404' in crudo or 'does not exist' in texto or ('not found' in texto and 'model' in texto):
        return ESTADO_PRUEBA_MODELO, 'El modelo no existe para esta llave.'
    return ESTADO_PRUEBA_ERROR, crudo[:200]


def probar_credencial(credencial, request=None):
    """Golpea al proveedor con un prompt mínimo y deja el resultado en la fila.

    Devuelve un dict listo para la respuesta AJAX. No lanza: cualquier problema
    vuelve como resultado con `ok: False`.
    """
    from ia.providers import get_provider

    resultado = {
        'id': credencial.pk,
        'nombre': credencial.nombre,
        'proveedor': credencial.get_proveedor_display(),
        'modelo': '',
        'ok': False,
        'estado': ESTADO_PRUEBA_ERROR,
        'latencia': None,
        'message': '',
    }

    try:
        provider = get_provider(credencial.proveedor)
    except ValueError as ex:
        resultado['message'] = str(ex)
        return resultado

    from ia.models import USO_EMBEDDINGS, USO_VOZ
    if credencial.uso == USO_VOZ:
        from ia.voz.gemini import probar_credencial_voz
        resultado['modelo'] = credencial.modelo
        inicio = time.time()
        prueba = probar_credencial_voz(credencial.modelo, credencial.api_key)
        resultado.update({'ok': prueba['ok'], 'message': prueba['mensaje'],
                          'estado': ESTADO_PRUEBA_OK if prueba['ok'] else ESTADO_PRUEBA_ERROR,
                          'latencia': int((time.time() - inicio) * 1000)})
        credencial.ultima_prueba = timezone.now()
        credencial.ultimo_estado = resultado['estado']
        credencial.ultimo_error = '' if prueba['ok'] else prueba['mensaje']
        credencial.ultima_latencia = resultado['latencia']
        credencial.save(update_fields=['ultima_prueba', 'ultimo_estado', 'ultimo_error', 'ultima_latencia'])
        resultado['activo'] = credencial.activo
        return resultado
    es_embeddings = credencial.uso == USO_EMBEDDINGS
    modelo = (credencial.modelo or '').strip()
    if not es_embeddings and (not modelo or _es_modelo_de_imagen(modelo)):
        modelo = provider.default_model()
    resultado['modelo'] = modelo or 'de fábrica'

    if not credencial.credenciales_completas():
        resultado['estado'] = ESTADO_PRUEBA_AUTH
        resultado['message'] = ('Faltan datos de la llave: cargá la API Key (o el endpoint, '
                                'si es Ollama local).')
        _guardar_resultado(credencial, resultado, request)
        return resultado

    inicio = time.time()
    try:
        if es_embeddings:
            vector = provider.get_embeddings(
                credencial.api_key, base_url=(credencial.base_url or '').strip() or None,
                modelo=modelo or None).embed_query('prueba de conexión')
            if not vector:
                raise ValueError('El proveedor devolvió un vector vacío.')
        else:
            llm = provider.get_llm(
                apikey=credencial.api_key, model_name=modelo,
                max_output_tokens=TOKENS_PRUEBA, temperature=0,
                base_url=(credencial.base_url or '').strip() or None,
                razonamiento=False,
            )
            llm.invoke(PROMPT_PRUEBA)
    except Exception as ex:
        estado, mensaje = clasificar_error(ex)
        resultado.update({'estado': estado, 'message': mensaje,
                          'latencia': int((time.time() - inicio) * 1000)})
        _guardar_resultado(credencial, resultado, request)
        return resultado

    latencia = int((time.time() - inicio) * 1000)
    resultado.update({
        'ok': True, 'estado': ESTADO_PRUEBA_OK, 'latencia': latencia,
        'message': 'Responde bien ({} ms) con {}.'.format(latencia, modelo),
    })
    _guardar_resultado(credencial, resultado, request)
    return resultado


def _guardar_resultado(credencial, resultado, request=None):
    # Una prueba exitosa solo reenciende la llave que apago una prueba anterior (llave
    # invalida o sin cupo). La que alguien apago a mano sigue apagada: antes "Probar
    # todas" volvia a encender las que se habian apagado a proposito.
    apagada_por_prueba = (not credencial.activo
                          and credencial.ultimo_estado in ESTADOS_PRUEBA_APAGAN)
    credencial.ultima_prueba = timezone.now()
    credencial.ultimo_estado = resultado['estado']
    credencial.ultimo_error = '' if resultado['ok'] else resultado['message']
    credencial.ultima_latencia = resultado['latencia']
    if resultado['estado'] in ESTADOS_PRUEBA_APAGAN:
        credencial.activo = False
    elif resultado['ok'] and apagada_por_prueba:
        credencial.activo = True
    credencial.save(request) if request is not None else credencial.save()
    resultado['activo'] = credencial.activo
