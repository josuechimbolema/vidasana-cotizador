# -*- coding: utf-8 -*-
"""Qué consumos pagó cada respuesta de una conversación, por vínculo explícito.

Antes las pantallas emparejaban consumo y mensaje comparando los primeros 80
caracteres de la respuesta: fallaba con el failover, los reintentos, las
respuestas recortadas o con el aviso de recorte, y los intentos descartados de un
turno (vueltas de herramientas, 429, respaldo) quedaban sueltos. Ahora:

1. El consumo que guardó la respuesta lleva `mensaje_id` en sus metadatos (el
   motor lo pone en ia/motor/chat.py, también en las respuestas sin modelo).
2. Todo consumo de la misma `traza_id` (un request = un turno) es de ese mismo
   turno: intentos fallidos, herramientas, respaldo, embeddings de la consulta.

Sin columna nueva en los mensajes (la traza ya viaja en cada consumo): nada que
migrar, y los consumos viejos sin `mensaje_id` siguen con el emparejado de antes.
La memoria (resumen del historial) corre en la cola con la traza del turno que la
encoló, pero no es el costo de esa respuesta: no se agrupa. La escucha y la lectura
en voz (voz_stt / voz_tts) tienen su propio reparto (ia/voz/costos.py): tampoco.
"""

MODOS_APARTE = ('voz_tts', 'voz_stt')


def agrupar_por_mensaje(consumos, ids_mensajes):
    """({mensaje_id: [consumos del turno, el de la respuesta primero]}, [sueltos]).
    `sueltos` conserva el orden de `consumos`: quedan para el emparejado de antes."""
    from ia.consumo.precios import ORIGEN_RESUMEN
    ids = set(ids_mensajes)
    grupos, traza_de = {}, {}
    usados = set()
    for c in consumos:
        meta = c.metadatos or {}
        try:
            mensaje_id = int(meta.get('mensaje_id'))
        except (TypeError, ValueError):
            continue
        if mensaje_id in ids:
            grupos.setdefault(mensaje_id, []).append(c)
            usados.add(c.pk)
            if meta.get('traza_id'):
                traza_de.setdefault(meta['traza_id'], mensaje_id)
    sueltos = []
    for c in consumos:
        if c.pk in usados:
            continue
        meta = c.metadatos or {}
        mensaje_id = traza_de.get(meta.get('traza_id'))
        if (mensaje_id is not None and c.origen != ORIGEN_RESUMEN and not meta.get('mensaje_id')
                and meta.get('modo') not in MODOS_APARTE):
            grupos[mensaje_id].append(c)
        else:
            sueltos.append(c)
    return grupos, sueltos


def resumen_del_turno(grupo):
    """{'principal', 'costo', 'entrada', 'salida', 'llamadas'} de un grupo de consumos."""
    from decimal import Decimal
    return {
        'principal': grupo[0],
        'costo': sum((c.costo_usd or Decimal('0')) for c in grupo),
        'entrada': sum((c.tokens_entrada or 0) for c in grupo),
        'salida': sum((c.tokens_salida or 0) for c in grupo),
        'llamadas': len(grupo),
    }


def vincular_al_mensaje(mensaje_id, **filtro_metadatos):
    """Para agentes que guardan la respuesta DESPUÉS de registrar su consumo (AI
    Advisor): pone `mensaje_id` en el último consumo de la traza actual que todavía
    no lo tenga. Con eso el turno entero (vueltas, intentos, respaldo) queda unido a
    esa respuesta, también cuando terminó en error. Nunca lanza."""
    from ia.consumo.precios import ORIGEN_RESUMEN
    try:
        from ia.models import ConsumoIA
        from ia.operacion.trazabilidad import id_traza_actual
        filtro = {'metadatos__%s' % k: v for k, v in filtro_metadatos.items()}
        candidatos = (ConsumoIA.objects.filter(metadatos__traza_id=id_traza_actual(), **filtro)
                      .exclude(origen=ORIGEN_RESUMEN).order_by('-pk')[:20])
        for consumo in candidatos:
            meta = dict(consumo.metadatos or {})
            if meta.get('mensaje_id') or meta.get('modo') in MODOS_APARTE:
                continue
            meta['mensaje_id'] = mensaje_id
            consumo.metadatos = meta
            consumo.save(update_fields=['metadatos'])
            return True
    except Exception:
        pass
    return False
