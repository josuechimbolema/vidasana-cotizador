from datetime import datetime
from decimal import Decimal

from django.contrib.auth.models import Group
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.postgres.fields import ArrayField
from django.core.validators import MinValueValidator, MaxValueValidator, FileExtensionValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.safestring import mark_safe

from area_geografica.models import Ciudad
from autenticacion.models import Usuario
from core.crypto import EncryptedTextField
from core.custom_models import ModeloBase, NormalModel
from core.managers_empresa import EmpresaManager
from core.models_utils import FileNameUploadToPath
from core.validadores import solo_numeros, validar_etiqueta_dns, FileMaxSizeInMbValidator
from ia.consumo.precios import PRECIOS_USD_POR_1M_DEFAULT as PRECIOS_IA_DEFAULT
from backcotizador.settings import AUTH_USER_MODEL


class ErrorLog(models.Model):
    usuario = models.ForeignKey(AUTH_USER_MODEL, on_delete=models.PROTECT, verbose_name='Usuario', blank=True, null=True)
    archivo = models.TextField(verbose_name='Archivo', blank=True, null=True)
    metodo = models.CharField(max_length=100, verbose_name='Metodo', blank=True, null=True)
    accion = models.CharField(max_length=100, verbose_name='Acción', blank=True, null=True)
    tipo = models.CharField(max_length=100, verbose_name='Tipo Error', blank=True, null=True)
    linea = models.CharField(max_length=100, verbose_name='Linea', blank=True, null=True)
    descripcion = models.TextField(verbose_name='Descripción', blank=True, null=True)
    corregido = models.BooleanField(default=False, verbose_name="¿Error Corregido?")
    fecha = models.DateTimeField(verbose_name='Fecha', auto_now_add=True)

    def save(self, force_insert=False, force_update=False, using=None, **kwargs):
        self.accion = self.accion.upper()
        super(ErrorLog, self).save(force_insert, force_update, using)

    def __str__(self):
        return "{} - {} - {} [{}]".format(self.tipo, self.linea, self.descripcion, self.accion)

    class Meta:
        verbose_name = 'ErrorLog'
        verbose_name_plural = 'ErrorLogs'
        ordering = ('-fecha', 'pk')


class AudiUsuarioTabla(models.Model):
    usuario = models.ForeignKey(AUTH_USER_MODEL, on_delete=models.PROTECT, verbose_name='Usuario', editable=False)
    usuario_admin = models.ForeignKey(AUTH_USER_MODEL, editable=False, on_delete=models.PROTECT,
                                      verbose_name='Usuario Administrador', blank=True, null=True,
                                      related_name="fk_usuario_admin")
    # GenericForeignKey
    content_type = models.ForeignKey("contenttypes.ContentType", on_delete=models.CASCADE)
    object_id = models.PositiveIntegerField()
    modelo = GenericForeignKey('content_type', 'object_id')
    # ----------------------------------------------------------------
    registroname = models.CharField(max_length=1000, editable=False, verbose_name='Registro Name')
    accion = models.CharField(max_length=100, verbose_name='Acción', editable=False)
    fecha = models.DateTimeField(verbose_name='Fecha', auto_now_add=True)
    datos_json = models.TextField(verbose_name="Datos en formato json", null=True, blank=True, editable=False)
    ip = models.CharField(max_length=1000, blank=True, null=True, verbose_name='Ip')

    def save(self, force_insert=False, force_update=False, using=None, **kwargs):
        self.registroname = str(self.registroname).upper()
        self.accion = self.accion.upper()
        super(AudiUsuarioTabla, self).save(force_insert, force_update, using)

    def get_model_name(self):
        return self.modelo.__class__.__name__ if self.modelo else ''

    def __str__(self):
        return "{} - {} - {} [{}]".format(self.usuario.username, self.modelo.__class__.__name__ if self.modelo else '', self.registroname, self.accion)

    class Meta:
        verbose_name = 'Auditoría Usuario'
        verbose_name_plural = 'Auditorías Usuarios'
        ordering = ('-fecha', 'pk')


PRIORIDAD_NOTIFICACION = (
    (1, u'Alta'),
    (2, u'Media'),
    (3, u'Baja')
)

TIPO_NOTIFICACION = (
    (1, u'Mensaje'),
    (2, u'Proceso'),
    (3, u'Información'),
    (4, u'Error')
)


class Notificacion(ModeloBase):
    titulo = models.CharField(verbose_name=u'Titulo de la Notificación', max_length=300, null=True, blank=True)
    cuerpo = models.TextField(verbose_name=u'Cuerpo de la Notificación', null=True, blank=True)
    destinatario = models.ForeignKey('autenticacion.Usuario', verbose_name=u'Destinatario', on_delete=models.CASCADE)
    url = models.CharField(verbose_name=u'URL de enlace directo', max_length=300, null=True, blank=True)
    leido = models.BooleanField(default=False, verbose_name=u'Leído')
    fecha_hora_leido = models.DateTimeField(blank=True, null=True, verbose_name=u'Fecha y hora de leido')
    fecha_hora_visible = models.DateTimeField(blank=True, null=True, verbose_name=u'Fecha y hora visible')
    prioridad = models.IntegerField(choices=PRIORIDAD_NOTIFICACION, null=True, blank=True, verbose_name=u'Prioridad')
    tipo = models.IntegerField(choices=TIPO_NOTIFICACION, default=1, verbose_name=u'Tipo Notificación')
    en_proceso = models.BooleanField(default=False, verbose_name='En Proceso')
    error = models.BooleanField(default=False, verbose_name='Error al ejecutar el reporte')

    def color_str(self):
        color = 'text-black'
        if self.tipo == 1:
            color = 'text-info'
        elif self.tipo == 2:
            color = 'text-primary'
        elif self.tipo == 3:
            color = 'text-success'
        elif self.tipo == 4:
            color = 'text-danger'
        return color

    def __str__(self):
        return u'Notificación: %s - Para: %s' % (self.titulo, self.destinatario)

    def diasingresado(self):
        # fecha_registro es DateTimeField (ver ModeloBase). Antes se intentaba combinar
        # con self.hora_registro, que no existe como campo → AttributeError.
        fh = self.fecha_registro
        if fh is None:
            return ''
        if isinstance(fh, datetime):
            fecha_hora_registro = fh
        else:
            # En caso extremo de que sea un date, asume medianoche
            fecha_hora_registro = datetime.combine(fh, datetime.min.time())
        # Normalizar timezone para la resta
        tiempo_actual = timezone.now()
        if timezone.is_aware(tiempo_actual) and timezone.is_naive(fecha_hora_registro):
            fecha_hora_registro = timezone.make_aware(fecha_hora_registro, timezone.get_current_timezone())
        elif timezone.is_naive(tiempo_actual) and timezone.is_aware(fecha_hora_registro):
            tiempo_actual = timezone.make_aware(tiempo_actual, timezone.get_current_timezone())
        tiempo_transcurrido = tiempo_actual - fecha_hora_registro
        dias = tiempo_transcurrido.days
        segundos = tiempo_transcurrido.seconds
        horas = segundos // 3600
        minutos = (segundos // 60) % 60
        segundos = segundos % 60
        return f"{dias} días, {horas} horas, {minutos} minutos, {segundos} segundos"

    def save(self, *args, **kwargs):
        es_nuevo = self._state.adding
        super(Notificacion, self).save(*args, **kwargs)
        if es_nuevo and self.destinatario_id:
            self._disparar_webpush()

    def _disparar_webpush(self):
        try:
            from pwa.notificaciones import enviar_push_usuario
        except ImportError:
            return
        try:
            head = (self.titulo or 'Nueva notificación').strip()[:120] or 'Nueva notificación'
            body = (self.cuerpo or '').strip()[:200]
            enviar_push_usuario(
                self.destinatario,
                head=head,
                body=body,
                url=(self.url or None),
                tag=f'notif-{self.pk}',
                require_interaction=(self.prioridad == 1),
                extra={'tipo': self.tipo, 'prioridad': self.prioridad, 'notif_id': self.pk},
            )
        except Exception:
            import logging
            logging.getLogger(__name__).exception(
                'No se pudo disparar webpush para Notificacion %s', self.pk,
            )

    class Meta:
        verbose_name = u"Notificación"
        verbose_name_plural = u"Notificaciones"
        ordering = ['destinatario', 'fecha_registro', ]


LADO_BOTON_CHAT_CHOICES = (
    ('izquierda', 'Izquierda'),
    ('derecha', 'Derecha'),
)


class Configuracion(ModeloBase):
    nombre_empresa = models.CharField(max_length=1000, verbose_name='Nombre de la Empresa')
    alias = models.CharField(max_length=1000, blank=True, null=True, verbose_name='Alias')
    titulo = models.CharField(max_length=1000, blank=True, null=True, verbose_name='Título Web')
    descripcion = models.CharField(max_length=1000, blank=True, null=True, verbose_name='Descripción Web')
    telefono = models.CharField(max_length=100, blank=True, null=True, verbose_name='Teléfono')
    email = models.CharField(max_length=100, blank=True, null=True, verbose_name='Email Empresa')
    web = models.CharField(max_length=100, blank=True, null=True, verbose_name='Web')
    email_notificacion = models.CharField(max_length=100, blank=True, null=True, verbose_name='Email Notificaciones')
    direccion = models.CharField(max_length=300, blank=True, null=True, verbose_name='Dirección')
    terminosycondiciones = models.TextField(blank=True, null=True, verbose_name='Terminos y Condiciones')
    # DASHBOARDS
    dias_nuevo = models.PositiveIntegerField(default=30, verbose_name='Días para considerar un producto como nuevo')
    # DATOS LOGOS/FONDOS
    ico = models.FileField(upload_to='configuracion/', max_length=600, blank=True, null=True, verbose_name='Favicon', validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'tiff', 'webp', "jfif"]), FileMaxSizeInMbValidator(5)], help_text='Ícono de la pestaña del navegador. JPG, PNG o WEBP de hasta 5 MB.')
    logo_sistema = models.FileField(upload_to='configuracion/', validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'tiff', 'webp', "jfif"]), FileMaxSizeInMbValidator(5)], max_length=600, blank=True, null=True, verbose_name='Logo', help_text='Se usa sobre fondos claros: barra del sitio, pie y pantallas de acceso. JPG, PNG o WEBP de hasta 5 MB.')
    logo_sistema_white = models.FileField(upload_to='configuracion/', validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'tiff', 'webp', "jfif"]), FileMaxSizeInMbValidator(5)], max_length=600, blank=True, null=True, verbose_name='Logo versión blanca', help_text='Se usa sobre los fondos oscuros, como el hero del sitio público. JPG, PNG o WEBP de hasta 5 MB.')
    imagen_sidebar = models.FileField(upload_to='configuracion/', validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'tiff', 'webp', "jfif"]), FileMaxSizeInMbValidator(5)], max_length=600, blank=True, null=True, verbose_name='Imagen del sidebar', help_text='Se muestra en la barra lateral del panel, junto al nombre. Suele ser el isotipo o una versión compacta del logo. JPG, PNG o WEBP de hasta 5 MB.')
    imagen_landing = models.FileField(upload_to='configuracion/', validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'tiff', 'webp', "jfif"]), FileMaxSizeInMbValidator(5)], blank=True, null=True, verbose_name='Imagen Landing', help_text='Fondo del hero del sitio público. JPG, PNG o WEBP de hasta 5 MB.')

    pg_dump_cmd = models.CharField(
        max_length=1000, blank=True, null=True, verbose_name='Ruta de pg_dump (backups)',
        help_text='Ruta al ejecutable pg_dump para los backups de BD (ej. '
                  'C:\\Program Files\\PostgreSQL\\15\\bin\\pg_dump.exe). Vacío = se busca en el '
                  'PATH o en credenciales.json; si no está, el backup cae a dumpdata JSON.'
    )
    backup_retencion = models.PositiveSmallIntegerField(
        default=15, verbose_name='Backups a conservar',
        help_text='Cuántos backups de BD se guardan antes de rotar (borrar los más viejos).'
    )
    # ── IA de sistema ───────────────────────────────────────────────────────
    # El `default=` de cada campo ES la fuente de verdad: `ia/red/urls.py`
    # lo lee via `_meta` cuando la fila no tiene valor.
    ia_tika_url = models.URLField(
        'URL Servidor Tika (extracción de PDFs)', max_length=600, blank=True, null=True,
        default='https://tika.exducereonline.com',
        help_text='Apache Tika: lee el texto de los PDFs de planes y documentos del RAG.')
    ia_huawei_maas_url = models.URLField(
        'URL Base Huawei MaaS', max_length=600, blank=True, null=True,
        default='https://api.modelarts-maas.com/v1',
        help_text='Endpoint regional de Huawei Cloud MaaS (proveedor LLM).')
    ia_deepseek_url = models.URLField(
        'URL Base API DeepSeek', max_length=600, blank=True, null=True,
        default='https://api.deepseek.com', help_text='API de DeepSeek (compatible con OpenAI).')
    ia_gemini_url = models.URLField(
        'URL Base API Gemini', max_length=600, blank=True, null=True,
        default='https://generativelanguage.googleapis.com/v1beta/openai/',
        help_text='Endpoint compatible con OpenAI de Google Gemini (chat y embeddings).')
    ia_ollama_url = models.URLField(
        'URL Ollama por defecto', max_length=600, blank=True, null=True,
        default='https://ollama.com/v1',
        help_text='Se usa cuando la empresa no configura la suya. Para un servidor propio, '
                  'poner su URL (ej.: http://192.168.1.10:11434).')
    # Ollama no factura por token (Cloud es suscripcion fija; servidor propio es
    # infraestructura): estos precios son la IMPUTACION con la que el reporte de
    # consumo tarifa todo uso de Ollama.
    ia_ollama_precio_entrada = models.DecimalField(
        'Precio imputado Ollama — entrada (USD por 1M tokens)', max_digits=10,
        decimal_places=4, blank=True, null=True, default=PRECIOS_IA_DEFAULT[0],
        help_text='Ollama no factura por token: con este valor se imputa el costo de '
                  'los tokens de ENTRADA en los reportes de consumo.')
    ia_ollama_precio_salida = models.DecimalField(
        'Precio imputado Ollama — salida (USD por 1M tokens)', max_digits=10,
        decimal_places=4, blank=True, null=True, default=PRECIOS_IA_DEFAULT[1],
        help_text='Igual que el anterior, para los tokens de SALIDA.')
    # Voz del asistente. Vacío en Edge/Piper/Whisper = ese modo no se ofrece en el
    # laboratorio de voz; las dos de Gemini traen el endpoint oficial por defecto.
    ia_voz_edge_url = models.URLField(
        'Servidor de voz Edge (edge-tts)', max_length=600, blank=True, null=True, default='',
        help_text='Servidor propio de texto a voz con las voces neuronales de Microsoft (ej. '
                  'es-EC-AndreaNeural). Expone POST /tts y GET /voices. Vacío: el modo '
                  '"Servidor de voz Edge" no se ofrece.')
    ia_voz_piper_url = models.URLField(
        'Servidor de voz Piper', max_length=600, blank=True, null=True, default='',
        help_text='Servidor propio Piper (voces locales, sin internet). Expone POST /tts y '
                  'GET /voices. Vacío: el modo "Servidor de voz Piper" no se ofrece.')
    ia_voz_whisper_url = models.URLField(
        'Servidor de transcripción Whisper', max_length=600, blank=True, null=True, default='',
        help_text='Servicio externo stt-whisper (faster-whisper, sin IA de pago): transcribe la '
                  'voz del cliente en Opera, Brave y Firefox. Expone POST /stt (file, language, '
                  'prompt, vad) y GET /health. Vacío: la escucha "Servicio externo · Whisper" '
                  'no se ofrece.')
    ia_voz_gemini_api_url = models.URLField(
        'API Gemini nativa (voz)', max_length=600, blank=True, null=True,
        default='https://generativelanguage.googleapis.com/v1beta',
        help_text='Endpoint nativo de Google Gemini para la voz: texto a voz, lista de modelos '
                  'Live y tokens efímeros.')
    ia_voz_gemini_ws_url = models.CharField(
        'WebSocket de Gemini Live', max_length=600, blank=True, null=True,
        default=('wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.'
                 'v1beta.GenerativeService.BidiGenerateContentConstrained'),
        help_text='Dirección a la que el navegador se conecta para la voz en vivo (con el '
                  'token efímero).')
    ia_lado_boton_chat_am = models.CharField(
        'Lado del botón del chat — Asistencia médica', max_length=10,
        choices=LADO_BOTON_CHAT_CHOICES, default='izquierda',
        help_text='Dónde aparecen el botón y la ventana del asistente en el cotizador. '
                  'El botón de WhatsApp va al otro lado.')


    @staticmethod
    def get_instancia(empresa=None):
        """La configuración del sistema. Es un registro único.

        La marca de cada bróker no vive aquí sino en su Tenant (`Empresa`): logo,
        color, correo y teléfono propios. `empresa` se acepta y se ignora para no
        romper los llamados que la pasaban.
        """
        from core.funciones import db_table_exists
        try:
            if not db_table_exists(Configuracion._meta.db_table):
                return Configuracion()
            return Configuracion.objects.first() or Configuracion()
        except Exception:
            return Configuracion()

    @staticmethod
    def get_global():
        return Configuracion.get_instancia()

    class Meta:
        verbose_name = 'Configuración'
        verbose_name_plural = 'Configuración'
        permissions = (
            ("can_view_auditoria", "Puede ver auditorías"),
        )


class Modulo(ModeloBase):
    url = models.CharField(max_length=100)
    nombre = models.CharField(max_length=100)
    orden = models.IntegerField(default=0)
    icono = models.CharField(max_length=100, blank=True, null=True, verbose_name='Ícono')

    def __str__(self):
        return '{} ({})'.format(self.nombre, self.url)

    class Meta:
        verbose_name = 'URL del Sidebar'
        verbose_name_plural = 'URLs del Sidebar'
        ordering = ['nombre']


class GroupModulo(ModeloBase):
    group = models.OneToOneField(Group, on_delete=models.CASCADE)
    modulos = models.ManyToManyField(Modulo)

    def __str__(self):
        return '{}'.format(self.group.name)

    class Meta:
        verbose_name = 'Asignar Urls a cada rol de usuario'
        verbose_name_plural = 'Asignar Urls a cada rol de usuario'
        ordering = ('pk',)


class ModuloGrupo(ModeloBase):
    nombre = models.CharField(max_length=100)
    icono = models.CharField(max_length=100)
    modulos = models.ManyToManyField(Modulo)
    prioridad = models.IntegerField(null=True, blank=True)

    def __str__(self):
        return '{} {}'.format(self.nombre, self.prioridad)

    class Meta:
        verbose_name = 'Grupo de URLs del Sidebar'
        verbose_name_plural = 'Grupos de URLs del Sidebar'
        ordering = ('prioridad', 'nombre')
        # permissions = (
        #     ('')
        # )

    def modulos_ordenados(self):
        return self.modulos.all().order_by('orden')

    def modulos_activos(self):
        return self.modulos.filter(status=True).order_by('orden')


class ModuloFavorito(ModeloBase):
    """Accesos rápidos que cada usuario fijó en su panel.

    Cuelga del usuario, no de la empresa: es una preferencia personal, y la misma
    persona ve los mismos favoritos entre a la empresa que entre. Los módulos que
    su rol deje de tener se filtran al mostrarlos — dar de baja un permiso no exige
    limpiar los favoritos de nadie.
    """

    usuario = models.OneToOneField(
        Usuario, on_delete=models.CASCADE, related_name='favoritos_panel',
        verbose_name='Usuario')
    modulos = models.ManyToManyField(
        Modulo, blank=True, related_name='fijado_por', verbose_name='Accesos fijados')

    class Meta:
        verbose_name = 'Acceso rápido del panel'
        verbose_name_plural = 'Accesos rápidos del panel'
        ordering = ('pk',)

    def __str__(self):
        return 'Accesos de {}'.format(self.usuario)

    def ids(self):
        return list(self.modulos.filter(status=True).values_list('id', flat=True))

def slug_name(self):
    from django.utils.text import slugify
    return slugify(self.name)


Group.add_to_class("slug_name", slug_name)


class SessionUser(NormalModel):
    user = models.ForeignKey(AUTH_USER_MODEL, on_delete=models.CASCADE)
    session = models.OneToOneField("sessions.Session", on_delete=models.CASCADE)
    dispositivo = models.CharField(max_length=1000, blank=True, null=True, verbose_name='Dispositivo')
    ip = models.CharField(max_length=1000, blank=True, null=True, verbose_name='Ip')
    codigounico = models.TextField("Código Único de navegador")
    fecha_conexion = models.DateTimeField(auto_now_add=True)
    areageografica = models.CharField("Área Geográfica", max_length=500, null=True, blank=True)

    @staticmethod
    def nuevo(request):
        from core.funciones import get_client_ip
        from django.contrib.sessions.models import Session
        ucc = SessionUser.objects.get_or_create(session_id=Session.objects.get(session_key=request.session.session_key).pk,
                                                   user_id=request.user.pk, codigounico=request.COOKIES.get('SISTEMA_DEVICE_ID') or 'SINCODIGO')[0]
        ucc.fecha_conexion = datetime.now()
        ucc.ip = get_client_ip(request)
        ucc.save()
        return ucc

    def ultima_vez(self):
        fechaactual = datetime.now()
        tiempo = fechaactual - self.fecha_conexion.astimezone(timezone.get_current_timezone()).replace(tzinfo=None)
        return 'Hace {}'.format(str(tiempo).replace('day', 'dia').split('.')[0])

    def is_not_expired(self):
        from datetime import datetime
        return self.session.expire_date > datetime.now()


class CronLogEjecucion(models.Model):
    proceso = models.TextField(verbose_name='Proceso', blank=True, null=True)
    detalle = models.TextField(verbose_name='Detalle de Ejecución', blank=True, null=True)
    fecha = models.DateField(verbose_name='Fecha', auto_now_add=True)
    hora = models.TimeField(verbose_name='Hora', auto_now_add=True)
    conexito = models.BooleanField(default=True, verbose_name='Con Exito')

    def save(self, force_insert=False, force_update=False, using=None, **kwargs):
        super(CronLogEjecucion, self).save(force_insert, force_update, using)

    def __str__(self):
        return f"{self.fecha} {self.hora} - {self.proceso} - {self.detalle}"

    class Meta:
        verbose_name = 'Log de Ejecución'
        verbose_name_plural = 'Log de Ejecución'
        ordering = ('-fecha', 'pk')






CRON_PERIODICIDAD_CHOICES = [
    ('*/5 * * * *', 'Cada 5 minutos'),
    ('*/10 * * * *', 'Cada 10 minutos'),
    ('*/15 * * * *', 'Cada 15 minutos'),
    ('*/30 * * * *', 'Cada 30 minutos'),
    ('0 * * * *', 'Cada hora'),
    ('0 2 * * *', 'Todos los días 02:00'),
    ('15 3 * * *', 'Todos los días 03:15'),
    ('30 3 * * *', 'Todos los días 03:30'),
    ('0 4 * * 6', 'Sábados 04:00'),
    ('30 3 * * 0', 'Domingos 03:30'),
    ('personalizado', 'Personalizado (expresión cron)'),
]


class TareaCron(ModeloBase):
    """Registro editable de las tareas programadas (crons). Es la fuente de verdad del PANEL:
    permite activar/desactivar y cambiar la periodicidad SIN entrar por SSH.

    Cómo se aplica cada campo:
    - `activo`: cada `cron_jobs/*.py` chequea `cron_activo(clave)` al arrancar y sale sin
      trabajar si está en False. Así se apaga un cron desde la web aunque el crontab lo dispare
      igual (el script hace no-op). Efecto inmediato.
    - `schedule`: la periodicidad deseada. El management command `sync_crontab` (corrido por root)
      reescribe el crontab real desde estas filas, así un cambio de horario en la web se aplica
      en la próxima sincronización. Cambiar el horado NO es inmediato: depende del sync.
    - `ultima_ejecucion`/`ultimo_exito`: heartbeat que escribe el propio script al terminar
      (`heartbeat_cron`). El panel los cruza con `schedule` para marcar «caído» (debió correr y
      no lo hizo) vs «activo» vs «apagado»."""
    clave = models.CharField(max_length=60, unique=True, db_index=True, verbose_name='Clave')
    nombre = models.CharField(max_length=120, verbose_name='Nombre')
    comando = models.CharField(max_length=255, verbose_name='Comando')
    schedule = models.CharField(max_length=60, default='0 4 * * 6', verbose_name='Periodicidad (cron)')
    descripcion = models.TextField(blank=True, default='', verbose_name='Qué hace')
    log = models.CharField(max_length=80, blank=True, default='', verbose_name='Archivo de log')
    icono = models.CharField(max_length=40, blank=True, default='bi-clock', verbose_name='Ícono')
    activo = models.BooleanField(default=True, verbose_name='Activo')
    gestionado_crontab = models.BooleanField(
        default=True, verbose_name='Lo gestiona el crontab',
        help_text='Si está activo, sync_crontab escribe su línea en el crontab real. Apagarlo '
                  'deja el cron fuera del crontab (queda solo como registro/apagado).',
    )
    orden = models.IntegerField(default=0, verbose_name='Orden')
    ultima_ejecucion = models.DateTimeField(null=True, blank=True, verbose_name='Última ejecución')
    ultimo_exito = models.BooleanField(null=True, blank=True, verbose_name='Último resultado OK')
    ultimo_detalle = models.CharField(max_length=300, blank=True, default='', verbose_name='Último detalle')
    ultima_duracion_seg = models.IntegerField(null=True, blank=True, verbose_name='Duración (s)')

    class Meta:
        verbose_name = 'Tarea programada (cron)'
        verbose_name_plural = 'Tareas programadas (cron)'
        ordering = ['orden', 'nombre']

    def __str__(self):
        return f'{self.nombre} ({self.schedule})'


# ---------------------------------------------------------------------------
# Empresa — la unidad de separación multi-tenant del sistema.
# ---------------------------------------------------------------------------

MODO_RESOLUCION_EMPRESA_CHOICES = (
    ('subdominio', 'Subdominio de DOMINIO_GENERAL'),
    ('dominio', 'Dominio propio'),
)


class Empresa(ModeloBase):
    """El tenant: el bróker dueño de sus cotizaciones, emisiones y configuración.

    La separación es por COLUMNA, no por esquema de PostgreSQL: todas las empresas
    comparten base y esquema, y lo que las separa es la FK `empresa` en los modelos
    del negocio más el filtro por defecto del manager. Ver `.ai/agents/backend.md`.

    El dominio con el que se llega a cada empresa se arma sobre `DOMINIO_GENERAL`
    (credenciales.json): con `modo_resolucion='subdominio'` la URL es
    `<subdominio>.<DOMINIO_GENERAL>`; con `'dominio'` se usa `dominio_propio` tal cual.
    Así, cambiar el dominio del sistema no obliga a tocar ninguna fila.
    """

    nombre = models.CharField(max_length=200, verbose_name='Nombre comercial')
    razon_social = models.CharField(max_length=250, blank=True, default='', verbose_name='Razón social')
    documento = models.CharField(
        max_length=20, blank=True, default='', validators=[solo_numeros], verbose_name='RUC',
    )
    siglas = models.CharField(max_length=30, blank=True, default='', verbose_name='Siglas')

    modo_resolucion = models.CharField(
        max_length=12, choices=MODO_RESOLUCION_EMPRESA_CHOICES, default='subdominio',
        verbose_name='Cómo se resuelve el dominio',
    )
    subdominio = models.SlugField(
        max_length=63, blank=True, default='', verbose_name='Subdominio',
        validators=[validar_etiqueta_dns],
        help_text='Solo la etiqueta izquierda. El dominio base sale de DOMINIO_GENERAL. '
                  'Letras minúsculas, números y guiones medios: el guion bajo NO es válido '
                  'en un dominio y dejaría el portal inalcanzable.',
    )
    dominio_propio = models.CharField(
        max_length=255, blank=True, default='', verbose_name='Dominio propio',
        help_text='Host completo cuando el bróker trae su propio dominio. Ej.: cotiza.broker.com',
    )

    ciudad = models.ForeignKey(
        Ciudad, on_delete=models.PROTECT, blank=True, null=True, verbose_name='Ciudad',
    )


    logo = models.FileField(
        upload_to='empresa/logo/', blank=True, null=True, verbose_name='Logo',
        validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'webp']),
                    FileMaxSizeInMbValidator(5)],
        help_text='Se usa sobre fondos claros: cabecera del portal y PDF.',
    )
    logo_blanco = models.FileField(
        upload_to='empresa/logo/', blank=True, null=True, verbose_name='Logo versión blanca',
        validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'webp']),
                    FileMaxSizeInMbValidator(5)],
        help_text='Para los fondos oscuros del portal.',
    )
    color_primario = models.CharField(
        max_length=9, blank=True, default='#1E4263', verbose_name='Color primario',
        help_text='Hex. Tiñe el portal público y los PDF de este bróker. '
                  'Vacío = el azul marino de la plataforma.',
    )
    color_secundario = models.CharField(
        max_length=9, blank=True, default='#E38A2B', verbose_name='Color secundario',
        help_text='Hex. Solo para los llamados a la acción. '
                  'Vacío = el naranja de la plataforma.',
    )
    correo_contacto = models.EmailField(blank=True, default='', verbose_name='Correo de contacto')
    telefono = models.CharField(max_length=30, blank=True, default='', verbose_name='Teléfono')
    direccion = models.CharField(max_length=300, blank=True, default='', verbose_name='Dirección')

    activa = models.BooleanField(default=True, verbose_name='Activa')
    usuario = models.OneToOneField(
        Usuario, on_delete=models.PROTECT, blank=True, null=True,
        related_name='empresa_propia', verbose_name='Usuario dueño de la empresa',
        help_text='El bróker al que pertenece este portal. Los demás usuarios no se '
                  'ligan a una empresa: la empresa sale del dominio por el que entran.',
    )
    es_principal = models.BooleanField(
        default=False, verbose_name='Empresa por defecto',
        help_text='La que atiende cuando el host no coincide con ninguna (desarrollo, IP directa). '
                  'Debe haber exactamente una.',
    )

    class Meta:
        verbose_name = 'Empresa'
        verbose_name_plural = 'Empresas'
        ordering = ['nombre']
        constraints = [
            models.UniqueConstraint(
                fields=['subdominio'], condition=Q(modo_resolucion='subdominio'),
                name='unica_empresa_por_subdominio',
            ),
            models.UniqueConstraint(
                fields=['dominio_propio'], condition=Q(modo_resolucion='dominio'),
                name='unica_empresa_por_dominio_propio',
            ),
        ]

    def __str__(self):
        return self.nombre

    @property
    def host(self):
        """Host con el que se resuelve esta empresa. Se arma en cada lectura: el dominio
        base vive en credenciales.json, no en la fila."""
        if self.modo_resolucion == 'dominio':
            return (self.dominio_propio or '').strip().lower()
        from django.conf import settings
        base = (getattr(settings, 'DOMINIO_GENERAL', '') or '').strip().lower()
        sub = (self.subdominio or '').strip().lower()
        if not sub:
            return base
        return f'{sub}.{base}' if base else sub

    @property
    def url(self):
        from django.conf import settings
        esquema = 'https' if getattr(settings, 'USE_SSL', False) else 'http'
        return f'{esquema}://{self.host}'

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.modo_resolucion == 'subdominio' and not self.subdominio:
            raise ValidationError({'subdominio': 'Requerido cuando la empresa se resuelve por subdominio.'})
        if self.modo_resolucion == 'dominio' and not self.dominio_propio:
            raise ValidationError({'dominio_propio': 'Requerido cuando la empresa trae su dominio.'})
        if self.subdominio:
            # Se valida tambien aca y no solo en el campo: `Empresa.objects.create()`
            # no pasa por los validadores del formulario.
            validar_etiqueta_dns(self.subdominio)


from core.constantes import INTEGRACIONES_API_CHOICES as ASEGURADORAS_API_CHOICES  # noqa: E402


class ConfiguracionCredenciales(ModeloBase):
    """Credencial de API administrable desde la pantalla de Configuración.

    Cada fila sobreescribe UNA clave de `credenciales.json` (mismo nombre, ej.
    `VIDA_BUENA_AM.Token`). Sin fila activa con valor, el sistema sigue usando lo de
    `credenciales.json`: el respaldo vive en `funciones_credenciales_api.get_credencial`.

    `empresa` vacía = credencial GLOBAL. Con empresa, sobreescribe solo para ese
    bróker: hay APIs cuyo token es por bróker porque cada uno tiene su propia cuenta
    con la aseguradora (es el caso de Vida Buena). No confundir con el código de
    agencia, que es otra cosa y vive en `cotizador_am.AseguradoraEmpresaAM`.
    """

    aseguradora = models.CharField(max_length=30, choices=ASEGURADORAS_API_CHOICES,
                                   default='GENERAL', verbose_name='Aseguradora')
    empresa = models.ForeignKey(
        'seguridad.Empresa', on_delete=models.CASCADE, related_name='credenciales_api',
        blank=True, null=True, verbose_name='Empresa',
        help_text='Vacío = credencial global, la usan todos los brókers. Con empresa, '
                  'solo ese bróker: para las APIs donde cada uno tiene su cuenta.',
    )
    clave = models.CharField(max_length=150, verbose_name='Clave',
                             help_text='Mismo nombre que en credenciales.json.')
    valor = models.TextField(blank=True, default='', verbose_name='Valor',
                             help_text='Vacío = seguir usando el valor de credenciales.json.')
    descripcion = models.CharField(max_length=300, blank=True, default='', verbose_name='Descripción')
    es_secreto = models.BooleanField(default=True, verbose_name='Es secreto',
                                     help_text='Los secretos se muestran enmascarados en los listados.')

    todos = models.Manager()
    objects = EmpresaManager()

    class Meta:
        base_manager_name = 'todos'
        verbose_name = 'Credencial de API'
        verbose_name_plural = 'Credenciales de API'
        ordering = ('aseguradora', 'clave')
        constraints = [
            models.UniqueConstraint(
                fields=['empresa', 'clave'], condition=Q(empresa__isnull=False),
                name='unica_credencial_por_empresa',
            ),
            models.UniqueConstraint(
                fields=['clave'], condition=Q(empresa__isnull=True),
                name='unica_credencial_global',
            ),
        ]

    def __str__(self):
        return '{} - {}'.format(self.get_aseguradora_display(), self.clave)

    @property
    def valor_enmascarado(self):
        v = str(self.valor or '')
        if not v:
            return '(sin valor — usa credenciales.json)'
        if not self.es_secreto:
            return v
        if len(v) <= 8:
            return '••••••'
        return v[:4] + '••••••' + v[-4:]


class VisitaEmpresa(models.Model):
    """Una visita al portal público de un bróker.

    Se guarda una fila por sesión, empresa y día: recargar la página no infla el
    número. Sirve para responder "¿este cotizador lo está usando alguien?" antes de
    que existan cotizaciones, que es cuando el dato hace falta.
    """

    empresa = models.ForeignKey(
        Empresa, on_delete=models.CASCADE, verbose_name='Empresa',
        related_name='visitas',
    )
    sesion = models.CharField('Sesión', max_length=64, blank=True, default='')
    ip = models.CharField('IP', max_length=60, blank=True, default='')
    dispositivo = models.CharField('Dispositivo', max_length=300, blank=True, default='')
    fecha = models.DateField('Fecha', auto_now_add=True)

    class Meta:
        verbose_name = 'Visita al portal'
        verbose_name_plural = 'Visitas a los portales'
        indexes = [models.Index(fields=['empresa', 'fecha'])]

    def __str__(self):
        return '{} · {}'.format(self.empresa, self.fecha)
