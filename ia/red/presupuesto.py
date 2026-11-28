# -*- coding: utf-8 -*-
"""Reparto del techo de caracteres del contexto RAG entre las fuentes.

El problema que resuelve (medido en asistencia médica, 2026-08-28): el contexto
se armaba concatenando TODOS los RAGs consultados y recortando el string final
a `MAX_CONTEXT_CHARS_RAG`. Con fragmentos de hasta 1.200 chars y `FAISS_K=4`,
la PRIMERA aseguradora sola podía ocupar 4.800 de los 4.000 disponibles: la
segunda aseguradora y el RAG general de aprendizaje (los pares pregunta→
respuesta marcados con 👍) se caían enteros, sin log y sin que nadie lo notara.
Preguntas cuya respuesta vivía en el segundo RAG quedaban sin responder aunque
el retrieval SÍ las había encontrado.

Acá el techo se reparte: cada fuente entra por turnos con sus fragmentos, así
todas aportan algo antes de que se acabe el presupuesto. Reglas:

- Se corta por FRAGMENTO COMPLETO, nunca a media frase (un fragmento partido
  confunde más de lo que aporta); solo si sobra un resto grande se admite una
  cola recortada del fragmento que no entró.
- El orden dentro de cada fuente se respeta: primero el fragmento mejor
  rankeado. El round-robin solo decide de qué fuente se toma el siguiente.
- Una fuente cuyo fragmento ya no cabe termina ahí; las demás siguen probando
  los suyos (pueden ser más cortos).
- Las etiquetas ('## Conocimiento de X ##') se emiten una sola vez, y solo si
  esa fuente llegó a aportar al menos un fragmento.
"""

# Un resto por debajo de esto no alcanza para decir nada útil: se descarta en
# vez de pegar media oración al final del contexto.
MIN_CHARS_COLA = 400


def unir_por_fuente(fuentes, tope):
    """`fuentes` = lista de (etiqueta, [fragmentos]) en orden de prioridad.
    Devuelve (texto, dict con el reparto real por etiqueta).

    El reparto es informativo para la traza/metadatos: {etiqueta: chars}."""
    if not fuentes:
        return '', {}

    vivos = [(etiqueta, list(textos)) for etiqueta, textos in fuentes if textos]
    if not vivos:
        return '', {}

    partes = []
    gastado = {}
    total = 0
    emitida = set()
    llenas = set()   # fuentes cuyo siguiente fragmento ya no cupo
    pendiente = None  # primer fragmento que no cupo: candidato a cola recortada
    indice = 0
    # Round-robin: una ronda toma un fragmento de cada fuente que todavía tenga.
    # Si el fragmento de una fuente no cabe, esa fuente termina, pero las demás
    # siguen: antes se cortaba todo ahí y el RAG general (siempre al final) y las
    # últimas aseguradoras no entraban aunque tuvieran fragmentos más cortos.
    while any(len(textos) > indice and etiqueta not in llenas for etiqueta, textos in vivos):
        for etiqueta, textos in vivos:
            if len(textos) <= indice or etiqueta in llenas:
                continue
            fragmento = (textos[indice] or '').strip()
            if not fragmento:
                continue
            encabezado = '' if etiqueta in emitida else '## %s ##\n' % etiqueta
            costo = len(encabezado) + len(fragmento) + 2  # + separador
            if total + costo > tope:
                llenas.add(etiqueta)
                if pendiente is None:
                    pendiente = (etiqueta, fragmento)
                continue
            partes.append(encabezado + fragmento)
            emitida.add(etiqueta)
            gastado[etiqueta] = gastado.get(etiqueta, 0) + len(fragmento)
            total += costo
        indice += 1
    # La cola recortada va al final, con lo que sobró después de que todas las
    # fuentes metieran sus fragmentos completos.
    if pendiente is not None:
        etiqueta, fragmento = pendiente
        encabezado = '' if etiqueta in emitida else '## %s ##\n' % etiqueta
        restante = tope - total - len(encabezado) - 2
        if restante >= MIN_CHARS_COLA:
            recortado = fragmento[:restante] + '\n[... fragmento recortado ...]'
            partes.append(encabezado + recortado)
            gastado[etiqueta] = gastado.get(etiqueta, 0) + len(recortado)
    return '\n\n'.join(partes), gastado
