from django import forms
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.db.models import Value
from django.db.models.functions import Concat

from area_geografica.models import Ciudad, Pais, Provincia
from core.custom_models import ModelFormBase, FormBase
from seguridad.models import (Configuracion, ConfiguracionCredenciales, Empresa,
                              GroupModulo, Modulo, ModuloGrupo)


class ConfiguracionForm(ModelFormBase):
    class Meta:
        model = Configuracion
        exclude = ('usuario_modificacion', 'fecha_modificacion', 'usuario_creacion', 'terminosycondiciones', 'dias_nuevo',)

    def __init__(self, *args, **kwargs):
        super(ConfiguracionForm, self).__init__(*args, **kwargs)
        # Lo que dropify deja elegir tiene que ser EXACTAMENTE lo que aceptan los validadores del
        # modelo: antes ofrecía svg (que el servidor rechaza) y escondía webp (que sí acepta), así
        # que el archivo se subía y recién ahí fallaba, sin explicación clara. El techo de 5 MB se
        # declara también acá para que el navegador avise antes de subir.
        for campo_imagen in ('ico', 'logo_sistema', 'logo_sistema_white', 'imagen_sidebar', 'imagen_landing'):
            valor = getattr(self.instance, campo_imagen, None)
            self.fields[campo_imagen].widget.attrs['data-default-file'] = valor.url if valor else ""
            self.fields[campo_imagen].widget.attrs['data-allowed-file-extensions'] = "jpg jpeg png tiff webp jfif"
            self.fields[campo_imagen].widget.attrs['data-max-file-size'] = "5M"

        for campo in ('pg_dump_cmd', 'backup_retencion'):
            if campo in self.fields:
                self.fields[campo].required = False

        for k, v in self.fields.items():
            if k in ('ico', 'imagen_landing', 'imagen_sidebar', 'logo_sistema', 'logo_sistema_white', 'direccion', 'nombre_empresa', 'alias', 'descripcion', 'telefono', 'email',  'email_notificacion', 'textoprincipal', 'textosecundario', 'web','titulo','dias_nuevo','pg_dump_cmd','backup_retencion',):
                self.fields[k].widget.attrs['col'] = "6"
            if k in ('telefono', 'telefono_emergencia'):
                # Formato telefónico real: dígitos + prefijo internacional, paréntesis,
                # espacios y guiones. El pattern «solo dígitos» rechazaba el valor YA guardado
                # «(+593) 995395166» y el navegador bloqueaba el submit del form entero.
                self.fields[k].widget.attrs['pattern'] = r"[\d\s()+\-]*"
                self.fields[k].widget.attrs['title'] = "Números, espacios, + ( ) -"
            if k in ('valor_mensual', 'valor_anual'):
                self.fields[k].widget.attrs['title'] = "Sólo números"
                self.fields[k].widget.attrs['onKeyPress'] = "return soloNumeros1(event)"


class ConfiguracionTerminosForm(ModelFormBase):
    class Meta:
        model = Configuracion
        fields = ('terminosycondiciones',)

    def __init__(self, *args, **kwargs):
        super(ConfiguracionTerminosForm, self).__init__(*args, **kwargs)


class ModuloForm(ModelFormBase):
    class Meta:
        model = Modulo
        exclude = ( 'usuario_modificacion', 'fecha_modificacion', 'usuario_creacion', 'fecha_registro', 'status')


class GroupForm(ModelFormBase):
    class Meta:
        model = Group
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super(GroupForm, self).__init__(*args, **kwargs)
        self.fields['permissions'].queryset = self.fields['permissions'].queryset.\
            annotate(full_name_db=Concat('content_type__app_label', Value('__'), 'content_type__model')).\
            exclude(full_name_db__in=['sessions__session', 'auth__permission', 'contenttypes__contenttype',
                                     'admin__logentry', 'authtoken__token', 'seguridad__usuarioconectado', 'seguridad__carousel', 'seguridad__redsocial', 'seguridad__errorlog', 'seguridad__audiusuariotabla',
                                     'background_task__completedtask', 'background_task__task', 'webpush__subscriptioninfo',
                                      'webpush__pushinformation', 'webpush__group', 'authtoken__tokenproxy', 'ventas__pedidodetalle',
                                      'autenticacion__codigo', 'seguridad__usuarionotificacion', 'seguridad__sessionuser']).\
            exclude(content_type__app_label__in=("dobra", "reportes"))

        for k, v in self.fields.items():
            self.fields[k].widget.attrs['col'] = "12"

class ModuloGrupoForm(ModelFormBase):
    class Meta:
        model = ModuloGrupo
        exclude = ( 'usuario_modificacion', 'fecha_modificacion', 'usuario_creacion', 'fecha_registro', 'status')

    def __init__(self, *args, **kwargs):
        kwargs["no_requeridos"] = ["modulos"]
        super(ModuloGrupoForm, self).__init__(*args, **kwargs)
        self.fields['modulos'].queryset = self.fields['modulos'].queryset.order_by('orden')
        self.fields['modulos'].widget = forms.HiddenInput()
        self.initial["modulos"] = ""


class GroupModuloForm(ModelFormBase):
    class Meta:
        model = GroupModulo
        exclude = ('usuario_modificacion', 'fecha_modificacion', 'usuario_creacion', 'fecha_registro', 'status')

    def __init__(self, *args, **kwargs):
        kwargs["no_requeridos"] = ["modulos", "group"]
        super(GroupModuloForm, self).__init__(*args, **kwargs)
        self.fields['modulos'].queryset = self.fields['modulos'].queryset.order_by('orden')
        self.fields["group"].widget = forms.HiddenInput()
        self.fields["group"].required = False  # ✅ también puedes ponerlo explícito por si acaso


class EmpresaForm(ModelFormBase):
    # `pais` y `provincia` no son del modelo: `Empresa` solo guarda la ciudad. Estan aca
    # para el mismo combo en cascada que usa el form de clientes — sin ellos habia que
    # elegir la ciudad de una lista global, y la geografia se carga por pais.
    pais = forms.ModelChoiceField(
        queryset=Pais.objects.filter(status=True).order_by('nombre'),
        required=False, label='País')
    provincia = forms.ModelChoiceField(
        queryset=Provincia.objects.filter(status=True), required=False, label='Provincia')

    """Alta y edición de una empresa bróker.

    `es_principal` no se edita acá: se cambia con la acción «marcar por defecto» del
    listado, que apaga la anterior en la misma transacción. Dejarlo como casilla del
    formulario permitiría guardar dos empresas por defecto a la vez.
    """

    class Meta:
        model = Empresa
        exclude = ('usuario_modificacion', 'fecha_modificacion', 'usuario_creacion',
                   'fecha_registro', 'status', 'es_principal')

    def __init__(self, *args, **kwargs):
        super(EmpresaForm, self).__init__(*args, **kwargs)
        self.fields['logo'].widget.attrs['data-default-file'] = (
            self.instance.logo.url if self.instance.pk and self.instance.logo else '')
        self.fields['logo'].widget.attrs['data-allowed-file-extensions'] = "jpg jpeg png webp"
        self.fields['color_primario'].widget.attrs['type'] = 'color'
        self.fields['color_secundario'].widget.attrs['type'] = 'color'

        for campo in ('razon_social', 'documento', 'siglas', 'subdominio', 'dominio_propio',
                      'ciudad', 'usuario', 'logo', 'logo_blanco', 'color_primario',
                      'color_secundario', 'correo_contacto', 'telefono', 'direccion'):
            self.fields[campo].required = False

        # El dueño se elige entre usuarios activos que no sean ya dueños de otra empresa.
        from autenticacion.models import Usuario
        ya_duenios = Empresa.objects.exclude(pk=self.instance.pk or 0).filter(
            usuario__isnull=False).values_list('usuario_id', flat=True)
        self.fields['usuario'].queryset = (
            Usuario.objects.filter(is_active=True, status=True)
            .exclude(pk__in=list(ya_duenios)).order_by('first_name', 'last_name'))
        # La geografia se llena por AJAX en cascada (pais -> provincia -> ciudad), asi que
        # las provincias y ciudades arrancan vacias: cargarlas todas era una lista inmensa
        # y ademas dejaba elegir una ciudad que no correspondia al pais elegido.
        if self.instance.pk and self.instance.ciudad_id:
            self.fields['pais'].initial = self.instance.ciudad.provincia.pais_id
            self.fields['provincia'].initial = self.instance.ciudad.provincia_id
            self.fields['provincia'].queryset = Provincia.objects.filter(
                status=True, pais_id=self.instance.ciudad.provincia.pais_id)
            self.fields['ciudad'].queryset = Ciudad.objects.filter(
                status=True, provincia_id=self.instance.ciudad.provincia_id)
        else:
            self.fields['provincia'].queryset = Provincia.objects.none()
            self.fields['ciudad'].queryset = Ciudad.objects.none()

        # `pais` y `provincia` se declaran fuera del Meta, asi que Django los manda al
        # final. Se reordenan para que la cascada se lea en su orden natural.
        orden = list(self.fields.keys())
        for aux in ('pais', 'provincia'):
            if aux in orden:
                orden.remove(aux)
                orden.insert(orden.index('ciudad'), aux)
        self.order_fields(orden)

        for _nombre, campo in self.fields.items():
            campo.widget.attrs['col'] = "6"
            # Todos los desplegables con select2: antes solo lo tenia `usuario` y los
            # demas quedaban como <select> pelados, sin buscador.
            if isinstance(campo.widget, (forms.Select, forms.SelectMultiple)):
                # Se normaliza: `form-control select2`, sin repetidos. Algunos widgets
                # llegaban con 'select2' a secas y otros con 'form-control' duplicado.
                clases = set((campo.widget.attrs.get('class') or '').split())
                clases.update(('form-control', 'select2'))
                campo.widget.attrs['class'] = ' '.join(sorted(clases))

    def clean(self):
        limpio = super().clean()
        modo = limpio.get('modo_resolucion')
        # Misma regla que `Empresa.clean()`, pero acá el error queda pegado al campo que
        # falta en vez de salir como error general del formulario.
        if modo == 'subdominio' and not limpio.get('subdominio'):
            self.add_error('subdominio', 'Requerido cuando la empresa se resuelve por subdominio.')
        if modo == 'dominio' and not limpio.get('dominio_propio'):
            self.add_error('dominio_propio', 'Requerido cuando la empresa trae su propio dominio.')
        return limpio


class CredencialApiForm(ModelFormBase):
    class Meta:
        model = ConfiguracionCredenciales
        exclude = ('usuario_modificacion', 'fecha_modificacion', 'usuario_creacion',
                   'fecha_registro', 'hora_registro', 'status', 'tenant_origen')

    def __init__(self, *args, **kwargs):
        super(CredencialApiForm, self).__init__(*args, **kwargs)
        self.fields['empresa'].queryset = Empresa.objects.filter(status=True).order_by('nombre')
        self.fields['empresa'].empty_label = 'Global — todos los brókers'
        # `valor` es un TextField: su widget YA es un Textarea. Reemplazarlo aqui
        # tiraba las clases que `ModelFormBase` acababa de poner y el campo salia
        # sin estilo.
        self.fields['valor'].widget.attrs['rows'] = 3
        for nombre, campo in self.fields.items():
            campo.widget.attrs['col'] = '12' if nombre in ('valor', 'descripcion') else '6'
            if nombre not in ('clave',):
                campo.required = False


class MiEntornoForm(ModelFormBase):
    """Lo que el asesor puede cambiar de SU entorno.

    Es la misma `Empresa` que edita el administrador desde Tenants, pero recortada
    a la marca y el contacto: el subdominio, el dominio propio, el dueño y el
    documento son infraestructura de la plataforma y los mueve el administrador.
    Que el asesor edite acá su teléfono y su correo es lo que hace que el botón de
    WhatsApp del cotizador y el contacto que entrega el asistente sean los suyos.
    """

    class Meta:
        model = Empresa
        fields = ('nombre', 'correo_contacto', 'telefono', 'direccion',
                  'logo', 'logo_blanco', 'color_primario', 'color_secundario')

    def __init__(self, *args, **kwargs):
        super(MiEntornoForm, self).__init__(*args, **kwargs)
        for campo in ('logo', 'logo_blanco'):
            actual = getattr(self.instance, campo, None) if self.instance.pk else None
            self.fields[campo].widget.attrs['data-default-file'] = actual.url if actual else ''
            self.fields[campo].widget.attrs['data-allowed-file-extensions'] = 'jpg jpeg png webp'
        self.fields['color_primario'].widget.attrs['type'] = 'color'
        self.fields['color_secundario'].widget.attrs['type'] = 'color'

        self.fields['nombre'].label = 'Nombre de tu entorno'
        self.fields['correo_contacto'].label = 'Correo de contacto'
        self.fields['telefono'].label = 'Teléfono / WhatsApp'
        self.fields['telefono'].help_text = (
            'Es el número al que escriben tus clientes desde el cotizador. '
            'Con código de país o sin él: se normaliza solo.')

        for campo in self.fields:
            self.fields[campo].required = campo == 'nombre'

        anchos = {'nombre': 6, 'correo_contacto': 6, 'telefono': 6, 'direccion': 6,
                  'logo': 6, 'logo_blanco': 6, 'color_primario': 6, 'color_secundario': 6}
        for campo, ancho in anchos.items():
            self.fields[campo].widget.attrs['col'] = ancho
