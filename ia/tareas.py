# -*- coding: utf-8 -*-
"""Tareas de la cola persistente del asistente IA (`ia.operacion.cola.TAREAS`).

Cada una recibe los `datos` del trabajo y su id, y devuelve un dict. Corren en el
worker `procesar_cola_ia`, fuera de cualquier request: por eso la empresa viaja
explícita en `datos` y las consultas usan el manager `todos`, nunca el filtrado
por thread-local.
"""


def _conversacion(datos):
    from ia.models import ConversacionIA
    return (ConversacionIA.todos.select_related('empresa', 'cotizacion')
            .filter(pk=datos['id'], status=True).first())


def _config_de(empresa_id):
    from ia.models import ConfiguracionIAEmpresa
    return ConfiguracionIAEmpresa.todos.filter(empresa_id=empresa_id, status=True).first()


def preparar_conversacion(datos, trabajo_id=None):
    """Crea y encola los RAGs que le faltan a la cotización de la conversación."""
    from ia.am.rag import RAG_AM
    return RAG_AM.tarea_preparar(datos)


def construir_rag(datos, trabajo_id=None):
    """Reconstruye el índice de un RAG AM (`solo_si_cambio` desde el refresco del cron)."""
    from ia.am.rag import RAG_AM
    return RAG_AM.tarea_construir(datos)


def resumir_conversacion(datos, trabajo_id=None):
    """Memoria de la conversación (resumen del historial).

    Respeta el interruptor y los límites de la empresa, igual que el chat; si la
    llave está en cuarentena o cae por cuota/credencial, usa la de respaldo.
    """
    from ia.consumo.registro import registrar_consumo
    from ia.motor.historial import VENTANA_RECIENTE, _resumir
    from ia.providers.conexion import credencial_respaldo, en_cuarentena
    from ia.red.errores import CAUSAS_FAILOVER, clasificar_error_proveedor
    conversacion = _conversacion(datos)
    if conversacion is None:
        return {'message': 'Omitido: conversación archivada o eliminada.'}
    config = _config_de(conversacion.empresa_id)
    if config is None or not config.activo or not config.credenciales_completas():
        return {'message': 'Omitido: el asistente de la empresa está apagado o sin credencial.'}
    if config.supera_limite_diario() or config.supera_limite_mensual():
        return {'message': 'Omitido: la empresa llegó a su límite de consumo.'}
    if en_cuarentena(config.credencial_efectiva_id()):
        respaldo = credencial_respaldo(config)
        if respaldo is not None:
            config.credencial = respaldo
    enlace = {'conversacion': None, 'metadatos': datos.get('metadatos') or {}}
    ventana = datos.get('ventana') or VENTANA_RECIENTE
    try:
        _resumir(conversacion, config, registrar_consumo, datos['origen'], enlace, ventana=ventana)
    except Exception as e:
        respaldo = credencial_respaldo(config) if clasificar_error_proveedor(e) in CAUSAS_FAILOVER else None
        if respaldo is None:
            raise
        config.credencial = respaldo
        _resumir(conversacion, config, registrar_consumo, datos['origen'], enlace, ventana=ventana)
        return {'message': 'Memoria actualizada con la credencial de respaldo (%s).' % respaldo.nombre}
    return {'message': 'Memoria actualizada.'}
