"""ModelForms del cotizador AM (catálogo y operacional).

Mismo patrón que `aig/forms.py` / `latina/forms.py`: heredan de
`ModeloBaseFormularios`, excluyen los campos de auditoría, ajustan widgets
y los renderiza el template `cotizador_am/admin/form.html`.
"""
from decimal import Decimal

from django import forms
from django.utils.safestring import mark_safe

from core.formularios import ModeloBaseFormularios
from cotizador_am.models import (
    AseguradoraAM, CATEGORIA_COBERTURA_CHOICES, Cliente, CoberturaPlanAM,
    CotizacionAM, PlanAM, PlanDentalAM,
    ProcedimientoDentalAM, ReglaRecomendacionAM, TarifaAM,
)


_AUDIT_EXCLUDE = (
    'fecha_registro', 'hora_registro', 'fecha_modificacion',
    'usuario_creacion', 'usuario_modificacion',
    # status se mantiene visible en el form como Switchery (activo/inactivo)
)


def _personalizar_status(form):
    """Etiqueta amigable + default True para el flag status (activo/inactivo)."""
    if 'status' in form.fields:
        form.fields['status'].label = 'Activo'
        if not form.editando:
            form.fields['status'].initial = True


def _aplicar_widgets(form, ver=False):
    """Helpers visuales aplicando la convención del proyecto:
       - BooleanField → Switchery
       - ImageField / FileField → Dropify
       - FK / ChoiceField → select2-simple
       - Resto → form-control
    """
    for k in form.fields:
        field = form.fields[k]

        if isinstance(field, forms.BooleanField):
            field.widget.attrs['class'] = 'js-switch'
            field.widget.attrs['data-render'] = 'switchery'
            field.widget.attrs['data-theme'] = 'default'
            field.widget.attrs['col'] = '6'

        elif isinstance(field, (forms.ImageField, forms.FileField)):
            field.widget.attrs['class'] = 'dropify'
            field.widget.attrs['col'] = '12'
            if isinstance(field, forms.ImageField):
                field.widget.attrs['accept'] = 'image/*'
            # Dropify muestra la imagen que YA tiene el registro leyendo
            # `data-default-file`. Sin este atributo el recuadro abria vacio al editar,
            # y parecia que el plan o la aseguradora no tenian foto cargada.
            archivo = getattr(getattr(form, 'instance', None), k, None)
            try:
                if archivo:
                    field.widget.attrs['data-default-file'] = archivo.url
            except Exception:
                pass
            field.widget.attrs.setdefault(
                'data-allowed-file-extensions', 'jpg jpeg png webp svg')

        elif isinstance(field, (forms.ModelChoiceField, forms.TypedChoiceField, forms.ChoiceField)):
            field.widget.attrs['class'] = 'form-control select2-simple'
            field.widget.attrs['col'] = '6'

        else:
            field.widget.attrs['class'] = 'form-control'
            field.widget.attrs['col'] = '6'

        # Asterisco rojo en obligatorios
        if field.required:
            field.label = mark_safe(
                str(field.label) + '<span style="color:red;margin-left:2px;"><strong>*</strong></span>'
            )

        if ver:
            field.widget.attrs['disabled'] = 'disabled'


# ─────────────────────────────────────────────────────────────────────────────
# 1. AseguradoraAM
# ─────────────────────────────────────────────────────────────────────────────
class AseguradoraAMForm(ModeloBaseFormularios):
    class Meta:
        model = AseguradoraAM
        exclude = _AUDIT_EXCLUDE

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver', False)
        self.editando = 'instance' in kwargs
        self.request = kwargs.pop('request', None)
        super().__init__(*args, **kwargs)
        _aplicar_widgets(self, ver)
        _personalizar_status(self)
        if 'descripcion' in self.fields:
            self.fields['descripcion'].widget.attrs['rows'] = '2'
            self.fields['descripcion'].widget.attrs['col'] = '12'


# ─────────────────────────────────────────────────────────────────────────────
# 2. PlanAM (con foto)
# ─────────────────────────────────────────────────────────────────────────────
class PlanAMForm(ModeloBaseFormularios):
    class Meta:
        model = PlanAM
        exclude = _AUDIT_EXCLUDE + ('aseguradora',)  # aseguradora se setea desde el view (pk_padre)

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver', False)
        self.editando = 'instance' in kwargs
        self.request = kwargs.pop('request', None)
        super().__init__(*args, **kwargs)
        _aplicar_widgets(self, ver)
        _personalizar_status(self)
        if 'cobertura_geografica' in self.fields:
            self.fields['cobertura_geografica'].widget.attrs['col'] = '12'
        # Código API (plan_id_vidabuena) → desplegable poblado EN VIVO desde la
        # API de planes (Select2 AJAX inicializado en el template del catálogo).
        # Se preserva el valor actual como opción inicial para que quede elegido
        # al editar. Es CharField, así que acepta cualquier id que envíe la API.
        if 'plan_id_vidabuena' in self.fields:
            actual = (self.initial.get('plan_id_vidabuena')
                      or getattr(getattr(self, 'instance', None), 'plan_id_vidabuena', '') or '')
            choices = [('', '— Sin mapear —')]
            if actual:
                choices.append((actual, actual))
            self.fields['plan_id_vidabuena'].required = False
            self.fields['plan_id_vidabuena'].widget = forms.Select(
                choices=choices,
                attrs={'class': 'form-control plan-api-select', 'col': '6', 'data-actual': actual},
            )


# ─────────────────────────────────────────────────────────────────────────────
# 3. CoberturaPlanAM
# ─────────────────────────────────────────────────────────────────────────────
class CoberturaPlanAMForm(ModeloBaseFormularios):
    # Campo auxiliar (no-modelo) para registrar una categoría que todavía no
    # existe. Mismo patrón que `nuevo_dental_*` en TarifaAM: el select se
    # mantiene tal cual y esto sólo agrega la opción de crear una nueva.
    nueva_categoria = forms.CharField(
        label='➕ Categoría nueva (opcional)', required=False, max_length=40,
        widget=forms.TextInput(attrs={'class': 'form-control', 'col': '6',
                                       'placeholder': 'Ej.: Cobertura Internacional'}),
    )

    class Meta:
        model = CoberturaPlanAM
        exclude = _AUDIT_EXCLUDE + ('plan',)

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver', False)
        self.editando = 'instance' in kwargs
        self.request = kwargs.pop('request', None)
        super().__init__(*args, **kwargs)
        _aplicar_widgets(self, ver)
        _personalizar_status(self)

        # Categoría: SELECT (el de siempre) con las categorías fijas más las
        # que ya se hayan creado. Para agregar una nueva se usa el campo
        # auxiliar `nueva_categoria`, no se reemplaza el select.
        if 'categoria' in self.fields:
            fijas = list(CATEGORIA_COBERTURA_CHOICES)
            claves_fijas = {k for k, _ in fijas}
            usadas = (CoberturaPlanAM.objects
                      .exclude(categoria='')
                      .exclude(categoria__in=claves_fijas)
                      .order_by('categoria')
                      .values_list('categoria', flat=True)
                      .distinct())
            opciones = fijas + [(v, v) for v in usadas]
            valor_actual = self.initial.get('categoria') or getattr(self.instance, 'categoria', '')
            attrs = {'class': 'form-control select2-simple', 'col': '6'}
            if ver:
                attrs['disabled'] = 'disabled'
            self.fields['categoria'] = forms.ChoiceField(
                label='Categoría',
                # No obligatorio a nivel campo: puede venir de `nueva_categoria`.
                # La validación real está en clean().
                required=False,
                initial=valor_actual,
                choices=[('', '---------')] + opciones,
                widget=forms.Select(attrs=attrs),
                help_text='Elegí una de la lista, o dejala vacía y escribí una nueva al lado.',
            )
            self.fields['categoria'].label = mark_safe(
                'Categoría<span style="color:red;margin-left:2px;"><strong>*</strong></span>'
            )
            if ver:
                self.fields['nueva_categoria'].widget.attrs['disabled'] = 'disabled'

        if 'nombre' in self.fields:
            self.fields['nombre'].widget = forms.Textarea(attrs={'rows': '2', 'class': 'form-control', 'col': '12'})
            self.fields['nombre'].label = mark_safe(
                'Cobertura<span style="color:red;margin-left:2px;"><strong>*</strong></span>'
            )
        if 'valor_texto' in self.fields:
            self.fields['valor_texto'].widget.attrs['col'] = '12'
            self.fields['valor_texto'].widget.attrs['placeholder'] = 'Ej.: Hasta el monto máximo contratado'
        if 'etiqueta_corta' in self.fields:
            self.fields['etiqueta_corta'].widget.attrs['placeholder'] = 'Ej.: Hospitalización en red cerrada'

        # El campo auxiliar va pegado al select, no al final del formulario.
        self.fields['nueva_categoria'].widget.attrs['col'] = '6'
        self.order_fields(['categoria', 'nueva_categoria'])

    def clean(self):
        """Si se escribió una categoría nueva, esa gana sobre el select.

        Se deja en `cleaned_data['categoria']` para que `_post_clean` la lleve
        a la instancia (la vista guarda con commit=False, igual que TarifaAM).
        """
        cleaned = super().clean()
        categoria = (cleaned.get('categoria') or '').strip()
        nueva = (cleaned.get('nueva_categoria') or '').strip()
        if nueva:
            cleaned['categoria'] = nueva
        elif not categoria and not ('categoria' in self.errors or 'nueva_categoria' in self.errors):
            # Sólo si no hay ya un error propio en esos campos, para no
            # duplicar mensajes cuando el valor enviado fue inválido.
            self.add_error(
                'categoria',
                'Elegí una categoría de la lista o escribí una nueva.',
            )
        return cleaned

    def _get_validation_exclusions(self):
        """Saca `categoria` de la validación del modelo.

        El modelo declara `choices`, así que una categoría nueva sería
        rechazada por `full_clean()` aunque el form la acepte. El valor ya
        quedó validado en `clean()`: o sale del select, o es la que escribió
        el usuario (limitada a 40 caracteres por `nueva_categoria`).
        """
        exclude = super()._get_validation_exclusions()
        # Django 2.2 devolvía una lista y acá se hacía `.append`; desde 4.0 es un set,
        # así que la pantalla de coberturas moría con AttributeError al guardar.
        if isinstance(exclude, set):
            exclude.add('categoria')
        elif 'categoria' not in exclude:
            exclude.append('categoria')
        return exclude


# ─────────────────────────────────────────────────────────────────────────────
# 4. TarifaAM
# ─────────────────────────────────────────────────────────────────────────────
class TarifaAMForm(ModeloBaseFormularios):
    # Campos auxiliares (no-modelo) para crear un plan dental nuevo desde la
    # misma tarifa. Si se llena `nuevo_dental_codigo`, se crea/reutiliza el
    # PlanDentalAM de la aseguradora del plan y se asigna a la tarifa.
    nuevo_dental_codigo = forms.CharField(
        label='➕ Nuevo dental · Código', required=False, max_length=20,
        widget=forms.TextInput(attrs={'class': 'form-control', 'col': '4',
                                       'placeholder': 'Ej.: PLUS'}),
    )
    nuevo_dental_nombre = forms.CharField(
        label='➕ Nuevo dental · Nombre', required=False, max_length=100,
        widget=forms.TextInput(attrs={'class': 'form-control', 'col': '5',
                                       'placeholder': 'Ej.: Dental Plus'}),
    )
    nuevo_dental_recargo = forms.DecimalField(
        label='➕ Nuevo dental · Recargo mensual', required=False, min_value=0,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'col': '3',
                                         'step': '0.01', 'placeholder': '0.00'}),
    )

    class Meta:
        model = TarifaAM
        exclude = _AUDIT_EXCLUDE + ('plan',)

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver', False)
        self.editando = 'instance' in kwargs
        self.request = kwargs.pop('request', None)
        self.plan = kwargs.pop('plan', None)
        super().__init__(*args, **kwargs)
        if self.plan:
            self.fields['plan_dental'].queryset = PlanDentalAM.objects.filter(
                aseguradora=self.plan.aseguradora, status=True,
            ).order_by('codigo')
        # plan_dental deja de ser obligatorio: puede venir de los campos nuevos
        self.fields['plan_dental'].required = False
        _aplicar_widgets(self, ver)
        _personalizar_status(self)
        for k in ('edad_min', 'edad_max'):
            if k in self.fields:
                self.fields[k].widget.attrs['col'] = '6'
        # Re-fijar el ancho de los auxiliares (los pisa _aplicar_widgets a col 6)
        for k, col in (('nuevo_dental_codigo', '4'), ('nuevo_dental_nombre', '5'),
                       ('nuevo_dental_recargo', '3')):
            if k in self.fields:
                self.fields[k].widget.attrs['col'] = col
        self.fields['plan_dental'].help_text = (
            'Elegí uno existente, o dejalo vacío y completá el bloque de abajo '
            'para crear un plan dental nuevo.'
        )

    def clean(self):
        """Valida y, si se pidió un dental nuevo, lo crea/reutiliza y lo deja en
        `cleaned_data['plan_dental']` para que la vista (que usa commit=False)
        lo tome vía construct_instance. Todo el POST corre en transaction.atomic,
        así que si la validación falla luego, el get_or_create se revierte.
        """
        cleaned = super().clean()
        plan_dental = cleaned.get('plan_dental')
        nuevo_codigo = (cleaned.get('nuevo_dental_codigo') or '').strip()
        nuevo_nombre = (cleaned.get('nuevo_dental_nombre') or '').strip()

        if not plan_dental and not nuevo_codigo:
            self.add_error(
                'plan_dental',
                'Seleccioná un plan dental o completá el código para crear uno nuevo.',
            )
            return cleaned
        if nuevo_codigo and not nuevo_nombre:
            self.add_error('nuevo_dental_nombre', 'Ingresá el nombre del plan dental nuevo.')
            return cleaned

        if nuevo_codigo and self.plan:
            recargo = cleaned.get('nuevo_dental_recargo')
            if recargo in (None, ''):
                recargo = Decimal('0')
            dental, creado = PlanDentalAM.objects.get_or_create(
                aseguradora=self.plan.aseguradora,
                codigo=nuevo_codigo,
                defaults={'nombre': nuevo_nombre or nuevo_codigo, 'recargo_mensual': recargo},
            )
            if not creado:
                # Ya existía: reactivar y actualizar con lo ingresado
                dental.nombre = nuevo_nombre or dental.nombre
                dental.recargo_mensual = recargo
                if hasattr(dental, 'status'):
                    dental.status = True
                dental.save()
            cleaned['plan_dental'] = dental
        return cleaned


# ─────────────────────────────────────────────────────────────────────────────
# 5. PlanDentalAM
# ─────────────────────────────────────────────────────────────────────────────
class PlanDentalAMForm(ModeloBaseFormularios):
    class Meta:
        model = PlanDentalAM
        exclude = _AUDIT_EXCLUDE + ('aseguradora',)

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver', False)
        self.editando = 'instance' in kwargs
        self.request = kwargs.pop('request', None)
        super().__init__(*args, **kwargs)
        _aplicar_widgets(self, ver)
        _personalizar_status(self)


# ─────────────────────────────────────────────────────────────────────────────
# 6. ProcedimientoDentalAM
# ─────────────────────────────────────────────────────────────────────────────
class ProcedimientoDentalAMForm(ModeloBaseFormularios):
    class Meta:
        model = ProcedimientoDentalAM
        exclude = _AUDIT_EXCLUDE + ('plan_dental',)

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver', False)
        self.editando = 'instance' in kwargs
        self.request = kwargs.pop('request', None)
        super().__init__(*args, **kwargs)
        _aplicar_widgets(self, ver)
        _personalizar_status(self)
        if 'procedimiento' in self.fields:
            self.fields['procedimiento'].widget.attrs['col'] = '12'


# ─────────────────────────────────────────────────────────────────────────────
# 7. ReglaRecomendacionAM (decision engine configurable)
# ─────────────────────────────────────────────────────────────────────────────
class ReglaRecomendacionAMForm(ModeloBaseFormularios):
    class Meta:
        model = ReglaRecomendacionAM
        exclude = _AUDIT_EXCLUDE

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver', False)
        self.editando = 'instance' in kwargs
        self.request = kwargs.pop('request', None)
        # `aseguradora` opcional — si llega, filtra los planes a esa aseguradora
        aseguradora = kwargs.pop('aseguradora', None)
        super().__init__(*args, **kwargs)
        _aplicar_widgets(self, ver)
        _personalizar_status(self)

        # Solo planes activos como FK — filtrar por aseguradora si vino del contexto
        if 'plan' in self.fields:
            qs = PlanAM.objects.filter(
                status=True, aseguradora__status=True,
            ).select_related('aseguradora')
            if aseguradora:
                qs = qs.filter(aseguradora=aseguradora)
            self.fields['plan'].queryset = qs.order_by('aseguradora__nombre', 'codigo')

        # NullBooleanField (wants_max_protection) → select2 en lugar de switchery
        # (no se puede mapear True/False/None a un toggle binario)
        if 'wants_max_protection' in self.fields:
            f = self.fields['wants_max_protection']
            f.widget = forms.Select(choices=[
                ('unknown', '— No importa —'),
                ('true',    'Sí (solo si pide máxima protección)'),
                ('false',   'No (solo si NO pide máxima)'),
            ])
            f.widget.attrs.update({'class': 'form-control select2-simple', 'col': '6'})

        # razon en ancho completo
        if 'razon' in self.fields:
            self.fields['razon'].widget.attrs['col'] = '12'

        # Help texts amigables
        ayudas = {
            'prioridad': 'Menor número se evalúa primero. Sugerencia: usa 10, 20, 30… para dejar huecos.',
            'riesgo': 'Vacío = no importa. Se calcula desde la edad máxima del grupo.',
            'fam': 'Vacío = no importa. Se calcula desde la cantidad de miembros.',
            'budget_intent': 'Vacío = no importa. Acepta sinónimos al normalizar (equilibrado→equilibrio).',
            'network_preference': 'Vacío = no importa.',
            'wants_max_protection': '"No importa" = la regla no chequea este flag. Sí/No = solo aplica si coincide exactamente.',
            'es_default': 'Marcar SOLO una regla. Gana cuando ninguna otra matchee.',
        }
        for k, txt in ayudas.items():
            if k in self.fields:
                self.fields[k].help_text = txt


# ─────────────────────────────────────────────────────────────────────────────
# Mapeo recurso → (Modelo, Form, padre_field)  — usado por catalogo_view
# ─────────────────────────────────────────────────────────────────────────────
class ClienteForm(ModeloBaseFormularios):
    """Alta y edición del cliente desde el mantenimiento.

    `tenant_origen` no se edita: lo sella `ModeloBase` con la empresa del request
    la primera vez, y reescribirlo a mano falsearía de dónde vino la persona.
    """

    class Meta:
        model = Cliente
        exclude = _AUDIT_EXCLUDE

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver', False)
        self.editando = 'instance' in kwargs
        self.request = kwargs.pop('request', None)
        super().__init__(*args, **kwargs)
        _aplicar_widgets(self, ver)
        _personalizar_status(self)
        self.fields['documento'].widget.attrs['col'] = '6'
        self.fields['tipo_documento'].widget.attrs['col'] = '6'
        for campo in ('nombres', 'apellidos', 'email', 'telefono',
                      'fecha_nacimiento', 'sexo', 'ciudad'):
            self.fields[campo].widget.attrs['col'] = '6'
        for campo in ('direccion', 'sector'):
            self.fields[campo].widget.attrs['col'] = '6'
        self.fields['fecha_nacimiento'].widget.input_type = 'date'
        self.fields['telefono'].widget.input_type = 'tel'
        self.fields['telefono'].widget.attrs['inputmode'] = 'numeric'
        self.fields['documento'].widget.attrs['inputmode'] = 'numeric'
        for campo in ('documento', 'email'):
            self.fields[campo].widget.attrs['spellcheck'] = 'false'

    def clean_documento(self):
        documento = (self.cleaned_data.get('documento') or '').strip()
        if not documento:
            raise forms.ValidationError('El documento es obligatorio.')
        repetido = Cliente.objects.filter(documento=documento, status=True)
        if self.instance and self.instance.pk:
            repetido = repetido.exclude(pk=self.instance.pk)
        if repetido.exists():
            raise forms.ValidationError('Ya hay un cliente con ese documento.')
        return documento


RECURSOS = {
    'aseguradoras': {
        'label': 'Aseguradoras',
        'modelo': AseguradoraAM,
        'form':   AseguradoraAMForm,
        'padre_field': None,
    },
    'planes': {
        'label': 'Planes',
        'modelo': PlanAM,
        'form':   PlanAMForm,
        'padre_field': 'aseguradora',
    },
    'planes_dentales': {
        'label': 'Planes Dentales',
        'modelo': PlanDentalAM,
        'form':   PlanDentalAMForm,
        'padre_field': 'aseguradora',
    },
    'coberturas': {
        'label': 'Coberturas',
        'modelo': CoberturaPlanAM,
        'form':   CoberturaPlanAMForm,
        'padre_field': 'plan',
    },
    'tarifas': {
        'label': 'Tarifas',
        'modelo': TarifaAM,
        'form':   TarifaAMForm,
        'padre_field': 'plan',
    },
    'procedimientos': {
        'label': 'Procedimientos Dentales',
        'modelo': ProcedimientoDentalAM,
        'form':   ProcedimientoDentalAMForm,
        'padre_field': 'plan_dental',
    },
    'reglas': {
        'label': 'Reglas de Recomendación',
        'modelo': ReglaRecomendacionAM,
        'form':   ReglaRecomendacionAMForm,
        'padre_field': None,
    },
}
