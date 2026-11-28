# -*- coding: utf-8 -*-
"""Modelos del cotizador de asistencia médica."""
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models

from core.custom_models import ModeloBase
from core.managers_empresa import EmpresaManager


SEXO_CHOICES = (
    ('M', 'Masculino'),
    ('F', 'Femenino'),
)

MODALIDAD_CHOICES = (
    ('MIXTA', 'Mixta'),
    ('CERRADA', 'Cerrada'),
    ('ABIERTA', 'Abierta'),
)

TIPO_COBERTURA_CHOICES = (
    ('ANUAL', 'Anual'),
    ('INCAPACIDAD', 'Por Incapacidad'),
)

MODO_COTIZACION_AM_CHOICES = (
    ('LOCAL', 'Tarifa local'),
    ('API', 'API aseguradora'),
)

# El catalogo vive en core/constantes.py: lo comparten la aseguradora y la credencial.
from core.constantes import CODIGO_API_CHOICES as CODIGO_API_AM_CHOICES  # noqa: E402


class AseguradoraAM(ModeloBase):
    """Catálogo GLOBAL: los planes son los mismos para todas las empresas bróker."""

    nombre = models.CharField('Nombre Aseguradora', max_length=200)
    nombre_producto = models.CharField(
        'Nombre Producto / Línea', max_length=200, blank=True, default='',
        help_text='Ej.: VIDA SANA, VIDA BUENA',
    )
    vigencia_anio = models.PositiveIntegerField('Año de Vigencia', default=2026)
    descripcion = models.TextField('Descripción', blank=True, default='')
    logo = models.ImageField(
        'Logo de la aseguradora', upload_to='cotizador_am/aseguradoras/',
        null=True, blank=True,
        help_text='Logo principal — se muestra en las cards de cotización y en el PDF.',
    )
    logo_blanco = models.ImageField(
        'Logo blanco (sobre fondos oscuros)', upload_to='cotizador_am/aseguradoras/',
        null=True, blank=True,
        help_text='Versión clara del logo para los fondos oscuros del PDF.',
    )
    color_primario = models.CharField(
        'Color primario (hex)', max_length=9, blank=True, default='#1E4263',
        help_text='Ej.: #1E4263 — tiñe los títulos del PDF de la aseguradora.',
    )
    telefono = models.CharField('Teléfono de contacto', max_length=50, blank=True, default='')
    direccion = models.CharField('Dirección', max_length=300, blank=True, default='')
    modo_cotizacion = models.CharField(
        'Modo de cotización', max_length=10, choices=MODO_COTIZACION_AM_CHOICES, default='LOCAL',
        help_text='LOCAL = precio y emisión con tarifa local. API = emisión contra la API de '
                  'la aseguradora (el precio sigue saliendo de la tarifa local).',
    )
    codigo_api = models.CharField(
        'Integración API', max_length=30, choices=CODIGO_API_AM_CHOICES, blank=True, default='',
        help_text='Solo si el modo es API: qué integración usar.',
    )

    @property
    def es_api(self):
        return self.modo_cotizacion == 'API'

    class Meta:
        verbose_name = 'Aseguradora AM'
        verbose_name_plural = 'Aseguradoras AM'
        unique_together = ('nombre', 'vigencia_anio')
        ordering = ('nombre', '-vigencia_anio')

    def __str__(self):
        return f'{self.nombre} {self.vigencia_anio}'


class AseguradoraEmpresaAM(ModeloBase):
    """Qué aseguradoras del catálogo global puede cotizar cada empresa bróker."""

    empresa = models.ForeignKey(
        'seguridad.Empresa', on_delete=models.CASCADE,
        verbose_name='Empresa', related_name='aseguradoras_am',
    )
    aseguradora = models.ForeignKey(
        AseguradoraAM, on_delete=models.CASCADE,
        verbose_name='Aseguradora', related_name='empresas',
    )
    codigo_agencia = models.CharField(
        'Código de agencia', max_length=80, blank=True, default='',
        help_text='Código con el que la aseguradora identifica a esta empresa bróker.',
    )
    habilitada = models.BooleanField('Habilitada para cotizar', default=True)

    todos = models.Manager()
    objects = EmpresaManager()

    class Meta:
        base_manager_name = 'todos'
        verbose_name = 'Aseguradora habilitada por empresa'
        verbose_name_plural = 'Aseguradoras habilitadas por empresa'
        unique_together = ('empresa', 'aseguradora')
        ordering = ('empresa', 'aseguradora')

    def __str__(self):
        return f'{self.empresa} · {self.aseguradora.nombre}'


class PlanAM(ModeloBase):
    aseguradora = models.ForeignKey(
        AseguradoraAM, on_delete=models.CASCADE,
        verbose_name='Aseguradora', related_name='planes',
    )
    codigo = models.CharField(
        'Código', max_length=50,
        help_text='Ej.: PROTECCION_10K, UNICO_10K, PREDILECTO_20K, MAGNO_30K',
    )
    nombre = models.CharField('Nombre Plan', max_length=200)
    monto_cobertura = models.DecimalField(
        'Monto Cobertura', max_digits=12, decimal_places=2, default=0,
        help_text='Suma asegurada anual del plan.',
    )
    nivel_referencia = models.CharField(
        'Nivel de Red', max_length=20, blank=True, default='',
        help_text='Ej.: N-1, N-2, N-3, N-4',
    )
    modalidad = models.CharField(
        'Modalidad', max_length=20, choices=MODALIDAD_CHOICES, default='MIXTA',
    )
    tipo_cobertura = models.CharField(
        'Tipo de Cobertura', max_length=20, choices=TIPO_COBERTURA_CHOICES, default='ANUAL',
    )
    deducible_anual = models.DecimalField(
        'Deducible Anual por Persona', max_digits=12, decimal_places=2, default=0,
    )
    cobertura_geografica = models.CharField(
        'Cobertura', max_length=100, default='Territorio Nacional',
    )
    periodo_reclamos_dias = models.PositiveIntegerField(
        'Período de presentación de reclamos (días)', default=60,
    )
    monto_muerte_accidental = models.DecimalField(
        'Suma asegurada muerte accidental del titular', max_digits=12, decimal_places=2, default=0,
    )
    foto = models.ImageField(
        'Foto / Banner del Plan', upload_to='cotizador_am/planes/', null=True, blank=True,
        help_text='Se muestra como banner en la card del plan al cotizar.',
    )
    plan_id_vidabuena = models.CharField(
        'ID Plan Vida Buena (API)', max_length=50, blank=True, default='',
        help_text='Id que devuelve GET /api/v1/online-issuance/plans. Se envía como '
                  'plan[plan_id] al crear la emisión. Solo aplica si la aseguradora es modo API.',
    )

    class Meta:
        verbose_name = 'Plan AM'
        verbose_name_plural = 'Planes AM'
        unique_together = ('aseguradora', 'codigo')
        ordering = ('aseguradora', 'monto_cobertura')

    def __str__(self):
        return f'{self.aseguradora.nombre} · {self.nombre}'


# Orden de lectura del cuadro de cobertura, el mismo en pantalla y en PDF: primero lo que
# define el plan, después lo que cubre, y al final las reglas (preexistencias,
# prohibiciones a las exclusiones y tiempos de espera).
CATEGORIA_COBERTURA_CHOICES = (
    ('CONDICIONES_GENERALES', 'Condiciones Generales'),
    ('HOSPITALARIA', 'Cobertura Hospitalaria'),
    ('AMBULATORIA', 'Cobertura Ambulatoria'),
    ('PREHOSPITALARIA', 'Cobertura Prehospitalaria'),
    ('MATERNIDAD', 'Cobertura de Maternidad'),
    ('RECIEN_NACIDO', 'Cobertura del Recién Nacido'),
    ('OBLIGATORIAS', 'Coberturas Obligatorias'),
    ('OTRAS', 'Otras Coberturas'),
    ('ADICIONALES', 'Beneficios Adicionales'),
    ('PREEXISTENCIAS', 'Preexistencias Declaradas'),
    ('PROHIBICIONES_EXCLUSIONES', 'Prohibiciones a las Exclusiones'),
    ('CARENCIAS', 'Tiempos de espera (carencias)'),
)


class CoberturaPlanAM(ModeloBase):
    """Cada fila del «cuadro de cobertura» de un plan."""

    plan = models.ForeignKey(
        PlanAM, on_delete=models.CASCADE, verbose_name='Plan', related_name='coberturas',
    )
    categoria = models.CharField('Categoría', max_length=40, choices=CATEGORIA_COBERTURA_CHOICES)
    nombre = models.TextField('Cobertura')
    valor_texto = models.TextField(
        'Valor / Detalle', blank=True, default='',
        help_text='Texto libre, tal como aparece en el cuadro.',
    )
    valor_numerico = models.DecimalField(
        'Valor Numérico (si aplica)', max_digits=12, decimal_places=2, null=True, blank=True,
    )
    orden = models.PositiveIntegerField('Orden', default=0)
    destacada = models.BooleanField(
        'Destacada', default=False,
        help_text='Sale en la tarjeta del plan, en «Lo que cubre», para comparar de un vistazo.',
    )
    etiqueta_corta = models.CharField(
        'Etiqueta corta', max_length=80, blank=True, default='',
        help_text='Nombre breve para la tarjeta, ej.: «Hospitalización en red cerrada».',
    )

    class Meta:
        verbose_name = 'Cobertura Plan AM'
        verbose_name_plural = 'Coberturas Planes AM'
        ordering = ('plan', 'categoria', 'orden', 'pk')

    def __str__(self):
        return f'{self.plan.nombre} · {self.categoria} · {self.nombre[:60]}'


class PlanDentalAM(ModeloBase):
    aseguradora = models.ForeignKey(
        AseguradoraAM, on_delete=models.CASCADE, verbose_name='Aseguradora',
        related_name='planes_dentales', null=True, blank=True,
    )
    codigo = models.CharField('Código', max_length=20, help_text='BASICO o PLUS')
    nombre = models.CharField('Nombre', max_length=100)
    recargo_mensual = models.DecimalField(
        'Recargo mensual sobre el plan básico', max_digits=8, decimal_places=2, default=0,
        validators=[MinValueValidator(Decimal('0'))],
    )

    class Meta:
        verbose_name = 'Plan Dental AM'
        verbose_name_plural = 'Planes Dentales AM'
        unique_together = ('aseguradora', 'codigo')
        ordering = ('aseguradora', 'codigo')

    def __str__(self):
        return f'{self.nombre} (recargo +${self.recargo_mensual})'


class ProcedimientoDentalAM(ModeloBase):
    plan_dental = models.ForeignKey(
        PlanDentalAM, on_delete=models.CASCADE, verbose_name='Plan Dental',
        related_name='procedimientos',
    )
    categoria = models.CharField(
        'Categoría / Servicio', max_length=80, blank=True, default='',
        help_text='Ej.: PREVENCIÓN, CIRUGÍA, ORTODONCIA',
    )
    procedimiento = models.CharField('Procedimiento', max_length=200)
    copago = models.DecimalField('Copago Paciente', max_digits=10, decimal_places=2, default=0)
    orden = models.PositiveIntegerField('Orden', default=0)

    class Meta:
        verbose_name = 'Procedimiento Dental AM'
        verbose_name_plural = 'Procedimientos Dentales AM'
        ordering = ('plan_dental', 'orden', 'pk')

    def __str__(self):
        return f'{self.plan_dental.codigo} · {self.procedimiento}'


class TarifaAM(ModeloBase):
    """Prima mensual por (plan, plan dental, sexo, rango de edad)."""

    plan = models.ForeignKey(
        PlanAM, on_delete=models.CASCADE, verbose_name='Plan', related_name='tarifas',
    )
    plan_dental = models.ForeignKey(
        PlanDentalAM, on_delete=models.CASCADE, verbose_name='Plan Dental',
        related_name='tarifas',
    )
    sexo = models.CharField('Sexo', max_length=1, choices=SEXO_CHOICES)
    edad_min = models.PositiveIntegerField('Edad mínima (incluida)')
    edad_max = models.PositiveIntegerField('Edad máxima (excluida)')
    prima_mensual = models.DecimalField('Prima Mensual', max_digits=10, decimal_places=2, default=0)

    class Meta:
        verbose_name = 'Tarifa AM'
        verbose_name_plural = 'Tarifas AM'
        unique_together = ('plan', 'plan_dental', 'sexo', 'edad_min', 'edad_max')
        ordering = ('plan', 'plan_dental', 'sexo', 'edad_min')

    def __str__(self):
        return (f'{self.plan.codigo} {self.plan_dental.codigo} '
                f'{self.sexo} ({self.edad_min}-{self.edad_max}) ${self.prima_mensual}')

    @property
    def prima_anual(self):
        return (self.prima_mensual or Decimal('0')) * 12


RIESGO_CHOICES = (
    ('bajo', 'Bajo (≤35)'),
    ('medio', 'Medio (36-50)'),
    ('alto', 'Alto (≥51)'),
)

FAMILIA_CHOICES = (
    ('individual', 'Individual (1 miembro)'),
    ('titular_mas_uno', 'Titular + 1'),
    ('familia', 'Familia (3+)'),
)

BUDGET_INTENT_CHOICES = (
    ('economico', 'Económico'),
    ('equilibrio', 'Equilibrio'),
    ('alta_proteccion', 'Alta protección'),
    ('desconocido', 'Desconocido'),
)

NETWORK_PREF_CHOICES = (
    ('red_cerrada_ok', 'Red cerrada OK'),
    ('quiere_red_abierta', 'Quiere red abierta'),
    ('desconocido', 'Desconocido'),
)


class ReglaRecomendacionAM(ModeloBase):
    """Regla del motor de decisión."""

    nombre = models.CharField('Nombre de la regla', max_length=200, unique=True)
    prioridad = models.PositiveIntegerField(
        'Prioridad', default=100,
        help_text='Menor número = se evalúa primero. La primera que matchee gana.',
    )

    riesgo = models.CharField(
        'Riesgo (edad máxima del grupo)', max_length=10, choices=RIESGO_CHOICES,
        blank=True, default='',
    )
    fam = models.CharField(
        'Tipo de familia', max_length=20, choices=FAMILIA_CHOICES, blank=True, default='',
    )
    budget_intent = models.CharField(
        'Intención de presupuesto', max_length=20, choices=BUDGET_INTENT_CHOICES,
        blank=True, default='',
    )
    network_preference = models.CharField(
        'Preferencia de red', max_length=20, choices=NETWORK_PREF_CHOICES,
        blank=True, default='',
    )
    wants_max_protection = models.BooleanField(
        'Pide máxima protección', null=True, blank=True,
        help_text='Vacío = no importa · Sí = solo si pide máxima · No = solo si NO pide máxima.',
    )

    plan = models.ForeignKey(
        PlanAM, on_delete=models.PROTECT, verbose_name='Plan recomendado',
        related_name='reglas_recomendacion',
    )
    razon = models.CharField(
        'Razón (justificación)', max_length=255,
        help_text='Frase que se devuelve junto con el plan.',
    )
    es_default = models.BooleanField(
        '¿Es la regla por defecto?', default=False,
        help_text='Solo una regla debe estar marcada: gana cuando ninguna otra matchea.',
    )

    class Meta:
        verbose_name = 'Regla de Recomendación AM'
        verbose_name_plural = 'Reglas de Recomendación AM'
        ordering = ('prioridad', 'pk')

    def __str__(self):
        return f'#{self.prioridad} {self.nombre} → {self.plan.codigo}'

    def descripcion_condiciones(self):
        partes = []
        if self.riesgo:
            partes.append(f'riesgo={self.riesgo}')
        if self.fam:
            partes.append(f'fam={self.fam}')
        if self.budget_intent:
            partes.append(f'budget={self.budget_intent}')
        if self.network_preference:
            partes.append(f'network={self.network_preference}')
        if self.wants_max_protection is True:
            partes.append('wants_max=True')
        if self.wants_max_protection is False:
            partes.append('wants_max=False')
        return ' · '.join(partes) or '(default — sin condiciones)'


ESTADO_COTIZACION_CHOICES = (
    ('BORRADOR', 'Borrador'),
    ('ENVIADA', 'Enviada'),
    ('APROBADA', 'Aprobada'),
    ('RECHAZADA', 'Rechazada'),
    ('EMITIDA', 'Emitida'),
)

PARENTESCO_CHOICES = (
    ('TITULAR', 'Titular'),
    ('CONYUGE', 'Cónyuge'),
    ('HIJO', 'Hijo/a'),
    ('PADRE', 'Padre'),
    ('MADRE', 'Madre'),
    ('OTRO', 'Otro'),
)

TIPO_GRUPO_CHOICES = (
    ('INDIVIDUAL', 'Individual (solo titular)'),
    ('TITULAR_MAS_UNO', 'Titular + 1'),
    ('FAMILIA', 'Familia'),
)

# Quién eligió el plan. El único canal es el portal: o el cliente eligió en el cotizador,
# o el asesor eligió por él desde «Cotizaciones Pendientes», o el cliente vio los planes y
# quedó en el borrador del paso 2.
ORIGEN_CHOICES = (
    ('web_seleccion', 'Eligió el cliente'),
    ('panel_seleccion', 'Eligió el asesor'),
    ('web_todos', 'Vio planes sin elegir'),
)


TIPO_DOCUMENTO_CLIENTE_CHOICES = (
    ('C', 'Cédula'),
    ('R', 'RUC'),
    ('P', 'Pasaporte'),
)


class Cliente(ModeloBase):
    """Persona que cotiza o emite. NO es un ``Usuario`` del sistema.

    Quien pide una cotización en el portal no entra a la plataforma: no tiene
    login, ni grupo, ni módulos. Antes se lo daba de alta como ``Usuario`` con
    contraseña inutilizable, y eso mezclaba dos cosas distintas —quien opera el
    sistema y quien compra un plan— en la misma tabla.

    Alcance GLOBAL, como el ``mantenimiento.Clientes`` de mgaseguros: la persona
    es una sola, y de qué bróker entró lo registra ``tenant_origen`` (heredado de
    ``ModeloBase``, el equivalente al ``entorno`` de allá). Los listados por
    bróker filtran por ese campo; no hay columna ``empresa`` que duplique la
    misma cédula una vez por portal.
    """

    tipo_documento = models.CharField(
        'Tipo de documento', max_length=1, choices=TIPO_DOCUMENTO_CLIENTE_CHOICES, default='C',
    )
    documento = models.CharField('Cédula/RUC/Pasaporte', max_length=20)
    nombres = models.CharField('Nombres', max_length=200, blank=True, default='')
    apellidos = models.CharField('Apellidos', max_length=200, blank=True, default='')
    email = models.EmailField('Email', max_length=200, blank=True, default='')
    telefono = models.CharField('Teléfono', max_length=30, blank=True, default='')
    fecha_nacimiento = models.DateField('Fecha de nacimiento', null=True, blank=True)
    sexo = models.CharField('Sexo', max_length=1, choices=SEXO_CHOICES, blank=True, default='')
    direccion = models.CharField('Dirección', max_length=300, blank=True, default='')
    ciudad = models.ForeignKey(
        'area_geografica.Ciudad', on_delete=models.PROTECT, null=True, blank=True,
        verbose_name='Ciudad', related_name='+',
    )
    sector = models.CharField('Sector', max_length=100, blank=True, default='')

    class Meta:
        verbose_name = 'Cliente'
        verbose_name_plural = 'Clientes'
        ordering = ('apellidos', 'nombres', 'pk')
        constraints = [
            models.UniqueConstraint(
                fields=['documento'],
                condition=models.Q(status=True),
                name='cotizador_am_cliente_documento_unico',
            ),
        ]

    def __str__(self):
        return '{} · {}'.format(self.documento, self.nombre_completo).strip(' ·')

    @property
    def nombre_completo(self):
        return '{} {}'.format(self.nombres, self.apellidos).strip()

    def get_full_name(self):
        return self.nombre_completo


class CotizacionAM(ModeloBase):
    """Una cotización = un grupo cotizado en una sesión."""

    empresa = models.ForeignKey(
        'seguridad.Empresa', on_delete=models.PROTECT,
        verbose_name='Empresa', related_name='cotizaciones_am',
    )
    cliente = models.ForeignKey(
        Cliente, on_delete=models.PROTECT,
        verbose_name='Cliente Titular', related_name='cotizaciones_am',
        null=True, blank=True,
    )
    asesor = models.ForeignKey(
        'autenticacion.Usuario', on_delete=models.PROTECT,
        verbose_name='Asesor', related_name='+', null=True, blank=True,
    )
    numero_cotizacion = models.CharField('Número Cotización', max_length=50, blank=True, default='')
    fecha_cotizacion = models.DateField('Fecha Cotización', auto_now_add=True)
    tipo_grupo = models.CharField(
        'Tipo de grupo', max_length=20, choices=TIPO_GRUPO_CHOICES, default='INDIVIDUAL',
    )
    estado = models.CharField(
        'Estado', max_length=20, choices=ESTADO_COTIZACION_CHOICES, default='BORRADOR',
    )
    observaciones = models.TextField('Observaciones', blank=True, default='')
    origen = models.CharField(
        'Origen', max_length=30, choices=ORIGEN_CHOICES, blank=True, default='',
        help_text='Cómo se construyó la lista de planes (auditoría).',
    )
    regla_aplicada = models.ForeignKey(
        ReglaRecomendacionAM, on_delete=models.SET_NULL,
        verbose_name='Regla aplicada', related_name='cotizaciones_generadas',
        null=True, blank=True,
        help_text='Regla del motor que recomendó el plan. Vacío si fue selección directa '
                  'o modo «todos».',
    )
    razon_recomendacion = models.CharField(
        'Razón de la recomendación', max_length=255, blank=True, default='',
    )

    todos = models.Manager()
    objects = EmpresaManager()

    class Meta:
        base_manager_name = 'todos'
        verbose_name = 'Cotización AM'
        verbose_name_plural = 'Cotizaciones AM'
        ordering = ('-pk',)

    def __str__(self):
        return f'Cot.AM #{self.pk} · {self.numero_cotizacion or "—"} · {self.tipo_grupo}'

    @property
    def es_grupo(self):
        return self.tipo_grupo in ('TITULAR_MAS_UNO', 'FAMILIA')

    @property
    def titular(self):
        return self.asegurados.filter(parentesco='TITULAR').first()

    @property
    def total_mensual_seleccionado(self):
        """Suma de primas mensuales de los planes marcados como elegidos."""
        agg = self.planes_cotizados.filter(seleccionado=True, status=True).aggregate(
            s=models.Sum('prima_mensual'),
        )
        return agg['s'] or Decimal('0')

    @property
    def total_mensual_min(self):
        """El «desde»: el total más barato que el grupo contrata con UN solo producto.

        Antes sumaba la prima más barata de cada miembro aunque fueran planes distintos,
        y ese monto no lo podía contratar nadie.
        """
        from .funciones_presentacion import desde_mensual
        return desde_mensual(self)

    def _cp_elegido_de(self, asegurado):
        return next(
            (cp for cp in asegurado.planes_cotizados.all() if cp.seleccionado and cp.status),
            None,
        )

    def plan_grupo_comun(self):
        """`CotizacionPlanAM` representativo si TODO el grupo eligió el mismo producto."""
        asegurados = list(self.asegurados.all())
        if not asegurados:
            return None
        representativos = []
        for a in asegurados:
            elegido = self._cp_elegido_de(a)
            if elegido is None:
                return None
            representativos.append(elegido)
        base = representativos[0]
        mismos = all(
            r.plan_id == base.plan_id and r.plan_dental_id == base.plan_dental_id
            for r in representativos
        )
        return base if mismos else None

    def personas_plan_grupo(self):
        """Personas cubiertas por el producto del grupo, el titular primero."""
        if self.plan_grupo_comun() is None:
            return []
        from .funciones_presentacion import miembros_ordenados
        filas = []
        for a in miembros_ordenados(self):
            elegido = self._cp_elegido_de(a)
            if elegido is None:
                continue
            filas.append({
                'asegurado': a,
                'plan_cotizado': elegido,
                'es_titular': a.parentesco == 'TITULAR',
                'etiqueta': a.etiqueta,
                'nombre_real': a.nombre_real,
                'prima_mensual': elegido.prima_mensual,
            })
        return filas

    def cp_titular_seleccionado(self):
        """Plan elegido por el titular — punto de lanzamiento de la emisión familiar."""
        tit = self.titular
        return self._cp_elegido_de(tit) if tit else None

    def emision_vigente(self):
        """Última emisión sin error de esta cotización, o None."""
        return (self.emisiones.filter(con_error=False)
                .select_related('aseguradora', 'plan', 'plan_cotizado')
                .order_by('-pk').first())


class AseguradoCotizacionAM(ModeloBase):
    """Miembro del grupo: titular o acompañante."""

    cotizacion = models.ForeignKey(
        CotizacionAM, on_delete=models.CASCADE, verbose_name='Cotización',
        related_name='asegurados',
    )
    parentesco = models.CharField(
        'Parentesco', max_length=20, choices=PARENTESCO_CHOICES, default='TITULAR',
    )
    indice_miembro = models.PositiveIntegerField(
        'Índice del miembro', default=1,
        help_text='Orden estable dentro del grupo (1 = titular).',
    )
    nombres = models.CharField('Nombres', max_length=200)
    apellidos = models.CharField('Apellidos', max_length=200, blank=True, default='')
    cedula = models.CharField('Cédula', max_length=20, blank=True, default='')
    fecha_nacimiento = models.DateField('Fecha de Nacimiento')
    sexo = models.CharField('Sexo', max_length=1, choices=SEXO_CHOICES)
    edad_calculada = models.PositiveIntegerField('Edad al cotizar', default=0)

    class Meta:
        verbose_name = 'Asegurado en Cotización AM'
        verbose_name_plural = 'Asegurados en Cotizaciones AM'
        ordering = ('cotizacion', 'indice_miembro', 'pk')

    def __str__(self):
        return f'{self.parentesco} · {self.nombres} {self.apellidos}'.strip(' ·')

    @property
    def es_titular(self):
        return self.parentesco == 'TITULAR'

    @property
    def relationship_api(self):
        """Parentesco local → código de la API Vida Buena (`dependents[].relationship`)."""
        return {
            'CONYUGE': 'SP',
            'HIJO': 'S',
            'PADRE': 'F',
            'MADRE': 'F',
            'OTRO': 'T',
        }.get(self.parentesco, 'T')

    @property
    def plan_seleccionado(self):
        return self.planes_cotizados.filter(seleccionado=True).first()


class CotizacionPlanAM(ModeloBase):
    """Cada opción de plan presentada a un miembro del grupo."""

    cotizacion = models.ForeignKey(
        CotizacionAM, on_delete=models.CASCADE, verbose_name='Cotización',
        related_name='planes_cotizados',
    )
    asegurado = models.ForeignKey(
        AseguradoCotizacionAM, on_delete=models.CASCADE, verbose_name='Miembro',
        related_name='planes_cotizados',
    )
    aseguradora = models.ForeignKey(
        AseguradoraAM, on_delete=models.PROTECT, verbose_name='Aseguradora',
        related_name='planes_cotizados',
    )
    plan = models.ForeignKey(
        PlanAM, on_delete=models.PROTECT, verbose_name='Plan', related_name='+',
    )
    plan_dental = models.ForeignKey(
        PlanDentalAM, on_delete=models.PROTECT, verbose_name='Plan Dental', related_name='+',
    )
    tarifa = models.ForeignKey(
        TarifaAM, on_delete=models.PROTECT, verbose_name='Tarifa Aplicada',
        related_name='+', null=True, blank=True,
    )
    prima_mensual = models.DecimalField('Prima Mensual', max_digits=10, decimal_places=2, default=0)
    prima_anual = models.DecimalField('Prima Anual', max_digits=12, decimal_places=2, default=0)
    seleccionado = models.BooleanField(
        'Plan elegido por el cliente', default=False,
        help_text='En modo «todos» arranca en No hasta que el cliente decida.',
    )
    fecha_seleccion = models.DateTimeField('Fecha de selección', null=True, blank=True)

    class Meta:
        verbose_name = 'Plan cotizado AM'
        verbose_name_plural = 'Planes cotizados AM'
        unique_together = ('asegurado', 'plan', 'plan_dental')
        ordering = ('asegurado', 'prima_mensual', 'pk')

    def __str__(self):
        marca = ' ★' if self.seleccionado else ''
        return (f'{self.asegurado.parentesco} · {self.plan.codigo} · '
                f'${self.prima_mensual}/mes{marca}')


ESTADO_EMISION_AM_CHOICES = (
    ('PENDIENTE', 'Pendiente de envío'),
    ('CREADA', 'Creada en aseguradora'),
    ('ERROR', 'Error'),
    ('ANULADA', 'Anulada'),
)


class EmisionAM(ModeloBase):
    """Emisión en línea de un plan contra la API de la aseguradora."""

    empresa = models.ForeignKey(
        'seguridad.Empresa', on_delete=models.PROTECT,
        verbose_name='Empresa', related_name='emisiones_am',
    )
    cotizacion = models.ForeignKey(
        CotizacionAM, on_delete=models.SET_NULL, null=True, blank=True,
        verbose_name='Cotización', related_name='emisiones',
    )
    cliente = models.ForeignKey(
        Cliente, on_delete=models.PROTECT, null=True, blank=True,
        verbose_name='Cliente', related_name='emisiones_am',
    )
    asegurado = models.ForeignKey(
        AseguradoCotizacionAM, on_delete=models.SET_NULL, null=True, blank=True,
        verbose_name='Titular emitido', related_name='+',
    )
    plan_cotizado = models.ForeignKey(
        CotizacionPlanAM, on_delete=models.SET_NULL, null=True, blank=True,
        verbose_name='Plan cotizado elegido', related_name='+',
    )
    aseguradora = models.ForeignKey(
        AseguradoraAM, on_delete=models.PROTECT, verbose_name='Aseguradora',
        related_name='emisiones_am',
    )
    plan = models.ForeignKey(
        PlanAM, on_delete=models.SET_NULL, null=True, blank=True,
        verbose_name='Plan', related_name='+',
    )
    plan_id_vidabuena = models.CharField('ID Plan API (snapshot)', max_length=50, blank=True, default='')

    contratante_identificacion = models.CharField('Identificación contratante', max_length=20, blank=True, default='')
    contratante_nombre = models.CharField('Nombre contratante', max_length=300, blank=True, default='')
    contratante_email = models.CharField('Email contratante', max_length=200, blank=True, default='')
    contratante_telefono = models.CharField('Teléfono contratante', max_length=50, blank=True, default='')

    payment_type = models.CharField('Tipo de pago', max_length=20, blank=True, default='')
    payment_method = models.CharField('Método de pago', max_length=30, blank=True, default='')
    payment_period = models.CharField('Período de pago', max_length=20, blank=True, default='')
    bank_financial = models.CharField('Entidad financiera (id API)', max_length=20, blank=True, default='')

    estado = models.CharField(
        'Estado', max_length=20, choices=ESTADO_EMISION_AM_CHOICES, default='PENDIENTE',
    )

    issuance_id = models.CharField('issuance_id', max_length=50, blank=True, default='')
    quote_id = models.CharField('quote_id', max_length=50, blank=True, default='')
    policy_id = models.CharField('policy_id', max_length=50, blank=True, default='')
    policy_number = models.CharField('Nº Póliza', max_length=80, blank=True, default='')
    status_api = models.CharField('status (API)', max_length=80, blank=True, default='')
    payment_link = models.TextField('Link de pago', blank=True, default='')

    request_payload = models.TextField('Payload enviado (JSON)', blank=True, default='')
    respuesta_cruda = models.TextField('Respuesta cruda de la API', blank=True, default='')
    con_error = models.BooleanField('¿Con error?', default=False)
    mensaje_error = models.TextField('Mensaje de error', blank=True, default='')
    observaciones = models.TextField('Observaciones', blank=True, default='')

    todos = models.Manager()
    objects = EmpresaManager()

    class Meta:
        base_manager_name = 'todos'
        verbose_name = 'Emisión AM'
        verbose_name_plural = 'Emisiones AM'
        ordering = ('-pk',)

    def __str__(self):
        return f'Emisión AM #{self.pk} · {self.policy_number or self.estado} · {self.contratante_identificacion}'


class EmisionApiRequestAM(ModeloBase):
    """Cada llamada HTTP cruda a la API de emisión (request ↔ response)."""

    empresa = models.ForeignKey(
        'seguridad.Empresa', on_delete=models.SET_NULL, related_name='trazas_api_am',
        blank=True, null=True, verbose_name='Empresa',
    )
    emision = models.ForeignKey(
        EmisionAM, on_delete=models.SET_NULL, null=True, blank=True,
        verbose_name='Emisión', related_name='trazas',
    )
    cotizacion_am_id = models.PositiveIntegerField(
        'Cotización AM (id)', null=True, blank=True,
        help_text='Enlace suelto a CotizacionAM para poder filtrar por cotización.',
    )
    nombre_api = models.CharField('API', max_length=100, blank=True, default='VIDA BUENA')
    accion = models.CharField('Acción', max_length=255, blank=True, default='')
    url = models.TextField('URL', blank=True, default='')
    datos = models.TextField('Datos enviados', blank=True, null=True, default='')
    respuesta = models.TextField('Respuesta', blank=True, null=True, default='')
    con_error = models.BooleanField('¿Con error?', default=False)

    todos = models.Manager()
    objects = EmpresaManager()

    class Meta:
        base_manager_name = 'todos'
        verbose_name = 'Traza API Emisión AM'
        verbose_name_plural = 'Trazas API Emisión AM'
        ordering = ('-pk',)

    def __str__(self):
        return f'{self.nombre_api} · {self.accion[:60]} · {"ERROR" if self.con_error else "OK"}'
