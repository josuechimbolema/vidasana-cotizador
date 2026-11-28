# Changelog — backcotizador

Formato: [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/).

## [No publicado]

### Añadido (port IA de mgaseguros, fase 4: voz)
- **ALMA habla.** Botón «Hablar» en el chat del cotizador: una llamada a pantalla completa con
  avatar, que usa la MISMA conversación del chat (cada turno hablado queda en el hilo). Dos
  motores, según la ApiKey de voz elegida, nunca según el código:
  - **Chatbot + voz**: el mismo cerebro del chat contesta corto y hablable; la boca es la voz
    del navegador ($0), un servidor propio Edge o Piper ($0) o Gemini TTS (por frase).
  - **Gemini Live**: el navegador habla directo con Google con un token efímero de un solo uso
    que lleva el prompt y las herramientas sellados; ALMA consulta precio, coberturas,
    conocimiento y contacto del asesor, y cada consulta deja una tarjeta en pantalla.
- **Escucha** en Opera, Brave y Firefox: Whisper propio por URL ($0), Whisper dentro del
  navegador o Gemini; Chrome, Edge y Safari usan su reconocimiento propio.
- **Laboratorio de voz** (`/ia/admin/laboratorio-voz/`): elegir modo, ApiKey, voz, avatar y
  detección de voz; escuchar muestras; llamada de prueba sobre una cotización real con
  métricas; editar textos e instrucciones del asistente y **versionarlos** (borrador →
  publicar → volver a cualquier versión). Los parámetros del asistente se publican desde
  «IA del sistema».
- **Encendido por bróker**: «Voz del asistente en el cotizador» en Asistente por empresa.
- Protecciones del endpoint público: la voz solo lee lo que ALMA dijo, topes por hora por
  sesión, IP y bróker, llamadas marcadas por sesión y turnos de Live idempotentes.
- Conversaciones IA marca los mensajes de voz y cómo sonaron; «Probar» en ApiKeys prueba de
  verdad las de voz (Live emite sesión, TTS devuelve audio).
- `static/ia/voz/` trae los modelos de VAD y Whisper para el navegador (~111 MB).

### Añadido (port IA de mgaseguros, fase 3)
- **Motor de turnos común** (`ia/motor/chat.py`, `MotorChat`) y ALMA como perfil encima
  (`ia/am/`): prompts, pantallas, contexto, herramientas, RAG, bienvenidas y versionado. El
  motor hace los atajos sin modelo, el caché semántico, el contexto partido por volatilidad,
  la llamada resiliente (429, respuesta vacía por razonamiento, aviso de bloqueo del
  proveedor), el tool-calling opcional, el failover con cuarentena y el cobro de turnos
  cortados o vacíos.
- **Cinco pantallas** (cotizar, volver a cotizar, planes, cotización enviada, emisión), cada
  una con su rol en el prompt, sus textos en el widget y una **bienvenida con datos reales**:
  cuántos planes y desde cuánto, el plan elegido con su precio, el plan que está emitiendo.
  Antes de cotizar el endpoint exige un token firmado por la página: sin él no gasta el LLM.
- **La tabla de coberturas viaja solo cuando la pregunta la necesita** (precio, deducible y
  contacto están en la ficha), y si un plan no trae la carencia de maternidad se le dice al
  modelo explícito para que no la tome de otra fila.
- **Revisión de la salida** (`ia/motor/salida.py`): una respuesta que copia el prompt se
  reemplaza por un aviso honesto; cada `$` se verifica contra el contexto y los montos sin
  respaldo se marcan en el consumo y en el log (y esa respuesta no entra a las cachés); el
  ánimo del cliente (frustración, enojo, urgencia, duda) cambia el tono del turno; el voseo
  se corrige a tuteo.
- **Conocimiento editorial**: un 👍 ya no enseña solo al conocimiento de todos los brókers;
  deja una propuesta pendiente que un administrador aprueba con su fuente en la pantalla
  nueva **Operación IA** (`/ia/admin/operacion/`), junto a la cola de trabajos y las tarifas
  con fecha. Aprobar o retirar reconstruye el RAG general.
- **Versionado de ALMA** (`ia/versiones.py`): textos, instrucciones extra y parámetros
  salen de la versión activa; cada conversación guarda con qué versión nació.
- **Costo por respuesta exacto** en Conversaciones IA: cada consumo lleva el `mensaje_id`
  de la respuesta que pagó, y los intentos del mismo turno se suman a ella.
- `ia/rag/`: construcción por perfil con huella de fuentes (el cron no rehace lo que no
  cambió), OCR y limpieza de PDFs, publicación de índices con candado, credencial central
  de embeddings y planes cotizados priorizados en la búsqueda. La memoria propia de cada
  bróker se conserva.

### Corregido (fase 3)
- Gemini con razonamiento cortaba la respuesta a media frase: la reserva de *thinking* que
  ya se había medido acá se había perdido en la versión de mgaseguros; se restauró.
- Al retirar el último conocimiento aprobado, el índice general quedaba con lo retirado.

### Añadido (port IA de mgaseguros, fase 2)
- **Paquetes nuevos en `ia/`** con el mismo orden que mgaseguros: `ia/red` (errores de
  proveedor, HTTP trazado, presupuesto de 90 s y 6 llamadas por turno, tope por minuto,
  idempotencia, SSE), `ia/operacion` (cola, trazas, flags, alertas, optimizador),
  `ia/consumo` (precios, tarifas con vigencia, registro, emparejado por `mensaje_id`) y
  `ia/motor` (saneo). Lo que vivía suelto en `ia/funciones/` y `ia/constantes/` se movió ahí.
- **Cola persistente en Postgres** (`TrabajoIA`, SKIP LOCKED, arrendamiento de 45 s, 3
  intentos) y worker `manage.py procesar_cola_ia` con unidad `vidasana-ia-worker@.service`.
  Reemplaza los hilos sueltos de resumen de memoria, preparación de RAGs y aprendizaje por 👍.
  Sin worker vivo (desarrollo), cada trabajo corre en un hilo de respaldo.
- **Cuarentena de ApiKeys**: una llave que cae por credencial o cupo agotado queda en pausa
  10 min y el turno va directo a la de respaldo (otro proveedor, solo de uso chatbot). Un 429
  de ritmo no la pausa.
- **Tarifas con vigencia** (`TarifaIA`) y región de facturación en ApiKeys: cada consumo
  guarda la fotografía de la tarifa con que se calculó.
- **Tope por minuto** del chat público (8 mensajes por conversación, 30 por IP; editables con
  `IA_TOPE_MINUTO_CONVERSACION` / `IA_TOPE_MINUTO_IP`).
- Proveedores: streaming con uso real de tokens, firmas de pensamiento de Gemini 3, lotes de
  100 textos en embeddings de Gemini, DeepSeek con los nombres vigentes, Huawei V4 sin
  razonamiento en respuestas cortas y conteo de caché de Claude.
- Precios nuevos: TTS de Gemini 3.8, DeepSeek flash/v4-pro, Claude Opus 4.7 corregido y
  tarifa multimodal de Gemini Live.

### Corregido
- «Probar» en ApiKeys probaba todo como chat y apagaba por error una llave de embeddings o de
  voz: ahora prueba según el uso.
- Encender el asistente de un bróker solo ofrece ApiKeys de uso chatbot.
- El widget manda `turno_id`: repetir la misma frase ya no devuelve la respuesta anterior.
- El formulario de ApiKeys muestra la llave guardada; en blanco, se conserva.

### Añadido (port IA de mgaseguros, fase 1)
- **ApiKeys por uso**: `CredencialIA.uso` (chatbot, voz, lectura de PDFs, embeddings). El
  selector de «Asistente por empresa» ofrece solo las de chatbot y el de embeddings solo las
  de embeddings; el listado de ApiKeys filtra y muestra el uso.
- **IA del sistema** agrupada en Servidores, Tarifa de Ollama, Servicios de voz (Edge, Piper,
  Whisper, API nativa y WebSocket de Gemini Live) y Botón del chat, más un resumen de
  «Llaves por uso».
- `scripts/carga_apikey.py`: escribe los parámetros IA y crea/actualiza una ApiKey por uso.
  Las llaves se leen de `CRED_IA_GEMINI_KEY` / `CRED_IA_OLLAMA_KEY`; sin variable, se omite.
- Modelos `VersionAgente` (borrador → publicada → activa) y `TrabajoIA` (cola en Postgres
  con `empresa` explícita), `MensajeIA.canal`/`traza_voz` y `ConversacionIA.version_agente`.
- **Usuarios**: acciones «Roles» y «Estado de la cuenta» (switches) en cada tarjeta.
- `PRODUCT.md` (contexto de impeccable) y `.impeccable/config.json` limpio.

### Cambiado
- **Caché `general` compartido** (`DatabaseCache`, tabla `cache_compartido`): cuarentena de
  llaves, topes e idempotencia se ven igual desde todos los workers. En cada entorno hay que
  correr `manage.py createcachetable` una vez.
- **El selector del topbar habla de roles, no de grupos.** «Grupo activo / Todos mis grupos»
  pasó a «Ver como / Todos mis roles»; la cabecera del menú dice con qué rol se está viendo y
  el selector solo aparece si la persona tiene más de un rol. Debajo sigue siendo el `Group`
  de Django y sigue filtrando solo el sidebar, no el permiso.
- **Skills de Claude Code** traídas de backmanagercne y mgaseguros: `chatbot-flow-design`,
  `chatbot-analytics`, `codebase-design`, `domain-modeling`, `grilling`,
  `improve-codebase-architecture`, `rag-blueprint`, `langchain-fundamentals`,
  `langchain-dependencies`, `design-taste-frontend`, cada una con su nota de precedencia.

### Añadido
- **Mantenimiento de clientes** (`/cotimedica/admin/clientes/`): listado con búsqueda por
  cédula, nombre, correo o teléfono, alta y edición en modal, ficha con las cotizaciones y
  emisiones de esa persona, y baja lógica. Acotado por `tenant_origen`: dentro del dominio de
  un bróker se ven solo los clientes que entraron por su portal.
- Base del proyecto: `core`, `autenticacion`, `seguridad`, `area_geografica`, `public`, `pwa`.
- Base de datos `cotizadortenant` restaurada y saneada; historial de migraciones regenerado
  desde cero con verificación columna por columna contra los modelos.
- Documentación de agente para el objetivo nuevo: `CLAUDE.md`, `.ai/agents/`, `.ai/context/`,
  `.ai/skills/` (patrones de Django, forms+AJAX y SweetAlert heredados de `mgaseguros`).

### Eliminado

- **Codigo muerto barrido con AST** (revision de las 9 apps): `core/funcionesweasyprint.py`
  —duplicado muerto de `core/weasyprint.py`, que es el que genera los PDF—,
  `core/funciones_excel_panda.py` y `seguridad/funciones_cron.py`, que nadie importaba;
  `RequestInsuredVB` / `RequestDependentVB` con sus URLs (el prefill por cedula lo hace
  `consulta_cedula.py`); `_es_falla_interna`, que quedo sin uso al mostrar el detalle
  tecnico del error siempre; cuatro templates sin referencias (`public/base.html`,
  `email/email_default.html`, `email/registro_usuario.html` y el correo de venta cruzada de
  vehiculos, fuera del alcance); y 3,4 MB de librerias estaticas que ningun template carga
  (`static/lib/`, `static/lightbox/`, `static/snackbar/`, `static/webpush/`).

- **El webhook AM** (`cotizador_am/view_webhook.py` y `cotizador_am/services/webhook_am.py`,
  560 líneas). No se usa en este proyecto y, de hecho, **nunca llegó a estar ruteado**:
  ninguna URLconf lo montaba, así que no respondía a ninguna petición. Con él se fueron
  `_enviar_correo_aviso_falla` —que solo llamaba el webhook y ya no llamaba nadie— y los tres
  orígenes `webhook_*` de `ORIGEN_CHOICES`, que ninguna cotización usaba (migración 0007).
  La única puerta de cotización queda el portal público.
- **Modelos de póliza** (`cotizador_am/models_poliza.py`: PolizaAM, Dependiente, Carencia,
  Cobertura, Copago, Preexistencia). Herencia del port: el alcance de este proyecto termina
  en la emisión — no hay pólizas ni gestión post-venta. Nadie los usaba, sus seis tablas
  estaban vacías y se dieron de baja con la migración 0006.
- **Las seis aseguradoras ajenas de `validar_login_api`** (Zurich, AIG, Generali, Chubb,
  Aseguradora del Sur, Atlántida) y sus claves en `CLAVES_CONOCIDAS`. Importaban
  `mgaseguros.settings`, que acá no existe, así que las seis devolvían "Error al validar";
  ninguna otra parte del proyecto las nombraba. Queda Vida Buena, la única integración real,
  más las claves de consulta por cédula. El módulo pasó de 397 a 205 líneas.- Apps del producto anterior: `agents_ai`, `crm`, `monitoreo`, `moodle`, `deploy`,
  `cron_jobs`, `cronjob`, y las pantallas que dependían de ellas.
- Celery y Redis: sin tareas de fondo ni cache compartido. `CACHES` pasa a `LocMemCache`.
- Stack de IA de `requirements.txt` (49 paquetes). Vuelve al portar el core desde `mgaseguros`.
- Vault de documentación y material del producto anterior.

- Capa `Empresa` (dueño en `Empresa.usuario`, sin tabla puente), `EmpresaMiddleware` que la
  resuelve por host y `EmpresaManager` que filtra por defecto.
- `cotizador_am`: catálogo, cotización del grupo familiar, PDFs y portal público de 3 pasos.
- Emisión en línea Vida Buena, con credenciales por empresa y trazabilidad de las llamadas.
- `ia`: asistente sobre proveedores propios por HTTP (Claude, OpenAI, Gemini, DeepSeek, Huawei,
  Ollama) — sin langchain ni vector store externo.
- Módulo de tenants, credenciales de APIs con pantalla propia y `VisitaEmpresa`.
- **Catálogo LLM** (`/ia/admin/catalogo-llm/`, tabla `ia.ModeloLLM`): mantenimiento de los
  modelos y sus tarifas por 1M de tokens, agrupado por proveedor y con link a la lista de
  precios oficial de cada uno. La tabla MANDA sobre los dicts de `ia/constantes/`, que
  quedan como semilla y respaldo: corregir un precio o dar de alta un modelo ya no exige
  deploy. Lo consumen las funciones de consumo (`costo_usd`, `costo_usd_ollama`) y el
  selector de modelos de las ApiKeys. Semilla en `scripts/seed_catalogo_llm.py`.
- `scripts/traer_credenciales_produccion.py`: trae de la base de producción de broktech,
  en SOLO LECTURA, las credenciales de API que el bróker tenía registradas en `mgaseguros`
  y las deja en la `ConfiguracionCredenciales` de acá (traduce `tenant_id`→`empresa_id` y
  el catálogo de aseguradoras). Generaliza al de Vida Buena, que solo miraba esa API.

### Cambiado
- **El cliente sale de la tabla de usuarios.** Quien cotiza ya no se da de alta como
  `autenticacion.Usuario` con contraseña inutilizable: vive en `cotizador_am.Cliente`, tabla
  propia y global (una persona, una fila), con el bróker de origen sellado en `tenant_origen`
  —la misma forma que `mantenimiento.Clientes` de mgaseguros—. `CotizacionAM.cliente` y
  `EmisionAM.cliente` apuntan ahí. Migraciones 0004→0008: 18 cotizaciones y 7 emisiones
  repuntadas, 9 filas duplicadas fusionadas en 6 personas.
- **Una sola pantalla de usuarios.** «Administrativos» y «Clientes» eran la misma tabla partida
  por una marca de perfil que ya no existe; quedó `/autenticacion/usuario/` → «Usuarios», con
  todos los usuarios, filtro por grupo y las funciones que antes vivían solo en Clientes (carga
  masiva por Excel, generar/reparar tenant, ver empresa). `/autenticacion/personas/` redirige.
- **El rol de una persona es su `Group`.** Se eliminaron `PerfilCliente` y
  `PerfilAdministrativo` (marcas sin datos propios que duplicaban lo que el grupo ya decía) y
  el campo `perfil` de `Modulo`/`ModuloGrupo`. El selector del topbar dejó de ser «perfil
  activo» y pasó a ser **grupo activo** (`Todos mis grupos` o uno solo), que filtra el sidebar
  pero **no** el acceso: `secure_module` sigue mirando todos los grupos del usuario.
- **El error de la aseguradora se muestra tal cual.** Un 5xx de Vida Buena ya no se reemplaza
  por «presenta un problema técnico»: el modal muestra el código HTTP, el mensaje y el
  `archivo:línea` que devuelve su API. El stack completo sigue solo en la trazabilidad.
- **«Credenciales IA» pasa a llamarse «ApiKeys IA»** (menú, título y pantalla). El nombre
  viejo se confundía con `/seguridad/credenciales/`, que son las llaves de las
  aseguradoras: son dos cosas distintas. La pantalla explica ahora qué junta una ApiKey
  (proveedor, modelo, endpoint y llave), quién la elige y dónde se ve su gasto.
- **Emisiones AM** (`/cotimedica/admin/emisiones/`): lo emitido, en un listado propio. Hasta
  ahora había que entrar cotización por cotización o leer la trazabilidad. Filtra por bróker,
  estado, fechas y busca por contratante, cédula, Nº de póliza o de cotización; resume
  emitidas, creadas, en error y prima mensual del período. El detalle NO se duplicó: el modal
  es el mismo partial que ya usa Cotizaciones AM.
- **El asistente aparece desde el paso 1 del cotizador.** Antes había que cotizar para
  poder preguntar, y la mayoría de las dudas («qué cubre», «qué es el deducible», «hay
  plan dental») llegan antes de cargar un solo dato. `ConversacionIA.cotizacion` admite
  vacío y hay una etapa nueva, «antes de cotizar»: sin cotización el asistente responde
  solo con la base de conocimiento y tiene prohibido inventar precios.
- **Memoria por bróker** (`RagAseguradora.empresa`): lo suyo — su gente, sus horarios, sus
  formas de pago, sus promociones. NO reemplaza al RAG de la aseguradora, lo complementa:
  el asistente consulta las tres capas en el mismo turno (catálogo de la aseguradora +
  memoria del bróker + aprendizaje) y el presupuesto de contexto se reparte entre las que
  respondieron. No hizo falta ni una tabla nueva: cada capa vive en su espacio de
  vectorstore (`SCOPE_EMPRESA`, que ya estaba declarado en `espacios.py` sin usarse).
- **ApiKey predeterminada** (`CredencialIA.predeterminada`): la llave que usa el sistema
  cuando la tarea no es de ningún bróker — vectorizar la base de conocimiento, el juez del
  banco de pruebas, los resúmenes. Solo puede haber una (marcar otra desmarca la anterior)
  y su gasto se registra igual que el de cualquier otra: el consumo de embeddings ahora se
  le imputa. Encabeza la cascada de `credenciales_embeddings`, que antes salía a buscar la
  key en otros RAGs y en las configuraciones de empresa.
- **Troceo por títulos del material del RAG** (`ia/rag/chunk_semantico.py`, portado de
  `agents_ai` y adaptado al vocabulario de seguros): un condicionado se corta por sus
  cláusulas —CLÁUSULA, EXCLUSIONES, CARENCIAS, PREEXISTENCIAS, numeración jerárquica— en vez
  de cada 1.200 caracteres, así una exclusión no queda partida al medio ni un fragmento
  pierde de qué cláusula habla. Cada fragmento lleva su `titulo_seccion`. Un documento sin
  títulos reconocibles sigue con el corte por tamaño de siempre.
- El RAG indexa la ficha de la aseguradora (nombre, producto, vigencia, contacto), que antes
  no entraba, y TODAS sus tarifas.
- **Conversaciones IA** (`/ia/admin/conversaciones/`): qué le preguntan al asistente, por
  bróker y fechas. Filtra por etapa, calificación (👍/👎/sin calificar) y busca dentro del
  texto de los mensajes; «Ver hilo» abre la conversación completa en burbujas con el modelo
  que contestó cada turno y qué quedó aprendido en la base. El consumo de cada conversación
  sale de `metadatos[am_conversacion_id]` (el FK `ConsumoIA.conversacion` es legacy y el motor
  AM no lo usa) y se agrega en bloque para toda la página, no una consulta por fila.
- **Lectura del período** en Consumo y gasto (`ia/funciones/reportes_consumo.py`): cuánto
  cuesta y cuánto tarda una respuesta (promedio y p95), qué parte del gasto es andamiaje
  (indexar, resumir) y no conversación, cuántos tokens sirvió el caché del proveedor y cuánto
  ahorró, cuántas respuestas salieron por el camino de respaldo, la proyección mensual al
  ritmo del período, y qué brókers están cerca de su límite de gasto.
- **ApiKeys IA con acciones propias**, tomadas de `backmanageria`: **Probar ApiKey** (y
  «Probar todas») golpea al proveedor con un prompt mínimo, mide la latencia y clasifica el
  error — `auth`/`quota`/`error` apagan la llave, `modelo` y `contenido` NO (la credencial
  está bien: falla el modelo elegido o el proveedor filtró ese texto). El resultado queda en
  la fila (`ultima_prueba`, `ultimo_estado`, `ultimo_error`, `ultima_latencia`) y el listado
  avisa cuántas llaves nunca se probaron. **Ver consumo** abre el desglose de esa llave
  (totales, día por día, por origen, por empresa y por modelo) y **Ver trazabilidad** entra a
  Consumo y gasto ya filtrado por esa credencial — el detalle llamada por llamada no se
  duplicó: vive donde siempre estuvo. Además: encender/apagar y limpiar el error.
- El listado de ApiKeys muestra llamadas, tokens y costo acumulados de cada llave, filtro por
  estado (apagadas / con error / sin probar) y el endpoint de cada una.
- El modelo de una ApiKey se elige de un desplegable acotado al proveedor, alimentado por
  el Catálogo LLM, con opción de escribir un tag propio (Ollama).
- «Consumo y gasto» marca con **Tarifa estimada** los modelos que se están usando y no
  tienen tarifa en el catálogo: ese gasto salió del precio genérico, no del real.
- **Tenants es ahora el administrador unico del entorno.** `/seguridad/empresas/` miraba el
  mismo modelo `Empresa` y era la unica pantalla con el alta y la edicion: su CRUD (alta,
  edicion de marca, eliminar, marcar por defecto) se movio a `/seguridad/tenants/` y esa
  pantalla se retiro, junto a su fila en el menu.
- Credenciales de API: boton **Probar conexion** (global y por fila) que golpea el catalogo
  de planes de la aseguradora y abre lo que devolvio — estado HTTP, latencia, el curl
  equivalente y el cuerpo de la respuesta. El token va enmascarado: esta pantalla se pega en
  tickets y ahi es donde se filtran las llaves. No cachea ni deja traza: es diagnostico, no
  una llamada del negocio.
- `.vb-pre` no tenia NINGUNA regla: sus estilos vivian en las dos hojas inexistentes que se
  quitaron de trazabilidad. El curl y la respuesta se ven de nuevo, ahora en
  `static/css/core/consola_api.css`, compartido por trazabilidad y credenciales.
- Trazabilidad lleva a editar las credenciales de la aseguradora con un boton, en vez de que
  haya que saber en que modulo viven.
- El campo `valor` de una credencial salia sin estilo: `CredencialApiForm` reemplazaba el
  widget DESPUES de que la base le pusiera las clases, y el modelo ya daba un Textarea. La
  plantilla ademas ignoraba el ancho que pide cada campo.
- Cada tarjeta de tenant dice SIEMPRE si su asistente IA esta activo, apagado o encendido
  sin credencial, con su interruptor a la vista. Antes solo se veia cuando estaba encendido:
  apagado, la tarjeta no se distinguia de un tenant sin IA configurada.
- `ConfiguracionIAEmpresa.tokens_consumidos_hoy` y `costo_consumido_mes` llamaban a
  `_ahora_local`, que se habia mudado a `ia.funciones.registros`: los dos limites de gasto
  reventaban con `NameError` en cuanto alguien los consultaba.
- Tenants suma, por entorno: estado del asistente IA con encendido/apagado (es lo que hace
  aparecer el boton flotante en su cotizador), gasto de IA del mes y accesos directos a su
  consumo, su credencial, sus cotizaciones y su trazabilidad. Las visitas por entorno ya
  estaban y siguen ahi.
- Marca por entorno completa: `Empresa.color_secundario` (naranja por defecto) acompana al
  `color_primario` que ya existia pero que NADIE usaba — el portal quedaba siempre marino
  aunque el broker tuviera otro color cargado. Ambos entran como variables CSS en el layout
  publico, despues de las hojas, y tinen todo el cotizador.
- Boton flotante de WhatsApp en el portal publico: redondo, con nube de dialogo que aparece a
  los 4 s con un tono suave, y `target="_blank"` a `api.whatsapp.com`. El numero sale del
  telefono del broker y, si no lo cargo, del de su dueno; se normaliza a E.164 (`0991234567`
  -> `593991234567`), que es lo que exige WhatsApp. Sin telefono no se dibuja.
- Cotizador publico plano: un solo color por superficie. Fuera el riel de pasos y fuera TODOS
  los degradados del flujo (hero, chips, insignias, cabeceras de tarjeta, barras). Sobrevive
  uno solo: el velo oscuro sobre la foto del plan, que no es decoracion sino lo que hace
  legible el texto blanco encima de una imagen cualquiera.
- Cotizador publico con capa de material (`static/css/public/glass_am.css`, se carga al final
  para ganarle a las hojas de cada paso): fondo frio con aurora fija, tarjetas de vidrio
  (`backdrop-filter: blur(20px) saturate(180%)`), inputs mas altos con anillo de foco, y
  cards de seleccion que se hunden al presionarlas. La paleta VidaSana no cambia.
- Riel de avance (`templates/cotizador_am/publico/_riel.html`): barra translucida pegada bajo
  el navbar con los tres pasos, el actual resaltado y los cumplidos con un check. El flujo no
  decia en ningun lado donde estabas.
- Tipografia con tracking optico: negativo en los titulares (-.028em), neutro en el cuerpo y
  positivo en las etiquetas. Los inputs pedian `DM Sans`, una fuente que estas paginas nunca
  cargan, asi que heredaban una fallback al azar.
- La lupa del dependiente tambien bloquea la pantalla, con frases propias.
- El material se aplica a todo el flujo, no solo al paso 1: cards de plan, barra del cliente,
  resumen pegado abajo, tarjetas del paso 3, chips de totales y el resumen de la emision. Las
  cifras usan `tabular-nums` para que no bailen al actualizarse.
- Regla que se respeta en todo: un material translucido nunca va encima de otro. Las
  superficies internas llevan tinte, no `backdrop-filter`; el desenfoque queda para la hoja
  exterior y la cromatica flotante (riel, barra de resumen, barra de emision).
- Respetados `prefers-reduced-motion`, `prefers-reduced-transparency` y `prefers-contrast`.

### Corregido

- **No se podía crear nada en el catálogo AM.** Seis secuencias de PostgreSQL habían quedado
  atrás del `max(id)` —pasa cuando la tabla se siembra con ids explícitos, como en el import
  del catálogo—, así que el alta pedía un id que ya existía y PostgreSQL cortaba con
  `duplicate key value violates unique constraint`. En pantalla eso salía como «Intente
  nuevamente» y no había forma de crear un plan, una cobertura, una tarifa, un procedimiento
  ni una regla. Reparadas con `scripts/reparar_secuencias.py`, que recorre todas las tablas y
  solo toca las atrasadas.
- **Guardar una cobertura moría con `AttributeError`.** `CoberturaPlanAMForm._get_validation_exclusions`
  hacía `exclude.append('categoria')`: en Django 2.2 ese método devolvía una lista, desde 4.0
  devuelve un `set`. Herencia del port que nadie había ejecutado.
- **`/seguridad/arbol-de-grupos-url/` devolvía 500** ante cualquier acción POST que no
  reconociera: la vista terminaba sin devolver respuesta y Django lo convertía en error del
  servidor. Ahora responde un JSON de acción no reconocida, igual que `ConsultasAjax`.
- **Copiar al portapapeles no avisaba nada.** `copiarTextoPortapapeles` (el enlace que copia
  el usuario del bot de Telegram) llamaba a `Snackbar.show()`, y esa libreria no se cargaba en
  ninguna pantalla: el texto se copiaba pero saltaba un `ReferenceError`. Ahora usa
  `mensajeSuccess`, que si existe en `base.html`.

- El detalle de una emisión no funcionaba cross-empresa: usaba `EmisionAM.objects`, que
  filtra por la empresa del host, así que el administrador de la plataforma veía la
  cotización de un bróker en el listado y al abrir su emisión recibía "todavía no tiene
  emisión registrada". Ahora el manager lo elige `cotizaciones_visibles`, igual que la
  cotización.
- `ApiMonitorMiddleware` medía la latencia del último eslabón de la cadena, no la del request
  completo: subió al segundo puesto, donde ve también la sesión, el CSRF y la resolución de
  empresa, que es donde de verdad se pierde el tiempo.
- Los grupos del sistema se resolvían por **id** (`ID_GRUPO_ADMINISTRADOR`,
  `ID_GRUPO_CLIENTE` de credenciales.json). Un id no es estable entre bases: el mismo código
  apuntaba a grupos distintos en desarrollo y en producción, y los tests tenían que crear el
  Group con ese pk exacto. Ahora se resuelven por nombre (`core/grupos.py`), con el id como
  último recurso.
- `CORS_ALLOW_ALL_ORIGINS` estaba en `True` "porque todavía no hay rutas /api/". Pasó a
  `False`: el día que se publique el API, el `allow-all` ya estaría puesto y nadie se
  acordaría de sacarlo.
- Los correos salían siempre con la marca global: quien cotizaba en el portal de su asesor
  recibía un mail de otro. Ahora el nombre visible y el `Reply-To` son los del bróker. El
  `From` sigue siendo la casilla global — es la única verificada ante el proveedor de envío.
- **Los PDF tumbaban el proceso entero.** WeasyPrint desde la version 53 pasa un
  `FcConfig*` a `pango_fc_font_map_set_config`, y contra el GTK3-Runtime Win64 instalado
  esa llamada nativa da access violation: no era una excepcion de Python, se caia el
  servidor. Probadas 53.4, 57.2, 60.2 y 62.3, todas revientan; la 52.5 —la misma que usa
  `mgaseguros` en el mismo equipo— genera los PDF sin problema, asi que el proyecto queda
  fijado ahi. Ademas el bloque de Fontconfig de los settings dependia de la bandera
  `WINDOWS` de credenciales.json (que estaba en false en maquinas Windows): ahora se
  decide por el sistema operativo real.
- El PDF de un plan desde el panel daba 500: `cotizaciones_visibles` pedia `.todos` a
  ciegas y `CotizacionPlanAM` es un modelo hijo, que no declara ese manager porque hereda
  la empresa del padre.
- La pantalla de emision publica se rompia por el alias de cache `catalogos`, que el codigo
  usaba y los settings nunca declararon: el proxy Select2 de bancos respondia 500, el JS de
  la pantalla se cortaba ahi y los combos de preexistencias (CIE10) quedaban sin
  inicializar. Declarado el alias y reescrito «Agregar preexistencia» para armar la fila
  desde una plantilla limpia en vez de clonar una ya inicializada por Select2.
- **Cinco funciones del port corrían sin sus imports**, todas con `except` mudo, así que
  fallaban en silencio desde el primer día:
  `registrar_traza_rag` (sin `TrazaRAG`) — ninguna traza de retrieval se guardó nunca;
  `registrar_log_ia` (sin `LogIA`) — ningún error del asistente quedó registrado;
  `base_url_de_credencial` (sin `CredencialIA`/`ConfiguracionIAEmpresa`) — devolvía siempre
  vacío, así que el endpoint de Ollama y de los gateways no se recuperaba y el RAG moría
  con 404; `_recortar` de las tools (sin `_MAX_CHARS_TOOL`); y `core/funcionesweasyprint`,
  que importaba `mgaseguros.settings` y no se podía ni importar.
  Barrido con `pyflakes` sobre las 9 apps: 213 módulos importan, 0 rotos, 0 nombres
  indefinidos.
- **El atajo sin LLM de las preguntas «meta» nunca respondió.** El motor importaba
  `respuesta_meta_am`, que no existe (la función es `respuesta_meta`), y un `except`
  mudo lo tapaba; además `_detalles_en_foco` miraba `cotizacion.cotizaciondetalle_set`,
  que es de mgaseguros y no existe en `CotizacionAM`. Resultado: «¿cuántos planes?» y
  «¿cuál es el más barato?» pagaban una llamada al modelo pudiendo salir de la base.
  Corregido el import y adaptados los accesores a `CotizacionPlanAM`.
- Sin cotización, el motor saltaba el RAG cuando el heurístico marcaba la pregunta como
  «directa». Ese atajo existe porque la respuesta ya está en la cotización — sin ella el
  asistente se quedaba sin nada y derivaba al asesor aunque la respuesta estuviera
  indexada. Ahora solo aplica cuando hay cotización.
- **El consumo de IA nunca se registraba.** `ia/motores/base.py::registrar_consumo` usaba
  `costo_usd`, `costo_usd_ollama` y `ConsumoIA` sin importarlos, e importaba
  `ia.constantes_precios` — módulo que no existe (es `ia.consumo.precios`). Todo eso vivía
  dentro de un `try/except Exception` mudo, así que cada llamada al LLM se perdía en silencio
  y `ConsumoIA` quedaba vacía: el reporte de consumo, el gasto por ApiKey y los límites por
  bróker daban cero para siempre. Arreglados los imports; el `except` ahora deja el traceback
  con empresa, origen y modelo.
- La descripción de la cabecera se cortaba en una línea con `text-truncate` y empujaba el
  resto de la barra: ahora se acomoda en dos líneas (una en móvil) con tope de 60 caracteres.
- El Catálogo LLM pisaba la variable `grupos` que `base.html` usa para el menú lateral: el
  sidebar se renderizaba con los grupos del catálogo. Renombrada a `grupos_catalogo`.
- El paso 3 llevaba a un 404: los botones "Emitir" y "Volver al cotizador" apuntaban a
  `/cotimedica/…`, prefijo de mgaseguros. El cotizador publico se monta en `/cotizar/`.
- `scripts/revisar_pantallas.py` ahora resuelve tambien los enlaces internos de cada pantalla
  contra el URLconf: abrir la pagina no bastaba para ver que su boton principal apuntaba a
  ninguna parte.
- Pantalla de espera unificada en todo el flujo publico (`bloqueo_am.css` + `bloqueo_am.js`,
  vanilla, cargados desde `baselanding.html`): buscar la cedula, cotizar, generar la cotizacion
  con el plan elegido y emitir. Los pasos 1 y 2 no tenian ninguna, y el resto dependia de
  blockUI. `bloquearProcesando`/`bloquearConFrases`/`desbloquear` siguen existiendo como
  envoltorios para no tocar las pantallas que ya los usaban.
- **Cotizador publico: "Error de conexion" al cotizar.** En el dominio de un broker la raiz
  ES el cotizador (`home_view` delega en `cotizar_view`), pero el `@csrf_exempt` de esa vista
  no aplica ahi: el middleware mira la vista RESUELTA, asi que el POST del paso 1 moria con
  403. El token viaja ahora en todas las llamadas del cotizador publico y las vistas dejan de
  estar exentas (el webhook sigue exento, como corresponde).
- `/cotizar/emitir/` lanzaba `AttributeError: 'Usuario' object has no attribute 'cedula'`: el
  precargado del contratante leia `cedula`, `ruc`, `nombres`, `apellidos` y `estadocivil` de un
  modelo Persona de mgaseguros. El cliente es `autenticacion.Usuario` (`documento`,
  `first_name`, `last_name`) y su `sexo` guarda la etiqueta larga, no 1/2.
- `RagAseguradora.credenciales_embeddings_completas` importaba `base_url_de_credencial` de
  `ia.models`, donde no esta: construir un RAG moria en el segundo paso.
- El navbar del portal es `position: fixed` y el hero del cotizador no le reservaba su alto:
  se montaba sobre el titulo del paso 1.
- Fila de dependientes: `.dep-ced-line` no tenia regla CSS y el boton de buscar caia debajo
  del campo. Ahora la cedula abre la fila (es la que rellena el resto) y al elegir el tipo de
  grupo la primera fila aparece sola, sin el clic extra en "Agregar persona".
- Botones del cotizador publico sin degradado, con la paleta VidaSana por variable.
- `static/ia/admin_consumo.js` no existia: la pantalla de consumo cargaba un 404 y el boton
  "Ver detalle" no hacia nada. `templates/cotizador_am/admin/trazabilidad.html` cargaba con
  `{% static %}` dos hojas inexistentes.
- Los listados del panel ya no muestran lo que se dio de baja: `status=True` es la base de
  todo listado, filtro, contador y `get()` por pk del catálogo AM, del asistente IA, de
  usuarios, de notificaciones y del broadcast. Los combos "Activo/Inactivo" de usuarios se
  reemplazaron por el filtro de perfil, que era lo único que quedaba con sentido.
- Asistente IA sin rastros del ramo vehicular: se elimina el conteo duplicado de
  conversaciones del Centro, los imports a `ia.motores.vehiculo_chat` y
  `ia.motores.poliza_importada` (módulos inexistentes), el espacio RAG vehicular y las
  columnas y enlaces muertos a `/cotizacion-ia-admin/`.
- `RagAseguradora.credenciales_embeddings` lanzaba `UnboundLocalError` por un import local
  que sombreaba la clase: la construcción del RAG moría con 500 antes de empezar.
- `ia.motores.tools_base` referenciaba dos constantes inexistentes: el camino agéntico nunca
  podía encenderse porque el gate reventaba en silencio.
- Formularios de la app `ia`: los checkboxes salían con `form-control` (caja gigante en vez
  de switch) y los FK sin Select2. Cada widget lleva ahora su clase y `form-controls-init.js`
  se carga en `base.html`, que inicializa Select2 dentro y fuera de los modales.
- Los switches del panel (`js-switch`) se dibujan con CSS de Bootstrap 5: Switchery nunca
  se cargó en `base.html`, así que todos los checkboxes salían crudos.
- Centro IA y Consumo IA: filtros dentro de una card con el mismo patrón del resto de los
  listados, tarjetas separadas y campos que apuntaban a atributos inexistentes
  (`empresa.name`, `l.schema.name`, `tenants`) corregidos.
- `scripts/alinear_html_bs5.py` tenía `\1` y `\b` colapsados en caracteres de control: el
  script inyectó bytes `0x01` en las plantillas de `ia`, que quedaron limpias.

### Pendiente
- Revisión legal de `/privacidad/` y `/terminosycondiciones/` — no es trabajo de desarrollo.
- Portar la API REST del cotizador AM (`/cotimedica-api/v1/`) desde `mgaseguros`: es la única
  pieza del port que falta. Antes de publicarla, sumar a `CORS_ALLOWED_ORIGINS` los brókers
  con dominio propio — el regex de subdominios no los cubre.
