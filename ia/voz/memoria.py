# -*- coding: utf-8 -*-
"""Memoria de la llamada: la voz usa la MISMA memoria que el chat escrito.

- Al abrir la llamada, el prompt recibe el resumen acumulado de la conversación
  y los últimos mensajes (del chat o de llamadas anteriores), con el mismo
  recorte que usa el chat (`_historial_para_prompt`).
- Cada turno hablado se guarda en la misma conversación (ver `registro.py`) y,
  como en el chat, dispara la actualización del resumen en segundo plano.
- Dentro de una misma llamada la memoria la lleva Gemini; si la conexión se
  corta, se reanuda la sesión con el identificador que manda Google (ver
  `sesion.armar_setup`), así que tampoco se pierde.
"""
from ia.motor.historial import actualizar_resumen_en_background, bloque_resumen, citar, linea_citada

# La voz recibe más historial que un turno del chat (8): el prompt de voz se
# arma una sola vez por llamada, así que continuar una charla larga es barato.
HISTORIAL_VOZ_MENSAJES = 20
TOPE_CLIENTE = 400
TOPE_ASISTENTE = 600
TOPE_ULTIMA_RESPUESTA = 1200


def hay_conversacion_previa(conversacion):
    return conversacion.mensajes.filter(status=True).exists()


def bloque_memoria(perfil, conversacion):
    """Resumen + últimos mensajes, listo para el prompt de voz ('' si es nueva)."""
    partes = []
    resumen = bloque_resumen(conversacion)
    if resumen:
        partes.append(resumen)
    historial = _historial(perfil, conversacion)
    if historial:
        partes.append(citar(
            'ÚLTIMOS MENSAJES CON ESTE CLIENTE (por chat o por voz). Continúa desde aquí '
            'y no repitas lo que ya le dijiste:',
            [linea_citada('Cliente' if rol == 'human' else 'Asistente', texto) for rol, texto in historial]))
    return '\n\n'.join(partes)


def _historial(perfil, conversacion):
    """Últimos mensajes en orden, recortados: la última respuesta entera (para
    retomar el hilo) y las anteriores más cortas."""
    mensajes = list(conversacion.mensajes.filter(status=True)
                    .exclude(role='ai', proveedor__in=perfil.PROVEEDORES_FUERA_DEL_HISTORIAL)
                    .order_by('-id')[:HISTORIAL_VOZ_MENSAJES])[::-1]
    ultima_ia = max((i for i, m in enumerate(mensajes) if m.role == 'ai'), default=-1)
    salida = []
    for i, m in enumerate(mensajes):
        tope = TOPE_CLIENTE if m.role == 'human' else (
            TOPE_ULTIMA_RESPUESTA if i == ultima_ia else TOPE_ASISTENTE)
        texto = (m.contenido or '').strip()
        if len(texto) > tope:
            texto = texto[:tope] + '… [recortado]'
        salida.append(('human' if m.role == 'human' else 'ai', texto))
    return salida


def actualizar_memoria(perfil, conversacion, config_tenant, pantalla=None):
    """Igual que el chat: si se acumularon mensajes fuera de la ventana, se
    resumen en un hilo con el LLM del tenant. Nunca lanza. Modo `voz_resumen`:
    es gasto de voz (ver `q_gasto_de_voz`)."""
    if config_tenant is None:
        return
    try:
        from ia.consumo.precios import ORIGEN_RESUMEN
        from ia.consumo.registro import registrar_consumo
        actualizar_resumen_en_background(
            conversacion, config_tenant, registrar_consumo, ORIGEN_RESUMEN,
            metadatos=dict(perfil.ids(conversacion), modo='voz_resumen', canal='voz', pantalla=pantalla or ''))
    except Exception:
        pass
