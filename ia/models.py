import uuid

from django.core.validators import FileExtensionValidator
from django.db import models
from django.utils import timezone

from core.managers_empresa import EmpresaManager
from core.validadores import FileMaxSizeInMbValidator
from seguridad.models import ModeloBase

from .consumo.precios import ORIGEN_CONSUMO_CHOICES
from .constantes.proveedores import (
    ESTADO_PRUEBA_CHOICES, MODELOS_IA_DISPONIBLES, PROVEEDOR_EMBEDDINGS_CHOICES,
    PROVEEDOR_IA_CHOICES,
)

# Choices a nivel de módulo: el campo referencia la constante, nunca la define adentro.
# De QUÉ pantalla salió la conversación. `etapa` dice en qué punto del embudo
# está HOY y se mueve con el cliente; `origen` dice de dónde vino y no cambia
# nunca: sin él, dos conversaciones abiertas desde ventanas distintas terminan
# indistinguibles en cuanto el cliente avanza.
ORIGEN_PASO1 = 'paso1'
ORIGEN_PLANES = 'planes'
ORIGEN_PLAN_ELEGIDO = 'plan_elegido'
ORIGEN_COTIZACION = 'cotizacion'
ORIGEN_SISTEMA = 'sistema'

ORIGEN_CONVERSACION_CHOICES = (
    (ORIGEN_PASO1, 'Cotizador — paso 1'),
    (ORIGEN_PLANES, 'Cotizador — elegir plan'),
    (ORIGEN_PLAN_ELEGIDO, 'Cotizador — plan elegido'),
    (ORIGEN_COTIZACION, 'Cotización enviada (enlace)'),
    (ORIGEN_SISTEMA, 'Acción interna del sistema'),
)

ETAPA_CONVERSACION_CHOICES = (
    ('inicio', 'Antes de cotizar'),
    ('planes', 'Viendo planes'),
    ('enviada', 'Cotización enviada'),
    # No la genera un cliente: es el hilo de las pruebas de conocimiento que el
    # administrador le hace a un RAG desde el panel.
    ('prueba', 'Prueba de conocimiento'),
    # Llamadas del laboratorio de voz: no se mezclan con las de clientes.
    ('voz', 'Laboratorio de voz'),
)

# Para qué se usa una ApiKey. Una misma llave de Gemini puede servir para todo, pero
# se carga una fila por uso: así cada selector ofrece solo las que sirven y el gasto
# se lee separado (chat de los clientes, voz, lectura de PDFs, vectorizar el RAG).
USO_CHATBOT = 'chatbot'
USO_VOZ = 'voz'
USO_PDF = 'pdf'
USO_EMBEDDINGS = 'embeddings'

USO_CREDENCIAL_CHOICES = (
    (USO_CHATBOT, 'Chatbot (texto)'),
    (USO_VOZ, 'Asistente de voz (IA de voz)'),
    (USO_PDF, 'Lectura de PDFs'),
    (USO_EMBEDDINGS, 'Embeddings (RAG)'),
)

CANAL_MENSAJE_CHOICES = (
    ('chat', 'Chat'),
    ('voz', 'Voz'),
)

ESTADO_VERSION_BORRADOR = 'borrador'
ESTADO_VERSION_PUBLICADA = 'publicada'
ESTADO_VERSION_CHOICES = (
    (ESTADO_VERSION_BORRADOR, 'Borrador'),
    (ESTADO_VERSION_PUBLICADA, 'Publicada'),
)

ESTADO_TRABAJO_CHOICES = (
    ('pendiente', 'En cola'),
    ('ejecutando', 'Ejecutando'),
    ('completado', 'Completado'),
    ('fallido', 'Fallido'),
)

ESTADO_EDITORIAL_CHOICES = (
    ('pendiente', 'Pendiente'),
    ('aprobado', 'Aprobado'),
    ('rechazado', 'Rechazado'),
)

RAMO_EDITORIAL_CHOICES = (
    ('am', 'Asistencia médica'),
)

# Voz del asistente (ConfiguracionVoz). A nivel de módulo, como todo choice del repo; el
# modelo los expone también como atributos porque el motor de voz los lee así.
SENS_INICIO_CHOICES = (
    ('START_SENSITIVITY_HIGH', 'Alta: detecta voces bajas'),
    ('START_SENSITIVITY_LOW', 'Baja: ignora ruido de fondo'),
)
SENS_FIN_CHOICES = (
    ('END_SENSITIVITY_HIGH', 'Alta: corta rápido'),
    ('END_SENSITIVITY_LOW', 'Baja: espera pausas largas'),
)
TRANSCRIPCION_NAVEGADOR = 'navegador'
TRANSCRIPCION_PROPIA = 'propio'
TRANSCRIPCION_IA = 'servidor'
TRANSCRIPCION_CHOICES = (
    (TRANSCRIPCION_PROPIA, 'Servicio externo · Whisper por URL (gratis, URL en IA del sistema)'),
    (TRANSCRIPCION_NAVEGADOR, 'Código propio · Whisper dentro del navegador (gratis, lento la 1.ª vez)'),
    (TRANSCRIPCION_IA, 'API de IA · Gemini (el más preciso, se cobra por frase)'),
)
IDIOMA_ESCUCHA_CHOICES = (
    ('es-EC', 'Español de Ecuador (es-EC)'),
    ('es-419', 'Español latinoamericano (es-419)'),
    ('es-US', 'Español de Estados Unidos (es-US)'),
    ('es-ES', 'Español de España (es-ES)'),
)
MODO_VOZ_IA = 'ia'
MODO_VOZ_GRATIS = 'gratis'
MODO_VOZ_EDGE = 'edge'
MODO_VOZ_PIPER = 'piper'
MODO_VOZ_CHOICES = (
    (MODO_VOZ_GRATIS, 'Gratis: voz del navegador + el chatbot'),
    (MODO_VOZ_EDGE, 'Servidor de voz Edge (propio) + el chatbot'),
    (MODO_VOZ_PIPER, 'Servidor de voz Piper (propio) + el chatbot'),
    (MODO_VOZ_IA, 'Con IA de voz (tiene costo)'),
)

ROLE_MENSAJE_CHOICES = (
    ('human', 'Cliente'),
    ('ai', 'Asistente'),
)


class ModeloLLM(ModeloBase):
    """Catálogo editable de modelos LLM: tarifa por 1M de tokens y disponibilidad en
    el selector de las API Keys.

    La TABLA MANDA sobre los dicts de `ia/constantes/` (`MODELOS_IA_DISPONIBLES` y
    `PRECIOS_USD_POR_1M`), que quedan como semilla y respaldo: corregir un precio o
    dar de alta un modelo nuevo no exige deploy ni tocar código. Es catálogo GLOBAL
    (sin columna `empresa`): los precios del proveedor son los mismos para todos los
    brókers, cada uno elige a qué credencial apunta.

    La clave admite prefijo de gateway (`huawei:DeepSeek-V3`) porque un revendedor
    cobra su propia tarifa por el mismo modelo.
    """

    clave = models.CharField(
        max_length=120, unique=True, verbose_name='Clave del modelo',
        help_text='Identificador exacto que espera la API del proveedor, con prefijo de '
                  'gateway si aplica (ej: gemini-flash-latest, huawei:DeepSeek-V3).')
    proveedor = models.IntegerField(
        choices=PROVEEDOR_IA_CHOICES, blank=True, null=True, verbose_name='Proveedor LLM',
        help_text='El MISMO catálogo que usa la API Key: el selector de modelos del '
                  'formulario de ApiKeys se acota a los modelos de este proveedor.')
    etiqueta = models.CharField(
        max_length=160, blank=True, default='', verbose_name='Etiqueta',
        help_text='Lo que ve el administrador en el selector. Vacío = la clave.')
    precio_entrada = models.DecimalField(
        max_digits=12, decimal_places=4, blank=True, null=True,
        verbose_name='USD por 1M de tokens de entrada')
    precio_salida = models.DecimalField(
        max_digits=12, decimal_places=4, blank=True, null=True,
        verbose_name='USD por 1M de tokens de salida')
    precio_cache = models.DecimalField(
        max_digits=12, decimal_places=4, blank=True, null=True,
        verbose_name='USD por 1M de tokens desde caché',
        help_text='Solo si el proveedor publica tarifa de caché. Vacío = se aplica el '
                  'factor de caché del proveedor sobre el precio de entrada.')
    en_selector = models.BooleanField(
        default=True, verbose_name='Visible en el selector',
        help_text='Aparece en el desplegable de modelos del formulario de ApiKeys.')
    es_embedding = models.BooleanField(
        default=False, verbose_name='Es modelo de embeddings',
        help_text='Los de embeddings solo se ofrecen para construir la base de conocimiento.')
    orden = models.IntegerField(default=0, verbose_name='Orden en el selector')
    notas = models.CharField(max_length=255, blank=True, default='', verbose_name='Notas')

    class Meta:
        verbose_name = 'Modelo LLM (catálogo)'
        verbose_name_plural = 'Modelos LLM (catálogo)'
        ordering = ('orden', 'clave')

    def __str__(self):
        return self.etiqueta or self.clave

    def save(self, *args, **kwargs):
        self.clave = (self.clave or '').strip()
        super(ModeloLLM, self).save(*args, **kwargs)
        from ia.funciones.catalogo_llm import invalidar_cache_catalogo
        invalidar_cache_catalogo()

    @property
    def tiene_tarifa(self):
        return self.precio_entrada is not None and self.precio_salida is not None

    @property
    def url_precios(self):
        from ia.constantes.proveedores import DOCS_PRECIOS_PROVEEDOR
        return (DOCS_PRECIOS_PROVEEDOR.get(self.proveedor) or ('', ''))[1]


class CredencialIA(ModeloBase):
    """Pool central de credenciales ("API Keys") del asistente IA.

    Una credencial encapsula TODO lo del proveedor: proveedor + modelo + endpoint
    (dominio) + api key. Se configura UNA vez aquí y cada empresa solo elige a cuál
    apuntar (ConfiguracionIAEmpresa.credencial). Así centralizamos las llaves y
    sabemos cuánto le pagamos a cada proveedor (reporte de consumo por credencial).
    El límite de gasto NO vive aquí: es por empresa."""
    nombre = models.CharField(
        max_length=80, verbose_name='Nombre de la API Key',
        help_text='Cómo la reconoces, ej: "OpenAI Principal", "Ollama Cloud cliente X".')
    proveedor = models.IntegerField(choices=PROVEEDOR_IA_CHOICES, default=3, verbose_name='Proveedor LLM')
    modelo = models.CharField(
        max_length=100, blank=True, default='', verbose_name='Modelo LLM',
        help_text='Vacío = modelo por defecto del proveedor.')
    base_url = models.CharField(
        max_length=300, blank=True, default='', verbose_name='Endpoint / dominio (opcional)',
        help_text='Ollama local/Cloud, Huawei MaaS o gateway compatible OpenAI. Vacío = API oficial.')
    api_key = models.CharField(max_length=255, blank=True, default='', verbose_name='API Key')
    region_facturacion = models.CharField(
        max_length=60, default='global', verbose_name='Región de facturación',
        help_text='Debe coincidir con la región de la tarifa registrada; no cambia el endpoint '
                  'de la API.')
    uso = models.CharField(
        max_length=12, choices=USO_CREDENCIAL_CHOICES, default=USO_CHATBOT, db_index=True,
        verbose_name='Uso',
        help_text='Para qué sirve: el chat de los cotizadores, la voz del asistente, leer '
                  'PDFs o vectorizar las bases de conocimiento. Cada selector ofrece solo las '
                  'de su uso.')
    activo = models.BooleanField(default=True, verbose_name='Activa')
    # Alias de los usos: el motor de voz (portado de mgaseguros) los lee de la clase.
    USO_CHATBOT = USO_CHATBOT
    USO_VOZ = USO_VOZ
    USO_PDF = USO_PDF
    USO_EMBEDDINGS = USO_EMBEDDINGS
    predeterminada = models.BooleanField(
        default=False, verbose_name='Predeterminada para tareas administrativas',
        help_text='La llave para lo que no es de ningún bróker: responder el «Probar» de la '
                  'Base de conocimiento, hacer de juez en el banco de pruebas y vectorizar si '
                  'no hay una llave de embeddings. Solo puede haber una, y su gasto se '
                  'registra igual que el de cualquier otra.')
    predeterminada_embeddings = models.BooleanField(
        default=False, verbose_name='Predeterminada para embeddings (RAG)',
        help_text='La llave con la que se vectorizan las bases de conocimiento. Es una '
                  'eleccion aparte de la administrativa porque no todo proveedor de chat '
                  'sirve para embeddings: Ollama Cloud, por ejemplo, solo proxea chat y '
                  'responde 404 en /v1/embeddings. Sin esta marca el sistema adivina, y '
                  'puede elegir una llave que no vectoriza.')
    predeterminada_chatbot = models.BooleanField(
        default=False, verbose_name='Llave global del chatbot',
        help_text='La que usa el chat de todos los brókers que no tienen una llave propia. '
                  'Se elige en «IA del sistema»; solo puede haber una.')
    notas = models.CharField(max_length=255, blank=True, default='', verbose_name='Notas')

    # Resultado de la última prueba contra el proveedor. Se guarda para que el listado
    # diga si la llave responde HOY: una key vencida o sin cupo se ve igual que una
    # sana hasta que un cliente se queda sin asistente.
    ultima_prueba = models.DateTimeField(
        blank=True, null=True, editable=False, verbose_name='Última prueba')
    ultimo_estado = models.CharField(
        max_length=12, choices=ESTADO_PRUEBA_CHOICES, blank=True, default='',
        editable=False, verbose_name='Resultado de la última prueba')
    ultimo_error = models.TextField(
        blank=True, default='', editable=False, verbose_name='Detalle del último error')
    ultima_latencia = models.IntegerField(
        blank=True, null=True, editable=False, verbose_name='Latencia de la última prueba (ms)')

    class Meta:
        verbose_name = 'ApiKey IA'
        verbose_name_plural = 'ApiKeys IA'
        ordering = ('nombre',)

    def __str__(self):
        return '%s [%s%s]' % (self.nombre, self.get_proveedor_display(),
                              ' · ' + self.modelo if self.modelo else '')

    def credenciales_completas(self):
        from ia.constantes.proveedores import PROVEEDOR_OLLAMA
        if self.proveedor == PROVEEDOR_OLLAMA:
            return bool((self.base_url or '').strip() or (self.api_key or '').strip())
        return bool((self.api_key or '').strip())

    def modelo_efectivo(self):
        from ia.providers import get_provider
        return self.modelo or get_provider(self.proveedor).default_model()

    def save(self, *args, **kwargs):
        super(CredencialIA, self).save(*args, **kwargs)
        # Predeterminada hay UNA. Se apaga el resto acá y no con un constraint para que
        # marcar una nueva no obligue a desmarcar la anterior a mano.
        if self.predeterminada:
            CredencialIA.objects.filter(predeterminada=True).exclude(pk=self.pk).update(
                predeterminada=False)
        # Credencial de voz encendida hay UNA: la que usa la voz de todos los brókers.
        if self.uso == USO_VOZ and self.activo and self.status:
            CredencialIA.objects.filter(uso=USO_VOZ, activo=True, status=True).exclude(
                pk=self.pk).update(activo=False)

    @classmethod
    def chatbot_global(cls):
        """La llave del chat para los brókers sin llave propia: la marcada en «IA del
        sistema»; si no hay ninguna marcada, la primera activa y completa de uso chatbot,
        para que el asistente no se apague por un olvido. None si no hay ninguna."""
        candidatas = cls.objects.filter(status=True, activo=True, uso=USO_CHATBOT).order_by(
            '-predeterminada_chatbot', 'pk')
        for credencial in candidatas:
            if credencial.credenciales_completas():
                return credencial
        return None

    @classmethod
    def administrativa(cls):
        """La llave para las tareas que no son de ningún bróker: vectorizar la base de
        conocimiento, resumir historiales, correr el banco de pruebas.

        Manda la marcada como predeterminada; si no hay ninguna, la primera activa y
        completa, para que el sistema no se quede sin llave por un olvido. Devuelve None
        si no hay ninguna cargada.
        """
        candidatas = cls.objects.filter(status=True, activo=True).order_by(
            '-predeterminada', 'nombre')
        for credencial in candidatas:
            if credencial.credenciales_completas():
                return credencial
        return None


class ConfiguracionIAEmpresa(ModeloBase):
    """Configuración del asistente IA por empresa: activarlo, a qué credencial
    (API Key del pool) apunta y sus límites de gasto. El proveedor/modelo/endpoint/
    key ya no se editan por empresa: vienen de la credencial elegida. Se conservan
    los campos propios como respaldo legacy (empresas configurados antes del pool)."""
    empresa = models.OneToOneField(
        'seguridad.Empresa', on_delete=models.CASCADE, related_name='config_ia',
        verbose_name='Empresa',
        help_text='El bróker al que aplica. Una fila por empresa: sin fila, ese '
                  'cotizador no tiene asistente.')
    credencial = models.ForeignKey(
        'CredencialIA', on_delete=models.SET_NULL, blank=True, null=True,
        related_name='empresas', verbose_name='Llave propia del chat (opcional)',
        help_text='Vacío = usa la llave global del chatbot, que se elige en «IA del sistema». '
                  'Llénelo solo si este bróker paga su propia llave o necesita otro modelo.')
    voz_habilitada = models.BooleanField(
        default=False, verbose_name='Voz del asistente en el cotizador',
        help_text='Muestra el botón "Hablar" en el chat de este bróker. La voz se configura y '
                  'se publica en el Laboratorio de voz; aquí solo se enciende para este bróker.')
    activo = models.BooleanField(
        default=False, verbose_name='Asistente IA activo en cotizador',
        help_text='Enciende el botón flotante del chat en el cotizador público de ese '
                  'bróker. Apagado, la pantalla se ve igual pero sin asistente.',
    )
    proveedor = models.IntegerField(
        choices=PROVEEDOR_IA_CHOICES, default=3, verbose_name='Proveedor LLM',
    )
    modelo = models.CharField(
        max_length=100, blank=True, default='', choices=MODELOS_IA_DISPONIBLES,
        verbose_name='Modelo LLM',
        help_text='Debe ser compatible con el proveedor. Vacío = default del proveedor.',
    )
    api_key = models.CharField(
        max_length=255, blank=True, default='', verbose_name='API Key',
        help_text='API Key del proveedor que paga este empresa (OpenAI sk-…, Gemini AIzaSy…, '
                  'Claude sk-ant-…, DeepSeek sk-…, Huawei token Bearer). '
                  'Ollama NO usa key — deje esto vacío y llene "URL del servicio".',
    )
    base_url = models.CharField(
        max_length=300, blank=True, default='', verbose_name='URL del servicio (solo Ollama / Huawei MaaS)',
        help_text='Ollama: URL del servidor propio (ej: http://192.168.1.10:11434). '
                  'Huawei MaaS: endpoint regional del deployment (ej: https://api.modelarts-maas.com/v1). '
                  'Vacío = default del proveedor. Los demás proveedores lo ignoran.',
    )
    nombre_bot = models.CharField(
        max_length=80, default='ALMA', verbose_name='Nombre del asistente',
        help_text='Cómo se presenta ante el cliente en el chat del cotizador. El nombre de '
                  'marca es ALMA: viaja al prompt, al saludo y al encabezado de la ventana.',
    )
    max_output_tokens = models.PositiveIntegerField(
        default=800, verbose_name='Máx tokens de respuesta',
        help_text='Largo máximo de CADA respuesta. Más alto = respuestas más completas '
                  'y más caras. Rango sugerido: 400–1500.',
    )
    limite_diario_tokens = models.PositiveIntegerField(
        default=0, verbose_name='Límite diario de tokens (0 = sin límite)',
        help_text='Freno anti-abuso del día: suma los tokens de todos los chats de este '
                  'bróker. Al superarlo el asistente deja de responder hasta mañana. '
                  'Se ve consumido en Consumo IA.',
    )
    limite_mensual_usd = models.DecimalField(
        max_digits=10, decimal_places=2, default=0,
        verbose_name='Presupuesto mensual USD (0 = sin límite)',
        help_text='Tope de gasto del MES CALENDARIO según la calculadora de consumo (ej: 20.00). '
                  'Al alcanzarlo, el asistente deja de responder hasta que amplíe el límite '
                  'o inicie el nuevo mes.',
    )
    msgerror = models.TextField(
        blank=True, null=True, editable=False, verbose_name='Último error del proveedor',
    )
    # RAG de conocimiento previo de la empresa — se construye estudiando sus
    # cotizaciones históricas (botón "Generar conocimiento" en seguridad/empresa).
    # Los embeddings usan la key central del RAG general (RagAseguradora.get_general()).
    vectorstore_path = models.CharField(
        max_length=1000, blank=True, null=True, editable=False,
        verbose_name='Ruta del RAG de cotizaciones de la empresa',
    )
    rag_actualizado_en = models.DateTimeField(
        blank=True, null=True, editable=False, verbose_name='RAG de la empresa actualizado',
    )
    rag_fragmentos = models.PositiveIntegerField(
        default=0, editable=False, verbose_name='Fragmentos del RAG de la empresa',
    )
    rag_cotizaciones = models.PositiveIntegerField(
        default=0, editable=False, verbose_name='Cotizaciones estudiadas',
    )

    def tiene_rag(self):
        import os
        if not self.vectorstore_path:
            return False
        return (os.path.exists(os.path.join(self.vectorstore_path, 'chunks.jsonl'))
                or os.path.exists(os.path.join(self.vectorstore_path, 'index.faiss')))

    todos = models.Manager()
    objects = EmpresaManager()

    class Meta:
        base_manager_name = 'todos'
        verbose_name = 'Configuración IA por Empresa'
        verbose_name_plural = 'Configuraciones IA por Empresa'

    def __str__(self):
        return '%s [%s] %s' % (self.empresa.nombre, self.get_proveedor_display(), 'ACTIVO' if self.activo else 'INACTIVO')

    def _cred(self):
        """Credencial efectiva: la propia del bróker si está asignada y activa; si no,
        la global del chatbot; si tampoco hay, None (usa los campos propios legacy)."""
        cred = self.credencial
        if cred is not None and cred.status and cred.activo:
            return cred
        if not hasattr(self, '_cred_global'):
            self._cred_global = CredencialIA.chatbot_global()
        return self._cred_global

    def usa_llave_global(self):
        cred = self.credencial
        return not (cred is not None and cred.status and cred.activo) and self._cred() is not None

    def credencial_efectiva(self):
        return self._cred()

    def credencial_efectiva_id(self):
        cred = self._cred()
        return cred.pk if cred else None

    # Resolutores: prefieren la credencial del pool; si no hay, caen a los campos
    # propios (compat con empresas configurados antes del pool de API Keys).
    def proveedor_efectivo(self):
        cred = self._cred()
        return cred.proveedor if cred else self.proveedor

    def api_key_efectiva(self):
        cred = self._cred()
        return (cred.api_key if cred else self.api_key) or ''

    def base_url_efectiva(self):
        cred = self._cred()
        return (cred.base_url if cred else self.base_url) or ''

    def modelo_efectivo(self):
        from ia.providers import get_provider
        cred = self._cred()
        modelo = cred.modelo if cred else self.modelo
        return modelo or get_provider(self.proveedor_efectivo()).default_model()

    def tope_salida(self):
        """Tope de tokens por respuesta; vacío o 0, el de fábrica del campo."""
        return self.max_output_tokens or self._meta.get_field('max_output_tokens').default

    def credencial_nombre(self):
        cred = self._cred()
        if cred is None:
            return '(llave propia de la empresa)'
        return '%s (global)' % cred.nombre if self.usa_llave_global() else cred.nombre

    def credenciales_completas(self):
        """True si hay lo necesario para funcionar (según proveedor efectivo):
        - Ollama: URL del servidor (base_url o api_key con URL) — sin key.
        - El resto: API Key (Huawei además puede llevar endpoint regional en base_url)."""
        from ia.constantes.proveedores import PROVEEDOR_OLLAMA
        if self.proveedor_efectivo() == PROVEEDOR_OLLAMA:
            return bool((self.base_url_efectiva()).strip() or (self.api_key_efectiva()).strip())
        return bool((self.api_key_efectiva()).strip())

    def tokens_consumidos_hoy(self):
        from ia.funciones.registros import _ahora_local
        hoy = _ahora_local().replace(hour=0, minute=0, second=0, microsecond=0)
        agg = ConsumoIA.objects.filter(empresa=self.empresa, fecha__gte=hoy).aggregate(
            total=models.Sum('tokens_total'))
        return agg['total'] or 0

    def supera_limite_diario(self):
        if not self.limite_diario_tokens:
            return False
        return self.tokens_consumidos_hoy() >= self.limite_diario_tokens

    def costo_consumido_mes(self):
        """USD gastados por este empresa en el mes calendario actual."""
        from decimal import Decimal
        from ia.funciones.registros import _ahora_local
        ahora = _ahora_local()
        inicio_mes = ahora.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        agg = ConsumoIA.objects.filter(empresa=self.empresa, fecha__gte=inicio_mes).aggregate(
            total=models.Sum('costo_usd'))
        return agg['total'] or Decimal('0')

    def supera_limite_mensual(self):
        if not self.limite_mensual_usd:
            return False
        return self.costo_consumido_mes() >= self.limite_mensual_usd


class RagAseguradora(ModeloBase):
    """Base de conocimiento (RAG FAISS) por aseguradora de asistencia médica,
    COMPARTIDA entre empresas.

    Contiene los planes, coberturas, plan dental, tarifas y reglas del decision
    engine de la aseguradora. La fila con `es_general=True` (sin aseguradora) es
    el RAG de aprendizaje: ahí se embeben los pares pregunta→respuesta que los
    clientes marcaron como útiles (👍), sin importar en qué empresa se originaron.
    """
    aseguradora = models.OneToOneField(
        'cotizador_am.AseguradoraAM', on_delete=models.CASCADE, related_name='rag_ia_am',
        blank=True, null=True, verbose_name='Aseguradora AM',
    )
    empresa = models.ForeignKey(
        'seguridad.Empresa', on_delete=models.CASCADE, related_name='rags_ia',
        blank=True, null=True, verbose_name='Bróker',
        help_text='La memoria propia de un bróker: lo suyo — su gente, sus horarios, sus '
                  'formas de pago, sus promociones. No reemplaza al RAG de la aseguradora: '
                  'lo COMPLEMENTA, el asistente consulta los dos y arma la respuesta con '
                  'ambos.',
    )
    es_general = models.BooleanField(
        default=False, verbose_name='RAG general de aprendizaje (AM)',
        help_text='Marcado solo en la fila especial de preguntas/respuestas aprendidas (sin aseguradora).',
    )
    proveedor_embeddings = models.IntegerField(
        choices=PROVEEDOR_EMBEDDINGS_CHOICES, default=3, verbose_name='Proveedor de embeddings',
    )
    api_key_embeddings = models.CharField(
        max_length=255, blank=True, default='', verbose_name='API Key para embeddings',
        help_text='Vacío = hereda la key del RAG General de aprendizaje.',
    )
    vectorstore_path = models.CharField(
        max_length=1000, blank=True, null=True, editable=False,
        verbose_name='Ruta del vector store (FAISS)',
    )
    incluir_reglas = models.BooleanField(
        default=True, verbose_name='Incluir reglas del decision engine',
        help_text='Embebe también las reglas de recomendación de la aseguradora.',
    )
    rag_creado_en = models.DateTimeField(blank=True, null=True, editable=False, verbose_name='RAG creado')
    rag_actualizado_en = models.DateTimeField(blank=True, null=True, editable=False, verbose_name='RAG actualizado')
    total_fragmentos = models.PositiveIntegerField(default=0, editable=False, verbose_name='Fragmentos indexados')

    class Meta:
        verbose_name = 'RAG de Aseguradora AM'
        verbose_name_plural = 'RAGs de Aseguradoras AM'

    def __str__(self):
        if self.es_general:
            return 'RAG General de Aprendizaje (AM)'
        if self.empresa_id:
            return 'Memoria de %s' % (self.empresa.nombre if self.empresa else 'bróker')
        return 'RAG AM %s' % (self.aseguradora.nombre if self.aseguradora else 'sin aseguradora')

    @property
    def es_memoria_empresa(self):
        """True si es la memoria propia de un bróker (ni catálogo ni aprendizaje)."""
        return bool(self.empresa_id) and not self.es_general

    @classmethod
    def get_de_empresa(cls, empresa):
        """La memoria de ese bróker, o None. No la crea: el administrador decide
        si el bróker tiene material propio que valga la pena indexar."""
        empresa_id = getattr(empresa, "pk", empresa)
        if not empresa_id:
            return None
        return cls.objects.filter(empresa_id=empresa_id, status=True,
                                  es_general=False).first()

    def tiene_rag(self):
        import os
        if not self.vectorstore_path:
            return False
        return (os.path.exists(os.path.join(self.vectorstore_path, 'chunks.jsonl'))
                or os.path.exists(os.path.join(self.vectorstore_path, 'index.faiss')))
    tiene_rag.boolean = True

    @classmethod
    def get_general(cls):
        return cls.objects.filter(es_general=True, status=True).first()

    @staticmethod
    def credencial_embeddings_del_sistema():
        """La ApiKey marcada para embeddings, si sirve para eso.

        Se comprueba el proveedor igual: si alguien marca una llave de un proveedor
        sin embeddings, se ignora en vez de romper la construccion del RAG.
        """
        from ia.constantes.proveedores import PROVEEDORES_CON_EMBEDDINGS
        k = CredencialIA.objects.filter(
            status=True, activo=True, predeterminada_embeddings=True,
            proveedor__in=PROVEEDORES_CON_EMBEDDINGS).exclude(api_key='').first()
        return k

    def credenciales_embeddings(self):
        """(proveedor, api_key) para vectorizar/consultar este RAG — en cascada:

        1. Key propia del RAG.
        2. La ApiKey marcada «predeterminada para embeddings» en IA del sistema.
        3. La ApiKey PREDETERMINADA (`CredencialIA.administrativa`): es la eleccion
           explicita del administrador para las tareas que no son de ningun broker.
        3. Key del RAG General de aprendizaje.
        4. Cualquier RAG que YA se construyó: su key está PROBADA, vectorizó de
           verdad. Sin este paso se saltaba a la config de la empresa, que puede
           apuntar a un proveedor sin embeddings (un gateway Ollama que solo
           proxea chat) y la construcción moría con 404.
        5. Key de alguna empresa con IA activa cuyo proveedor tenga embeddings.
        """
        if self.api_key_embeddings:
            return self.proveedor_embeddings, self.api_key_embeddings
        # Eleccion EXPLICITA del administrador en «IA del sistema». Va antes que la
        # administrativa: esa puede ser de chat —Ollama Cloud, que responde 404 en
        # /v1/embeddings— y la construccion moria vectorizando contra un proveedor
        # que no vectoriza.
        elegida = RagAseguradora.credencial_embeddings_del_sistema()
        if elegida is not None:
            return elegida.proveedor, elegida.api_key
        from ia.constantes.proveedores import PROVEEDORES_CON_EMBEDDINGS
        administrativa = CredencialIA.administrativa()
        if administrativa is not None and administrativa.proveedor in PROVEEDORES_CON_EMBEDDINGS:
            return administrativa.proveedor, administrativa.api_key
        general = RagAseguradora.get_general()
        if general is not None and general.pk != self.pk and general.api_key_embeddings:
            return general.proveedor_embeddings, general.api_key_embeddings
        probada = RagAseguradora.objects.filter(status=True).exclude(
            api_key_embeddings='').order_by('id').first()
        if probada is not None:
            return probada.proveedor_embeddings, probada.api_key_embeddings
        config = ConfiguracionIAEmpresa.objects.filter(
            status=True, activo=True, proveedor__in=PROVEEDORES_CON_EMBEDDINGS,
        ).exclude(api_key='').order_by('id').first()
        if config is not None:
            return config.proveedor, config.api_key
        return self.proveedor_embeddings, ''

    def get_proveedor_embeddings_display_safe(self):
        try:
            return self.get_proveedor_embeddings_display()
        except Exception:
            return str(self.proveedor_embeddings)

    def credenciales_embeddings_completas(self):
        """(proveedor, api_key, base_url) — ver la nota en RagAseguradora:
        sin el endpoint, Ollama/gateways fallan con 404 al construir el RAG."""
        from ia.funciones.registros import base_url_de_credencial
        proveedor, api_key = self.credenciales_embeddings()
        return proveedor, api_key, base_url_de_credencial(proveedor, api_key)

    def get_documentos(self):
        return self.documentos.filter(status=True).order_by('-id')


class DocumentoRagAseguradora(ModeloBase):
    """Fuente de conocimiento de un RAG AM: archivo (PDF/CSV/XLSX/TXT) o texto pegado.
    Los PDFs se leen con Apache Tika para extraer su texto (condiciones, coberturas)."""
    TIPO_ARCHIVO = 1
    TIPO_TEXTO = 2
    TIPO_CHOICES = (
        (TIPO_ARCHIVO, 'ARCHIVO'),
        (TIPO_TEXTO, 'TEXTO'),
    )
    rag = models.ForeignKey(
        RagAseguradora, on_delete=models.CASCADE, related_name='documentos', verbose_name='RAG AM',
    )
    tipo = models.PositiveSmallIntegerField(choices=TIPO_CHOICES, default=TIPO_ARCHIVO, verbose_name='Tipo')
    archivo = models.FileField(
        upload_to='ia/documentos/', blank=True, null=True, verbose_name='Archivo',
        validators=[FileExtensionValidator(['pdf', 'csv', 'xlsx', 'txt']), FileMaxSizeInMbValidator(10)],
    )
    texto = models.TextField(
        blank=True, null=True, verbose_name='Texto',
        help_text='Condiciones, exclusiones, preguntas frecuentes, etc.',
    )
    descripcion = models.CharField(
        max_length=255, blank=True, default='', verbose_name='Descripción',
        help_text='Qué contiene este documento (ej: "Condiciones generales plan Vida Sana 2026").',
    )

    class Meta:
        verbose_name = 'Documento de RAG AM'
        verbose_name_plural = 'Documentos de RAG AM'

    def __str__(self):
        return '%s — %s' % (self.rag, self.descripcion or self.get_tipo_display())


class ConversacionIA(ModeloBase):
    """Una conversación del cliente sobre UNA cotización de asistencia médica."""
    empresa = models.ForeignKey(
        'seguridad.Empresa', on_delete=models.CASCADE, related_name='conversaciones_ia',
        verbose_name='Empresa',
    )
    cotizacion = models.ForeignKey(
        'cotizador_am.CotizacionAM', on_delete=models.CASCADE, related_name='conversaciones_ia',
        blank=True, null=True, verbose_name='Cotización AM',
        help_text='Vacía en la etapa «antes de cotizar»: en el paso 1 el visitante todavía '
                  'no cargó sus datos, así que no hay cotización de la que hablar — el '
                  'asistente responde solo con la base de conocimiento.',
    )
    session_key = models.CharField(max_length=64, blank=True, default='', db_index=True, verbose_name='Sesión')
    origen = models.CharField(
        max_length=15, choices=ORIGEN_CONVERSACION_CHOICES, default=ORIGEN_COTIZACION,
        db_index=True, verbose_name='Abierta desde',
        help_text='La pantalla desde la que el cliente abrió el asistente. No cambia '
                  'aunque la conversación avance de etapa.',
    )
    etapa = models.CharField(
        max_length=10, choices=ETAPA_CONVERSACION_CHOICES, default='planes', verbose_name='Etapa',
    )
    contexto_pdf = models.TextField(
        blank=True, default='', editable=False, verbose_name='Contexto extraído de PDFs',
    )
    contexto_pdf_procesado = models.BooleanField(
        default=False, editable=False, verbose_name='PDFs ya procesados',
    )
    # Resumen rolling del historial: lo que ya salió de la ventana de 8 mensajes
    # del prompt se condensa aquí (≤700 chars) y viaja en el bloque volátil del
    # system. Se actualiza en background cada RESUMEN_CADA_N mensajes
    # (ia/funciones/historial.py). Migración pendiente en el servidor.
    resumen_historial = models.TextField(
        blank=True, default='', editable=False, verbose_name='Resumen del historial',
    )
    resumen_hasta_mensaje_id = models.IntegerField(
        default=0, editable=False, verbose_name='Resumido hasta el mensaje',
    )
    version_agente = models.PositiveIntegerField(
        null=True, blank=True, editable=False, verbose_name='Versión del agente',
        help_text='Número de la versión de prompts y textos con que se abrió: así una '
                  'respuesta rara se puede rastrear a la versión que la produjo.',
    )

    todos = models.Manager()
    objects = EmpresaManager()

    class Meta:
        base_manager_name = 'todos'
        verbose_name = 'Conversación IA de Asistencia Médica'
        verbose_name_plural = 'Conversaciones IA de Asistencia Médica'

    def __str__(self):
        return 'Conv AM #%s — cot %s (%s)' % (self.pk, self.cotizacion_id, self.empresa.nombre)

    def get_mensajes(self):
        return self.mensajes.filter(status=True).order_by('id')

    def get_consumos(self):
        """Consumos de esta conversación AM.

        `ConsumoIA.conversacion` es un FK legacy que el chat AM no usa: no
        puede apuntar a una `ConversacionIA`, por eso el motor AM registra el
        consumo con `conversacion=None` y deja el enlace en
        `metadatos['am_conversacion_id']`. Este helper es la forma soportada de
        recuperarlo — sin él, todo reporte de consumo AM sale en cero.

        No filtra por empresa —ni con el manager ni a mano— porque
        `am_conversacion_id` ya apunta a UNA conversación: agregar la empresa solo
        creaba puntos ciegos. Un administrador del cotizador principal abriendo el
        hilo de otro bróker veía todo en cero, y el gasto de las tareas del sistema
        (que se registra con `empresa=None`) desaparecía del total del hilo.
        """
        from ia.models import ConsumoIA
        return ConsumoIA.todos.filter(
            metadatos__am_conversacion_id=self.pk).order_by('fecha')

    def totales_consumo(self):
        """(tokens, costo_usd, llamadas) de la conversación AM."""
        from django.db.models import Count, Sum
        agg = self.get_consumos().aggregate(
            tokens=Sum('tokens_total'), costo=Sum('costo_usd'), llamadas=Count('id'))
        return agg['tokens'] or 0, agg['costo'] or 0, agg['llamadas'] or 0


class MensajeIA(ModeloBase):
    """Mensaje del chat AM. `util` guarda el 👍/👎; con 👍 el par pregunta→respuesta
    se embebe al RAG general AM (aprendizaje cross-empresa)."""
    conversacion = models.ForeignKey(
        ConversacionIA, on_delete=models.CASCADE, related_name='mensajes',
        verbose_name='Conversación',
    )
    role = models.CharField(max_length=10, choices=ROLE_MENSAJE_CHOICES, verbose_name='Rol')
    contenido = models.TextField(verbose_name='Contenido')
    util = models.BooleanField(null=True, default=None, verbose_name='¿Fue útil?')
    en_rag = models.BooleanField(default=False, editable=False, verbose_name='Aprendido en RAG')
    proveedor = models.CharField(max_length=30, blank=True, default='', editable=False, verbose_name='Proveedor')
    modelo = models.CharField(max_length=100, blank=True, default='', editable=False, verbose_name='Modelo')
    canal = models.CharField(
        max_length=5, choices=CANAL_MENSAJE_CHOICES, default='chat', db_index=True,
        verbose_name='Canal', help_text='Chat y voz comparten la conversación.')
    traza_voz = models.JSONField(blank=True, null=True, editable=False, verbose_name='Traza de la voz')

    class Meta:
        verbose_name = 'Mensaje IA de Asistencia Médica'
        verbose_name_plural = 'Mensajes IA de Asistencia Médica'
        ordering = ['id']

    def __str__(self):
        return '[%s] %s' % (self.role, (self.contenido or '')[:60])


class TrazaRAG(models.Model):
    """Una fila por consulta a un RAG: qué se buscó, cuánto volvió y cuánto
    tardó. Es la base para medir el retrieval (hit-rate, RAGs muertos, k
    sobredimensionado) sin adivinar. Portado de backmanageria (motor/traza_rag).
    Best-effort: perder una traza jamás rompe el turno. Migración pendiente en
    el servidor."""
    empresa = models.ForeignKey(
        'seguridad.Empresa', on_delete=models.CASCADE, related_name='trazas_rag',
        verbose_name='Empresa', blank=True, null=True,
    )
    ramo = models.CharField(max_length=12, blank=True, default='', verbose_name='Ramo')
    rag = models.CharField(max_length=150, blank=True, default='', verbose_name='RAG consultado')
    consulta = models.CharField(max_length=300, blank=True, default='', verbose_name='Consulta')
    fragmentos = models.IntegerField(default=0, verbose_name='Fragmentos devueltos')
    chars = models.IntegerField(default=0, verbose_name='Caracteres devueltos')
    latencia_ms = models.IntegerField(default=0, verbose_name='Latencia (ms)')
    motor = models.CharField(max_length=20, blank=True, default='', verbose_name='Motor',
                             help_text='hibrido (FAISS+BM25) o bm25 (sin key de embeddings)')
    fecha = models.DateTimeField(auto_now_add=True, verbose_name='Fecha')

    todos = models.Manager()
    objects = EmpresaManager()

    class Meta:
        base_manager_name = 'todos'
        verbose_name = 'Traza de consulta RAG'
        verbose_name_plural = 'Trazas de consultas RAG'

    def __str__(self):
        return '%s → %s (%s frag, %s ms)' % (self.consulta[:40], self.rag, self.fragmentos, self.latencia_ms)


class ConsumoIA(models.Model):
    """Registro de consumo de tokens POR EMPRESA por cada llamada al LLM/embeddings."""
    empresa = models.ForeignKey(
        'seguridad.Empresa', on_delete=models.CASCADE, related_name='consumos_ia',
        verbose_name='Empresa', blank=True, null=True,
    )
    conversacion = models.ForeignKey(
        ConversacionIA, on_delete=models.SET_NULL, blank=True, null=True,
        related_name='consumos', verbose_name='Conversación',
    )
    credencial = models.ForeignKey(
        'CredencialIA', on_delete=models.SET_NULL, blank=True, null=True,
        related_name='consumos', verbose_name='API Key usada',
    )
    fecha = models.DateTimeField(auto_now_add=True, db_index=True, verbose_name='Fecha')
    tokens_entrada = models.IntegerField(default=0, verbose_name='Tokens entrada')
    tokens_salida = models.IntegerField(default=0, verbose_name='Tokens salida')
    tokens_total = models.IntegerField(default=0, verbose_name='Tokens total')
    modelo = models.CharField(max_length=100, blank=True, default='', verbose_name='Modelo')
    proveedor = models.CharField(max_length=30, blank=True, default='', verbose_name='Proveedor')
    costo_usd = models.DecimalField(
        max_digits=12, decimal_places=6, default=0, verbose_name='Costo USD (estimado)',
    )
    origen = models.CharField(
        max_length=20, choices=ORIGEN_CONSUMO_CHOICES, default='chat', db_index=True, verbose_name='Origen',
    )
    metadatos = models.JSONField(
        blank=True, null=True, verbose_name='Detalle',
        help_text='Pregunta, tamaño de contexto, latencia, RAGs consultados, etc.',
    )

    todos = models.Manager()
    objects = EmpresaManager()

    class Meta:
        base_manager_name = 'todos'
        verbose_name = 'Consumo IA de Cotización'
        verbose_name_plural = 'Consumos IA de Cotización'
        ordering = ['-fecha']
        indexes = [models.Index(fields=['empresa', 'fecha'])]

    def __str__(self):
        return '%s — %s tokens (%s)' % (self.empresa, self.tokens_total, self.fecha.strftime('%Y-%m-%d'))


class LogIA(models.Model):
    """Log de errores/avisos del asistente IA — para saber si algo se cae y por qué."""
    NIVEL_CHOICES = (
        ('error', 'Error'),
        ('warning', 'Aviso'),
    )
    empresa = models.ForeignKey(
        'seguridad.Empresa', on_delete=models.CASCADE, related_name='logs_ia',
        verbose_name='Empresa', blank=True, null=True,
    )
    fecha = models.DateTimeField(auto_now_add=True, db_index=True, verbose_name='Fecha')
    nivel = models.CharField(max_length=10, choices=NIVEL_CHOICES, default='error', verbose_name='Nivel')
    origen = models.CharField(
        max_length=50, blank=True, default='', verbose_name='Origen',
        help_text='chat, construir_rag, feedback, etc.',
    )
    mensaje = models.TextField(verbose_name='Mensaje')
    traceback = models.TextField(blank=True, null=True, verbose_name='Traceback')
    metadatos = models.JSONField(blank=True, null=True, verbose_name='Datos adicionales')

    todos = models.Manager()
    objects = EmpresaManager()

    class Meta:
        base_manager_name = 'todos'
        verbose_name = 'Log IA de Cotización'
        verbose_name_plural = 'Logs IA de Cotización'
        ordering = ['-fecha']

    def __str__(self):
        return '[%s] %s — %s' % (self.nivel, self.origen, (self.mensaje or '')[:80])


class VersionAgente(ModeloBase):
    """Versiones de un agente IA (ALMA del cotizador AM): identidad, voz, textos de
    pantalla, instrucciones y parámetros en un solo JSON.

    Global, sin columna `empresa`: el agente es el mismo para todos los brókers y cada
    uno solo cambia su nombre y su contacto. El laboratorio edita el BORRADOR
    (numero=0, uno por agente); publicar lo convierte en la versión siguiente y la deja
    activa; cualquier publicada se puede reactivar.
    """
    BORRADOR = ESTADO_VERSION_BORRADOR
    PUBLICADA = ESTADO_VERSION_PUBLICADA

    agente = models.CharField(max_length=30, db_index=True, verbose_name='Agente')
    numero = models.PositiveIntegerField(default=0, verbose_name='Versión (0 = borrador)')
    estado = models.CharField(
        max_length=10, choices=ESTADO_VERSION_CHOICES, default=ESTADO_VERSION_BORRADOR,
        verbose_name='Estado')
    activa = models.BooleanField(default=False, db_index=True, verbose_name='Activa')
    nota = models.CharField(max_length=200, blank=True, default='', verbose_name='Qué cambió')
    datos = models.JSONField(default=dict, blank=True, verbose_name='Configuración')
    publicada_en = models.DateTimeField(null=True, blank=True, verbose_name='Publicada el')
    publicada_por = models.ForeignKey(
        'autenticacion.Usuario', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='Publicada por')
    activada_en = models.DateTimeField(null=True, blank=True, verbose_name='Activada el')

    class Meta:
        verbose_name = 'Versión de agente IA'
        verbose_name_plural = 'Versiones de agentes IA'
        ordering = ('agente', '-numero')

    def __str__(self):
        return '%s · %s' % (self.agente, 'borrador' if self.estado == ESTADO_VERSION_BORRADOR
                            else 'v%s' % self.numero)


class TrabajoIA(ModeloBase):
    """Cola persistente del motor IA en Postgres (SKIP LOCKED), sin Redis ni Celery.

    Reemplaza los hilos daemon: resumir historiales, preparar RAGs. Lo consume el
    comando `procesar_cola_ia`. La `empresa` va explícita porque el worker corre fuera
    de un request y el manager por empresa no tiene de dónde sacarla.
    """
    empresa = models.ForeignKey(
        'seguridad.Empresa', on_delete=models.CASCADE, null=True, blank=True,
        related_name='trabajos_ia', verbose_name='Empresa',
        help_text='Vacía en las tareas del sistema (no son de ningún bróker).')
    clave = models.CharField(max_length=180, unique=True, verbose_name='Clave de deduplicación')
    tipo = models.CharField(max_length=30, verbose_name='Tipo')
    datos = models.JSONField(default=dict, verbose_name='Datos')
    estado = models.CharField(
        max_length=15, choices=ESTADO_TRABAJO_CHOICES, default='pendiente', verbose_name='Estado')
    intentos = models.PositiveIntegerField(default=0, verbose_name='Intentos')
    solicitudes = models.PositiveIntegerField(default=1, verbose_name='Veces encolado')
    disponible = models.DateTimeField(default=timezone.now, verbose_name='Disponible desde')
    arrendamiento = models.DateTimeField(null=True, blank=True, verbose_name='Tomado hasta')
    propietario = models.UUIDField(null=True, blank=True, verbose_name='Worker')
    traza_id = models.UUIDField(default=uuid.uuid4, verbose_name='Traza')
    creado = models.DateTimeField(default=timezone.now, verbose_name='Creado')
    terminado = models.DateTimeField(null=True, blank=True, verbose_name='Terminado')
    resultado = models.JSONField(default=dict, verbose_name='Resultado')
    error = models.TextField(blank=True, default='', verbose_name='Error')

    class Meta:
        verbose_name = 'Trabajo IA'
        verbose_name_plural = 'Trabajos IA'
        ordering = ['-creado']
        indexes = [models.Index(fields=['estado', 'disponible'])]

    def __str__(self):
        return '%s · %s' % (self.tipo, self.get_estado_display())


class TarifaIA(ModeloBase):
    """Tarifa de un modelo con fecha de vigencia. Global: el proveedor cobra igual a
    todos los brókers.

    Cada consumo guarda una fotografía de la tarifa con que se calculó
    (`metadatos.tarifa_snapshot`): cargar una tarifa nueva no recalcula el histórico.
    Sin fila vigente se usa el Catálogo LLM y, por último, `ia/consumo/precios.py`.
    """
    proveedor = models.CharField(max_length=40, verbose_name='Proveedor',
                                 help_text='gemini, openai, claude, ollama, deepseek, huawei.')
    modelo = models.CharField(max_length=100, verbose_name='Modelo')
    region = models.CharField(max_length=60, default='global', verbose_name='Región')
    vigente_desde = models.DateField(verbose_name='Vigente desde')
    entrada = models.DecimalField(max_digits=15, decimal_places=6, verbose_name='USD por 1M entrada')
    salida = models.DecimalField(max_digits=15, decimal_places=6, verbose_name='USD por 1M salida')
    cache_lectura = models.DecimalField(max_digits=15, decimal_places=6, default=0,
                                        verbose_name='USD por 1M leídos de caché')
    cache_escritura_5m = models.DecimalField(max_digits=15, decimal_places=6, default=0,
                                             verbose_name='USD por 1M escritos en caché (5 min)')
    cache_escritura_1h = models.DecimalField(max_digits=15, decimal_places=6, default=0,
                                             verbose_name='USD por 1M escritos en caché (1 h)')
    fuente = models.URLField(max_length=500, verbose_name='Fuente', help_text='Página oficial de precios.')

    class Meta:
        verbose_name = 'Tarifa IA'
        verbose_name_plural = 'Tarifas IA'
        ordering = ['-vigente_desde', '-id']
        unique_together = (('proveedor', 'modelo', 'region', 'vigente_desde'),)

    def __str__(self):
        return '%s · %s desde %s' % (self.proveedor, self.modelo, self.vigente_desde)


class ConocimientoEditorialIA(ModeloBase):
    """Conocimiento GLOBAL que un administrador aprueba antes de que el asistente lo
    use con todos los brókers.

    Un 👍 de un cliente ya no enseña solo: cualquiera podía escribir una pregunta
    tramposa, votarla y dejarla en el RAG general de todos. Ahora el 👍 queda como
    señal en la conversación y lo que se aprende pasa por aquí: pregunta, respuesta
    y una fuente verificable. Solo lo `aprobado` entra al RAG general al reconstruirlo
    (`ia/rag/editorial.py`) y la fuente de verdad lo sirve sin llamar al modelo.
    """
    ramo = models.CharField(max_length=15, choices=RAMO_EDITORIAL_CHOICES, default='am',
                            verbose_name='Ramo')
    pregunta = models.TextField(verbose_name='Pregunta')
    respuesta = models.TextField(verbose_name='Respuesta')
    fuente = models.TextField(verbose_name='Fuente',
                              help_text='Documento o referencia verificable; nunca datos de un cliente.')
    estado = models.CharField(max_length=15, choices=ESTADO_EDITORIAL_CHOICES, default='pendiente',
                              verbose_name='Estado')
    revision = models.PositiveIntegerField(default=1, verbose_name='Revisión')
    revisado_por = models.ForeignKey('autenticacion.Usuario', null=True, blank=True,
                                     on_delete=models.SET_NULL, related_name='+', verbose_name='Revisado por')
    revisado_en = models.DateTimeField(null=True, blank=True, verbose_name='Revisado el')
    motivo = models.TextField(blank=True, default='', verbose_name='Motivo')

    class Meta:
        verbose_name = 'Conocimiento editorial IA'
        verbose_name_plural = 'Conocimiento editorial IA'
        ordering = ['-id']

    def __str__(self):
        return (self.pregunta or '')[:80]


class ConfiguracionVoz(ModeloBase):
    """Voz del asistente para TODOS los brókers: una sola fila (`get_solo`), base de
    todos los agentes; lo propio de cada agente va en `agentes` (`para_agente`). La
    edita el Laboratorio de voz a través de la versión del agente (ia/versiones.py):
    se escribe aquí al publicar. Cada bróker la enciende con
    `ConfiguracionIAEmpresa.voz_habilitada`."""
    SENS_INICIO_CHOICES = SENS_INICIO_CHOICES
    SENS_FIN_CHOICES = SENS_FIN_CHOICES
    TRANSCRIPCION_NAVEGADOR = TRANSCRIPCION_NAVEGADOR
    TRANSCRIPCION_PROPIA = TRANSCRIPCION_PROPIA
    TRANSCRIPCION_IA = TRANSCRIPCION_IA
    TRANSCRIPCION_CHOICES = TRANSCRIPCION_CHOICES
    IDIOMA_ESCUCHA_CHOICES = IDIOMA_ESCUCHA_CHOICES
    MODO_IA = MODO_VOZ_IA
    MODO_GRATIS = MODO_VOZ_GRATIS
    MODO_EDGE = MODO_VOZ_EDGE
    MODO_PIPER = MODO_VOZ_PIPER
    MODOS_SERVIDOR = (MODO_VOZ_EDGE, MODO_VOZ_PIPER)
    MODO_CHOICES = MODO_VOZ_CHOICES
    CAMPOS_POR_AGENTE = ('activo_cotizador', 'estilo_avatar', 'rotulo_en_vivo', 'modo', 'credencial',
                         'voz', 'voz_servidor', 'voz_navegador', 'silencio_ms', 'prefijo_ms', 'sens_inicio',
                         'sens_fin', 'umbral_mic', 'corte_local', 'inactividad_min', 'transcripcion', 'idioma_escucha')

    transcripcion = models.CharField(max_length=10, choices=TRANSCRIPCION_CHOICES, default=TRANSCRIPCION_NAVEGADOR,
                                     verbose_name='Escucha en Opera, Brave y Firefox')
    idioma_escucha = models.CharField(max_length=8, choices=IDIOMA_ESCUCHA_CHOICES, default='es-EC',
                                      verbose_name='Idioma del reconocimiento en Chrome, Edge y Safari')
    estilo_avatar = models.CharField(max_length=20, default='asistente', verbose_name='Imagen del asistente',
                                     help_text='Catálogo versionado en ia/voz/avatares.py.')
    rotulo_en_vivo = models.CharField(
        max_length=40, default='ALMA · EN VIVO', verbose_name='Rótulo de la ventana en vivo',
        help_text='Texto junto al punto rojo, arriba de la ventana de voz.')
    activo_cotizador = models.BooleanField(
        default=False, verbose_name='Voz visible en el cotizador',
        help_text='Muestra el botón "Hablar" en el chat de los brókers que tienen la voz encendida.')
    modo = models.CharField(max_length=10, choices=MODO_VOZ_CHOICES, default=MODO_VOZ_GRATIS,
                            verbose_name='Modo de voz')
    credencial = models.ForeignKey(
        'CredencialIA', on_delete=models.SET_NULL, blank=True, null=True,
        limit_choices_to={'uso': USO_VOZ, 'status': True}, related_name='configuraciones_voz',
        verbose_name='Credencial de IA de voz')
    voz = models.CharField(max_length=40, default='Kore', verbose_name='Voz de IA')
    voz_servidor = models.CharField(
        max_length=80, blank=True, default='', verbose_name='Voz del servidor propio',
        help_text='Voz de Edge o Piper (la lista sale del propio servidor). Vacía: la voz por defecto.')
    voz_navegador = models.CharField(
        max_length=120, blank=True, default='', verbose_name='Voz gratis (del navegador)',
        help_text='Nombre de la voz preferida. Si el equipo del cliente no la tiene, la mejor en español.')
    silencio_ms = models.PositiveIntegerField(default=700, verbose_name='Silencio para cerrar turno (ms)')
    prefijo_ms = models.PositiveIntegerField(default=200, verbose_name='Relleno antes de la voz (ms)')
    sens_inicio = models.CharField(max_length=40, choices=SENS_INICIO_CHOICES,
                                   default='START_SENSITIVITY_HIGH', verbose_name='Sensibilidad de inicio')
    sens_fin = models.CharField(max_length=40, choices=SENS_FIN_CHOICES,
                                default='END_SENSITIVITY_LOW', verbose_name='Sensibilidad de fin')
    umbral_mic = models.DecimalField(max_digits=5, decimal_places=3, default=0.02,
                                     verbose_name='Umbral del micrófono local')
    corte_local = models.BooleanField(default=False, verbose_name='Corte local al interrumpir')
    inactividad_min = models.PositiveSmallIntegerField(default=3, verbose_name='Cortar tras inactividad (min)')
    agentes = models.JSONField(default=dict, blank=True, verbose_name='Voz por agente')

    class Meta:
        verbose_name = 'Configuración de voz de los agentes'
        verbose_name_plural = 'Configuración de voz de los agentes'

    def __str__(self):
        return 'Voz: %s · %s' % (self.get_modo_display(), self.voz)

    @classmethod
    def get_solo(cls):
        obj = cls.objects.filter(status=True).order_by('pk').first()
        if obj is None:
            obj = cls()
            obj.save()
        return obj

    def guardar(self, request=None):
        if getattr(self, '_agente', None):
            raise ValueError('La configuración de un agente se guarda con guardar_agente().')
        self.save(request) if request is not None else self.save()

    def para_agente(self, codigo):
        """Copia en memoria con lo propio del agente aplicado sobre la global; no se guarda."""
        copia = self.con_valores((self.agentes or {}).get(codigo))
        copia._agente = codigo
        return copia

    def con_valores(self, valores):
        """Copia en memoria con `valores` aplicados (solo CAMPOS_POR_AGENTE; vacío = el
        de esta fila). La usa el laboratorio para probar sin guardar."""
        import copy
        from decimal import Decimal
        copia = copy.copy(self)
        for campo, valor in (valores or {}).items():
            if campo not in self.CAMPOS_POR_AGENTE or valor in (None, ''):
                continue
            if campo == 'credencial':
                copia.credencial_id = int(valor)
                copia._state = copy.copy(self._state)
                copia._state.fields_cache = {}
            elif campo == 'umbral_mic':
                copia.umbral_mic = Decimal(str(valor))
            else:
                setattr(copia, campo, valor)
        return copia

    def guardar_agente(self, codigo, valores, request=None):
        """Guarda lo propio de un agente (solo campos permitidos; vacío = usar el global)."""
        propios = {k: v for k, v in (valores or {}).items() if k in self.CAMPOS_POR_AGENTE and v not in (None, '')}
        agentes = dict(self.agentes or {})
        agentes[codigo] = propios
        self.agentes = agentes
        self.guardar(request)

    def como_dict(self):
        return {
            'activo_cotizador': self.activo_cotizador, 'estilo_avatar': self.estilo_avatar,
            'rotulo_en_vivo': self.rotulo_en_vivo,
            'modo': self.modo, 'credencial': self.credencial_id, 'voz': self.voz,
            'voz_navegador': self.voz_navegador, 'voz_servidor': self.voz_servidor,
            'silencio_ms': self.silencio_ms, 'prefijo_ms': self.prefijo_ms,
            'sens_inicio': self.sens_inicio, 'sens_fin': self.sens_fin,
            'umbral_mic': float(self.umbral_mic), 'corte_local': self.corte_local,
            'inactividad_min': self.inactividad_min, 'transcripcion': self.transcripcion,
            'idioma_escucha': self.idioma_escucha,
        }


class ReporteLiveIA(ModeloBase):
    """Identidad de cada turno de Gemini Live que reporta el navegador: un reenvío del
    mismo turno no duplica el mensaje ni el consumo."""
    conversacion = models.ForeignKey(ConversacionIA, on_delete=models.CASCADE, related_name='reportes_live',
                                     verbose_name='Conversación')
    turno_id = models.CharField(max_length=80, verbose_name='Turno')
    huella = models.CharField(max_length=64, verbose_name='Huella')
    mensaje_id = models.IntegerField(null=True, blank=True, verbose_name='Mensaje')

    class Meta:
        verbose_name = 'Reporte de turno Live'
        verbose_name_plural = 'Reportes de turnos Live'
        unique_together = (('conversacion', 'turno_id'),)
