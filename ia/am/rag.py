# -*- coding: utf-8 -*-
"""RAG de asistencia médica: perfil sobre la construcción común (ia/rag/construccion.py).

Además del catálogo por aseguradora, cada bróker tiene su MEMORIA propia (un
RagAseguradora con `empresa`): su ficha más los documentos que le cargue el
administrador. Y aquí vive la prueba de conocimiento del panel de RAGs.

Lo propio del ramo es el catálogo que se embebe por aseguradora (todo de cotizador_am):
PlanAM + CoberturaPlanAM + TarifaAM (primas por edad/sexo/dental),
PlanDentalAM/ProcedimientoDentalAM y, si `incluir_reglas`, ReglaRecomendacionAM.
"""
from ia.models import DocumentoRagAseguradora
from ia.rag.construccion import PerfilRag
from ia.rag.espacios import RAMO_AM


# Cuántas líneas de tarifa entran por fragmento. El troceo por tamaño partía la
# tabla donde caía y dejaba fragmentos de precios huérfanos, sin plan.
TARIFAS_POR_FRAGMENTO = 18
MAX_TARIFAS_POR_PLAN = 400
COBERTURAS_POR_FRAGMENTO = 12


def _encabezado_plan(aseguradora, plan):
    return 'Plan de %s: %s (código %s)' % (aseguradora.nombre, plan.nombre, plan.codigo)


def _texto_planes_aseguradora(aseguradora):
    """Cada PlanAM como VARIOS bloques embebibles, uno por tipo de dato.

    Antes era un bloque único (ficha + coberturas + hasta 60 líneas de tarifas)
    que el splitter de 1.200 chars partía donde caía: el deducible quedaba
    ahogado entre precios y los pedazos siguientes perdían el nombre del plan,
    así que "¿cuál es el deducible del plan X?" competía contra la tabla de
    primas. Ahora se emiten por separado:

      1. FICHA — corta y densa en los datos duros (deducible, suma asegurada,
         modalidad, alcance geográfico). Es el fragmento que debe ganar cuando
         preguntan por uno de esos valores.
      2. COBERTURAS — un bloque por categoría del cuadro de cobertura.
      3. TARIFAS — la tabla en tramos de `TARIFAS_POR_FRAGMENTO` filas.

    Todos arrancan con el encabezado del plan, así ningún fragmento queda sin
    saber de qué plan habla.
    """
    from cotizador_am.models import PlanAM, CoberturaPlanAM, TarifaAM
    from ia.am.contexto import ficha_plan
    bloques = []
    planes = PlanAM.objects.filter(aseguradora=aseguradora, status=True).order_by('monto_cobertura')
    for plan in planes:
        encabezado = _encabezado_plan(aseguradora, plan)

        # 1) Ficha del plan: los datos que el cliente pregunta por su nombre.
        bloques.append('\n'.join(
            [encabezado, 'Condiciones y valores del plan:'] + ficha_plan(plan)))

        # 2) Coberturas, un fragmento por categoría del cuadro.
        from collections import OrderedDict
        por_categoria = OrderedDict()
        for c in (CoberturaPlanAM.objects.filter(plan=plan, status=True)
                  .order_by('categoria', 'orden')):
            cat = c.get_categoria_display() if hasattr(c, 'get_categoria_display') else c.categoria
            linea = c.nombre
            if c.valor_texto:
                linea = '%s: %s' % (c.nombre, c.valor_texto)
            por_categoria.setdefault(cat, []).append('  - %s' % linea)
        for categoria, items in por_categoria.items():
            # Una categoría muy larga se parte acá, repitiendo el encabezado; si
            # se dejara al splitter, la segunda mitad quedaría sin plan ni
            # categoría y no la recuperaría ninguna búsqueda.
            for inicio in range(0, len(items), COBERTURAS_POR_FRAGMENTO):
                bloques.append('\n'.join(
                    [encabezado, 'Cobertura — %s:' % categoria]
                    + items[inicio:inicio + COBERTURAS_POR_FRAGMENTO]))

        # 3) Tarifas por tramos, cada tramo con su encabezado. El tope era 60: con
        # sexo × plan dental × rangos de edad se perdían las edades altas (ordenado por
        # sexo y edad, el corte caía siempre al final) y nunca llegaban al RAG.
        tarifas = list(TarifaAM.objects.filter(plan=plan, status=True)
                       .select_related('plan_dental').order_by('sexo', 'edad_min')[:MAX_TARIFAS_POR_PLAN])
        for inicio in range(0, len(tarifas), TARIFAS_POR_FRAGMENTO):
            tramo = tarifas[inicio:inicio + TARIFAS_POR_FRAGMENTO]
            lineas = [encabezado,
                      'Primas mensuales por rango de edad (según sexo y plan dental):']
            for t in tramo:
                dental = t.plan_dental.codigo if t.plan_dental else '—'
                lineas.append('  - Edad %s-%s, sexo %s, dental %s: $%s/mes' % (
                    t.edad_min, t.edad_max, t.sexo, dental, t.prima_mensual))
            bloques.append('\n'.join(lineas))
    return bloques


def _texto_aseguradora(aseguradora):
    """Ficha de la aseguradora: quién es, qué producto vende y cómo se la contacta.

    Al RAG entraban los planes pero no la aseguradora, así que «¿de qué
    aseguradora es este plan?» o «¿qué teléfono tiene la aseguradora?» no tenían
    de dónde salir y el bot derivaba al asesor teniendo el dato en la BD."""
    lineas = ['Aseguradora: %s' % aseguradora.nombre]
    if getattr(aseguradora, 'nombre_producto', ''):
        lineas.append('Producto de asistencia médica: %s' % aseguradora.nombre_producto)
    if getattr(aseguradora, 'vigencia_anio', None):
        lineas.append('Año de vigencia del tarifario: %s' % aseguradora.vigencia_anio)
    if (getattr(aseguradora, 'descripcion', '') or '').strip():
        lineas.append('Descripción: %s' % aseguradora.descripcion.strip())
    if getattr(aseguradora, 'telefono', ''):
        lineas.append('Teléfono de la aseguradora: %s' % aseguradora.telefono)
    if getattr(aseguradora, 'direccion', ''):
        lineas.append('Dirección: %s' % aseguradora.direccion)
    return ['\n'.join(lineas)] if len(lineas) > 1 else []


def _texto_dentales_aseguradora(aseguradora):
    from cotizador_am.models import PlanDentalAM, ProcedimientoDentalAM
    bloques = []
    for pd in PlanDentalAM.objects.filter(aseguradora=aseguradora, status=True).order_by('codigo'):
        lineas = ['Plan dental de %s: %s (código %s), recargo mensual +$%s' % (
            aseguradora.nombre, pd.nombre, pd.codigo, pd.recargo_mensual or 0)]
        procs = ProcedimientoDentalAM.objects.filter(plan_dental=pd, status=True).order_by('categoria', 'orden')
        for p in procs:
            copago = ' (copago $%s)' % p.copago if p.copago else ''
            lineas.append('  - %s: %s%s' % (p.categoria or 'General', p.procedimiento, copago))
        bloques.append('\n'.join(lineas))
    return bloques


def _texto_reglas_aseguradora(aseguradora):
    from cotizador_am.models import ReglaRecomendacionAM
    bloques = []
    reglas = (ReglaRecomendacionAM.objects
              .filter(plan__aseguradora=aseguradora, status=True)
              .select_related('plan').order_by('prioridad', 'pk'))
    for r in reglas:
        cond = r.descripcion_condiciones() if hasattr(r, 'descripcion_condiciones') else ''
        bloques.append(
            'Regla de recomendación "%s" (prioridad %s): cuando %s → se recomienda el plan '
            '%s. Razón: %s' % (r.nombre, r.prioridad, cond, r.plan.codigo if r.plan else 'N/D', r.razon))
    return bloques


def _texto_empresa(empresa):
    """Ficha del broker para su memoria propia: quien es y como se lo contacta.

    Es el piso de la memoria — lo que el sistema ya sabe del broker sin que nadie lo
    escriba. Lo demas lo carga el administrador como documentos: horarios, formas de
    pago, promociones, lo que ese broker responda distinto al resto.
    """
    lineas = ["Broker: %s" % empresa.nombre]
    if getattr(empresa, "razon_social", ""):
        lineas.append("Razon social: %s" % empresa.razon_social)
    if getattr(empresa, "documento", ""):
        lineas.append("RUC / documento: %s" % empresa.documento)
    if getattr(empresa, "telefono", ""):
        lineas.append("Telefono / WhatsApp: %s" % empresa.telefono)
    if getattr(empresa, "correo_contacto", ""):
        lineas.append("Correo de contacto: %s" % empresa.correo_contacto)
    if getattr(empresa, "direccion", ""):
        lineas.append("Direccion: %s" % empresa.direccion)
    duenio = getattr(empresa, "usuario", None)
    if duenio is not None:
        nombre = duenio.get_full_name() or duenio.username
        if nombre:
            lineas.append("Asesor responsable: %s" % nombre)
        if getattr(duenio, "email", ""):
            lineas.append("Correo del asesor: %s" % duenio.email)
    try:
        lineas.append("Portal del broker: %s" % empresa.url)
    except Exception:
        pass
    return ['\n'.join(lineas)] if len(lineas) > 1 else []


class RagAsistenciaMedica(PerfilRag):
    RAMO = RAMO_AM
    EDITORIAL = 'am'
    TAREA = 'rag_am'
    TAREA_PREPARAR = 'preparar_am'
    CAMPO_ASEGURADORA = 'aseguradora'
    ETIQUETA = 'RAG AM'
    LOG = 'construir_rag_am'
    CLAVE_META = 'rag_am'

    def modelo(self):
        from ia.models import RagAseguradora
        return RagAseguradora

    def modelo_documento(self):
        return DocumentoRagAseguradora

    def modelo_conversacion(self):
        from ia.models import ConversacionIA
        return ConversacionIA

    def documentos_catalogo(self, rag, manager):
        """Ficha de la aseguradora, planes (ficha, coberturas, tarifas), dental y,
        si `incluir_reglas`, las reglas del decision engine. En la memoria de un
        bróker, su ficha (los documentos los suma la construcción común)."""
        if rag.es_general:
            return []
        if rag.empresa_id:
            return [doc for bloque in _texto_empresa(rag.empresa)
                    for doc in manager.docs_desde_texto(bloque, metadata={'tipo': 'empresa_am'})]
        if not rag.aseguradora_id:
            return []
        aseguradora = rag.aseguradora
        fuentes = [('ficha_aseguradora_am', _texto_aseguradora(aseguradora)),
                   ('plan_am', _texto_planes_aseguradora(aseguradora)),
                   ('dental_am', _texto_dentales_aseguradora(aseguradora))]
        if rag.incluir_reglas:
            fuentes.append(('regla_am', _texto_reglas_aseguradora(aseguradora)))
        documentos = []
        for tipo, bloques in fuentes:
            for bloque in bloques:
                documentos.extend(manager.docs_desde_texto(bloque, metadata={'tipo': tipo}))
        return documentos

    def aseguradoras_de(self, cotizacion):
        return set(cotizacion.planes_cotizados.filter(status=True).values_list('aseguradora_id', flat=True))


RAG_AM = RagAsistenciaMedica()


def construir_rag_aseguradora_am(rag):
    """(Re)construye el índice completo de un RAG AM. Devuelve {'error', 'message'[, 'aviso']}."""
    return RAG_AM.construir(rag)


def mantener_rags_al_abrir_am_background(conversacion):
    """Deja listos los RAGs de la cotización FUERA del request (cola persistente)."""
    return RAG_AM.encolar_preparacion(conversacion)


def probar_conocimiento_rag(rag, pregunta, empresa):
    """Pregunta de prueba contra UN solo RAG, desde el panel.

    Sirve para responder "¿este RAG sabe lo que creo que sabe?" sin abrir el
    cotizador y simular un cliente. Consulta SOLO el espacio de este RAG (no las
    tres capas del chat), devuelve los fragmentos que recuperó y la respuesta que
    el asistente daría con ellos.

    La paga la ApiKey ADMINISTRATIVA (`CredencialIA.administrativa`), no la del
    bróker: probar el conocimiento es una tarea del sistema, igual que vectorizar
    o resumir historiales, y no tiene por qué depender de quién miró la pantalla
    ni comerse el límite diario de un bróker que no preguntó nada. Las keys por
    empresa son SOLO para el chat de los clientes en el cotizador.

    Por lo mismo el `ConsumoIA` va con `empresa=None`, como el de embeddings: se
    ve en Consumo con origen `prueba_rag` y contra la llave que lo pagó. El hilo
    (`ConversacionIA`, uno por RAG) sí queda etiquetado con la empresa del RAG
    para poder encontrarlo, pero el gasto no se le imputa.

    Devuelve un dict `{'error': bool, 'message': str, ...}`. Nunca lanza.
    """
    import time

    from ia.consumo.precios import ORIGEN_PRUEBA_RAG, costo_usd as costo_de
    from ia.funciones.registros import registrar_traza_rag
    from ia.motor.sanitizar import sanitizar_entrada
    from ia.rag.vectorstore import buscar_conocimiento
    from ia.models import ConversacionIA, CredencialIA, MensajeIA
    from ia.consumo.registro import registrar_consumo
    from ia.providers import get_provider
    from ia.am.prompts import (PROMPT_SISTEMA_AM_CIERRE,
                                              PROMPT_SISTEMA_AM_REGLAS,
                                              BOT_NOMBRE_DEFAULT)

    pregunta = sanitizar_entrada(pregunta or '').strip()
    if not pregunta:
        return {'error': True, 'message': 'Escriba una pregunta para probar el RAG.'}
    if not rag.tiene_rag():
        return {'error': True, 'message': 'Este RAG todavía no está construido. Constrúyalo primero.'}

    credencial = CredencialIA.administrativa()
    if credencial is None:
        return {'error': True, 'message': (
            'No hay ninguna ApiKey IA marcada como predeterminada para tareas '
            'administrativas. Márquela en Asistente IA → ApiKeys.')}

    inicio = time.time()
    proveedor_emb, key_emb, url_emb = rag.credenciales_embeddings_completas()
    fragmentos = buscar_conocimiento(
        rag.vectorstore_path, pregunta, k=6, proveedor=proveedor_emb,
        api_key=key_emb or None, base_url=url_emb or None)
    latencia_rag = int((time.time() - inicio) * 1000)
    registrar_traza_rag(
        empresa=empresa, ramo='am', rag=str(rag), consulta=pregunta, textos=fragmentos,
        latencia_ms=latencia_rag, motor='hibrido' if key_emb else 'bm25')

    if not fragmentos:
        return {'error': False, 'sin_fragmentos': True, 'fragmentos': [],
                'latencia_rag_ms': latencia_rag,
                'message': 'El RAG no devolvió ningún fragmento para esa pregunta. '
                           'No se llamó al modelo, así que no hubo consumo.'}

    contexto = '\n\n'.join('--- %s' % f for f in fragmentos)
    bloque_contexto = ('=== CONTEXTO ===\nCONOCIMIENTO DE LAS ASEGURADORAS:\n%s\n'
                       '=== FIN DEL CONTEXTO ===' % contexto)
    duenio = rag.empresa or empresa
    prefijo = '\n\n'.join([
        PROMPT_SISTEMA_AM_REGLAS.format(
            nombre_bot=BOT_NOMBRE_DEFAULT,
            nombre_empresa=getattr(duenio, 'nombre', '') or 'el bróker'),
        bloque_contexto,
    ])
    system_prompt = '\n\n'.join([prefijo, PROMPT_SISTEMA_AM_CIERRE])

    try:
        provider = get_provider(credencial.proveedor)
        modelo = credencial.modelo_efectivo()
        llm = provider.get_llm(
            apikey=credencial.api_key, model_name=modelo,
            max_output_tokens=800, temperature=0.2,
            base_url=(credencial.base_url or '').strip() or None)
        mensajes = [provider.mensaje_sistema(prefijo, '', PROMPT_SISTEMA_AM_CIERRE),
                    ('human', pregunta)]
        ai_message = llm.invoke(mensajes)
        # `length` = el modelo se quedó sin presupuesto de salida. Sin esto, una
        # respuesta cortada a media frase se lee como si el RAG no supiera más.
        motivo_fin = (getattr(ai_message, 'response_metadata', {}) or {}).get('finish_reason') or ''
        respuesta = getattr(ai_message, 'content', '') or ''
        if isinstance(respuesta, list):
            respuesta = ''.join(
                p.get('text', '') if isinstance(p, dict) else str(p) for p in respuesta)
        respuesta = respuesta.strip()
        tokens_entrada, tokens_salida = provider.extract_tokens(ai_message)
        tokens_cacheados = provider.tokens_cacheados(ai_message)
    except Exception as e:
        registrar_log_ia('prueba_rag', str(e), empresa=rag.empresa, nivel='error',
                         tb=traceback.format_exc(),
                         metadatos={'rag_id': rag.pk, 'credencial': credencial.nombre})
        return {'error': True, 'message': 'El modelo no respondió: %s' % e}

    if not respuesta:
        return {'error': True, 'message': 'El proveedor devolvió una respuesta vacía.'}

    tokens_estimados = False
    if not tokens_entrada and not tokens_salida:
        tokens_entrada = (len(system_prompt) + len(pregunta)) // 4
        tokens_salida = len(respuesta) // 4
        tokens_estimados = True
    latencia_ms = int((time.time() - inicio) * 1000)

    # Una conversación por RAG y bróker: las pruebas sucesivas se acumulan en el
    # mismo hilo en vez de ensuciar el listado con una fila por pregunta.
    clave = 'prueba-rag-%s' % rag.pk
    conversacion = ConversacionIA.todos.filter(
        session_key=clave, status=True).order_by('-id').first()
    if conversacion is None:
        conversacion = ConversacionIA.objects.create(
            empresa=(rag.empresa or empresa), session_key=clave, etapa='prueba',
            origen='sistema')
    MensajeIA.objects.create(conversacion=conversacion, role='human', contenido=pregunta[:4000])
    msg_ai = MensajeIA.objects.create(
        conversacion=conversacion, role='ai', contenido=respuesta,
        proveedor=provider.name, modelo=modelo)

    registrar_consumo(
        empresa=None, conversacion=None, origen=ORIGEN_PRUEBA_RAG,
        tokens_entrada=tokens_entrada, tokens_salida=tokens_salida,
        modelo=modelo, proveedor=provider.name, credencial=credencial,
        base_url=credencial.base_url or '',
        metadatos={'am_conversacion_id': conversacion.pk, 'rag_id': rag.pk,
                   'pregunta': pregunta[:500], 'respuesta': respuesta[:1000],
                   'latencia_ms': latencia_ms, 'prompt_sistema': system_prompt[:5000],
                   'modo': 'prueba_rag', 'streaming': False,
                   'credencial': credencial.nombre, 'finish_reason': motivo_fin,
                   'tokens_estimados': tokens_estimados, 'tokens_cacheados': tokens_cacheados,
                   'contexto': {'rags_consultados': [str(rag)],
                                'chars_contexto_rag': len(contexto),
                                'chars_contexto_cotizacion': 0,
                                'fragmentos': len(fragmentos),
                                'latencia_rag_ms': latencia_rag,
                                'motor_rag': 'hibrido' if key_emb else 'bm25'}})

    return {
        'error': False,
        'respuesta': respuesta,
        'fragmentos': fragmentos,
        'modelo': modelo,
        'proveedor': provider.name,
        'tokens_entrada': tokens_entrada,
        'tokens_salida': tokens_salida,
        'tokens_total': tokens_entrada + tokens_salida,
        'tokens_estimados': tokens_estimados,
        'tokens_cacheados': tokens_cacheados,
        'costo': str(costo_de(modelo, tokens_entrada, tokens_salida)),
        'prompt_sistema': system_prompt,
        'truncada': motivo_fin == 'length',
        'latencia_ms': latencia_ms,
        'latencia_rag_ms': latencia_rag,
        'motor_rag': 'Texto + Semántica' if key_emb else 'Texto (BM25)',
        'credencial': credencial.nombre,
        'conversacion_id': conversacion.pk,
        'mensaje_id': msg_ai.pk,
    }
