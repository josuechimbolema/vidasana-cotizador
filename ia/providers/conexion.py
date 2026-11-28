# -*- coding: utf-8 -*-
"""Disponibilidad de los proveedores LLM: prueba de conexión de una API Key y la
credencial de respaldo de otro proveedor cuando la principal se cae."""
import time

from ia.funciones.registros import registrar_log_ia
from ia.consumo.precios import ORIGEN_CHAT
from ia.motor.sanitizar import sin_secretos
from ia.providers import get_provider


# Una credencial que falló por llave inválida o cupo agotado no se vuelve a probar
# en cada turno: queda en pausa este tiempo y el turno va directo al respaldo.
# No se apaga (activo=False) como en backmanageria: un 429 de ritmo o una llave que
# el proveedor rechazó un momento no deben dejarla fuera para siempre.
CUARENTENA_SEGUNDOS = 600


def _cache():
    from django.core.cache import caches
    try:
        return caches['general']
    except Exception:
        from django.core.cache import cache
        return cache


def _clave_cuarentena(credencial_id):
    return 'ia:cuarentena:cred:%s' % credencial_id


def poner_en_cuarentena(credencial_id, causa, error=None):
    """Pausa la credencial si la causa lo justifica (llave inválida o cupo agotado;
    nunca un 429 de ritmo, que pasa en segundos). Nunca lanza."""
    from ia.red.errores import CAUSA_CREDENCIAL, CAUSA_CUOTA, es_limite_de_ritmo
    if not credencial_id or causa not in (CAUSA_CREDENCIAL, CAUSA_CUOTA):
        return False
    if causa == CAUSA_CUOTA and error is not None and es_limite_de_ritmo(error):
        return False
    try:
        _cache().set(_clave_cuarentena(credencial_id), causa, CUARENTENA_SEGUNDOS)
        return True
    except Exception:
        return False


def en_cuarentena(credencial_id):
    if not credencial_id:
        return False
    try:
        return bool(_cache().get(_clave_cuarentena(credencial_id)))
    except Exception:
        return False


def credencial_respaldo(config):
    """Credencial activa de OTRO proveedor, para responder cuando el principal
    falla por cuota o por credencial inválida.

    Sin esto, un 429 (cupo semanal agotado) o un 401 (key revocada) llegaban al
    cliente como "fuera de servicio", aunque hubiera otra key sana en el pool.
    Pasó de verdad: el 12-ago el cupo de Ollama se agotó y el 18-ago la key fue
    revocada; en ambos casos el chat quedó mudo teniendo Gemini disponible.

    Se exige que sea de OTRO proveedor a propósito: si la cuenta agotó su cupo,
    otra key del mismo proveedor lo más probable es que falle igual.
    """
    from ia.models import CredencialIA, USO_CHATBOT
    try:
        proveedor_actual = config.proveedor_efectivo()
        actual_id = config.credencial_efectiva_id()
        candidatas = (CredencialIA.objects
                      .filter(status=True, activo=True, uso=USO_CHATBOT)
                      .exclude(proveedor=proveedor_actual)
                      .exclude(pk=actual_id)
                      .exclude(api_key='')
                      .order_by('pk'))
        # La primera que no esté en pausa; si todas lo están, igual la primera
        # (mejor intentar que dejar al cliente sin respuesta).
        primera = None
        for cred in candidatas[:10]:
            if primera is None:
                primera = cred
            if not en_cuarentena(cred.pk):
                return cred
        return primera
    except Exception:
        return None


def probar_conexion_llm(proveedor, modelo, api_key, base_url=None):
    """Prueba de disponibilidad de la API del proveedor: una llamada mínima
    (~15 tokens) con las credenciales dadas. Devuelve dict con resultado.

    Registra consumo y trazas también para las pruebas del administrador."""
    inicio = time.time()
    try:
        provider = get_provider(int(proveedor))
        modelo = (modelo or '').strip() or provider.default_model()
        llm = provider.get_llm(
            apikey=(api_key or '').strip(),
            model_name=modelo,
            max_output_tokens=10,
            temperature=0,
            base_url=(base_url or '').strip() or None,
            razonamiento=False,
        )
        ai_message = llm.invoke([('user', "Responde únicamente: OK")])
        latencia_ms = int((time.time() - inicio) * 1000)
        contenido = (getattr(ai_message, 'content', '') or '').strip()
        entrada, salida = provider.extract_tokens(ai_message)
        from core.custom_middleware import get_current_request
        from ia.models import CredencialIA
        request = get_current_request()
        credencial = CredencialIA.objects.filter(status=True, proveedor=int(proveedor), api_key=(api_key or '').strip()).first()
        from ia.consumo.registro import registrar_consumo
        registrar_consumo(empresa=getattr(request, 'empresa', None), origen=ORIGEN_CHAT,
            tokens_entrada=entrada, tokens_salida=salida, modelo=modelo, proveedor=provider.name,
            credencial=credencial, base_url=base_url or '',
            metadatos=dict(provider.cache_escrito(ai_message), modo='prueba_conexion',
                tokens_cacheados=provider.tokens_cacheados(ai_message), latencia_ms=latencia_ms))
        return {
            'ok': True,
            'mensaje': 'API DISPONIBLE — %s respondió "%s" en %s ms (%s tokens).' % (
                modelo, contenido[:40], latencia_ms, entrada + salida),
        }
    except Exception as e:
        registrar_log_ia('probar_conexion', str(e), nivel='warning',
                         metadatos={'proveedor': proveedor, 'modelo': modelo})
        return {'ok': False, 'mensaje': 'API NO DISPONIBLE: %s' % sin_secretos(str(e))[:400]}


def probar_embeddings(proveedor, modelo, api_key, base_url=None):
    """Prueba una credencial de embeddings como la usa el RAG: una consulta corta
    que debe devolver un vector. Mismo formato que `probar_conexion_llm`."""
    inicio = time.time()
    try:
        provider = get_provider(int(proveedor))
        emb = provider.get_embeddings((api_key or '').strip(), base_url=(base_url or '').strip() or None,
                                      modelo=(modelo or '').strip() or None)
        vector = emb.embed_query('prueba de conexión')
        if not vector:
            return {'ok': False, 'mensaje': 'EMBEDDINGS NO DISPONIBLES: el proveedor devolvió un vector vacío.'}
        return {'ok': True, 'mensaje': 'EMBEDDINGS DISPONIBLES — %s devolvió un vector de %s dimensiones en %s ms.' % (
            (modelo or '').strip() or 'el modelo de fábrica', len(vector), int((time.time() - inicio) * 1000))}
    except Exception as e:
        registrar_log_ia('probar_conexion', str(e), nivel='warning',
                         metadatos={'proveedor': proveedor, 'modelo': modelo, 'uso': 'embeddings'})
        return {'ok': False, 'mensaje': 'EMBEDDINGS NO DISPONIBLES: %s' % sin_secretos(str(e))[:400]}


def probar_credencial(uso, proveedor, modelo, api_key, base_url=None):
    """La prueba que corresponde al USO de la credencial. Una de voz (TTS o Live) o
    de embeddings no contesta un chat: probarla como chat daba 400/404 aunque
    funcionara (la prueba de humo sonó así desde fines de septiembre)."""
    from ia.models import USO_EMBEDDINGS, USO_VOZ
    if uso == USO_VOZ:
        try:
            from ia.voz.gemini import probar_credencial_voz
        except ImportError:
            return {'ok': False, 'mensaje': 'La prueba de voz llega con el laboratorio de voz.'}
        return probar_credencial_voz(modelo, api_key)
    if uso == USO_EMBEDDINGS:
        return probar_embeddings(proveedor, modelo, api_key, base_url)
    return probar_conexion_llm(proveedor, modelo, api_key, base_url)
