import logging
import traceback

from django.utils import timezone

logger = logging.getLogger(__name__)


def _ahora_local():
    """`now` seguro con o sin USE_TZ. En este proyecto USE_TZ está desactivado, por lo
    que timezone.now() devuelve un datetime naive y timezone.localtime() reventaría
    ('localtime() cannot be applied to a naive datetime'). Solo aplicamos localtime
    cuando el datetime es aware."""
    ahora = timezone.now()
    return timezone.localtime(ahora) if timezone.is_aware(ahora) else ahora


def base_url_de_credencial(proveedor, api_key):
    """Endpoint asociado a una key de embeddings, o '' si no hay ninguno.

    La cascada de credenciales de los RAGs solo guarda (proveedor, key); el
    endpoint queda en el pool (`CredencialIA.base_url`) o en la configuración
    de la empresa. Se recupera de ahí porque para Ollama/gateways el endpoint no es
    opcional: sin él se apunta al servidor por defecto y falla con 404."""
    if not api_key:
        return ''
    try:
        from ia.models import ConfiguracionIAEmpresa, CredencialIA
        cred = CredencialIA.objects.filter(
            proveedor=proveedor, api_key=api_key, activo=True,
        ).exclude(base_url='').order_by('id').first()
        if cred is not None:
            return (cred.base_url or '').strip()
        config = ConfiguracionIAEmpresa.objects.filter(
            proveedor=proveedor, api_key=api_key, status=True,
        ).exclude(base_url='').order_by('id').first()
        if config is not None:
            return (config.base_url or '').strip()
    except Exception:
        logger.exception('No se pudo resolver el endpoint de la credencial')
    return ''


def registrar_traza_rag(empresa=None, ramo='', rag='', consulta='', textos=None,
                        latencia_ms=0, motor=''):
    """Guarda una traza de retrieval. Nunca lanza (tabla aún sin migrar,
    BD caída, lo que sea: el turno sigue)."""
    try:
        from ia.models import TrazaRAG
        textos = textos or []
        TrazaRAG.objects.create(
            empresa=empresa, ramo=ramo, rag=str(rag)[:150], consulta=(consulta or '')[:300],
            fragmentos=len(textos), chars=sum(len(t or '') for t in textos),
            latencia_ms=int(latencia_ms or 0), motor=motor)
    except Exception:
        logger.exception('No se pudo registrar la traza RAG')


def registrar_log_ia(origen, mensaje, empresa=None, nivel='error', tb=None, metadatos=None):
    """Helper a prueba de fallos: registrar un log nunca debe tumbar el flujo."""
    try:
        from ia.models import LogIA
        LogIA.objects.create(
            empresa=empresa, nivel=nivel, origen=origen,
            mensaje=str(mensaje)[:4000], traceback=tb, metadatos=metadatos,
        )
    except Exception:
        pass
