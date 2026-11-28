# -*- coding: utf-8 -*-
"""Solo incorpora propuestas verificadas por un administrador."""
def documentos_aprobados(manager, ramo):
    from ia.models import ConocimientoEditorialIA
    documentos = []
    for propuesta in ConocimientoEditorialIA.objects.filter(status=True, estado='aprobado', ramo=ramo):
        texto = 'PREGUNTA: %s\nRESPUESTA: %s\nFuente: %s' % (
            propuesta.pregunta, propuesta.respuesta, propuesta.fuente)
        documentos.extend(manager.docs_desde_texto(texto, metadata={
            'tipo': 'editorial', 'editorial_id': propuesta.pk,
            'revision': propuesta.revision, 'aprobado_editorial': True}, semantico=True))
    return documentos
