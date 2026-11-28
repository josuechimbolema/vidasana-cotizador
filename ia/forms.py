# -*- coding: utf-8 -*-
"""Formularios del asistente IA de asistencia médica (patrón ModelForm + form.html AJAX)."""
from django import forms

from ia.models import (ConfiguracionIAEmpresa, CredencialIA, DocumentoRagAseguradora,
                       ModeloLLM, RagAseguradora)

_EXCLUDE_BASE = (
    'fecha_registro', 'hora_registro', 'fecha_modificacion',
    'usuario_creacion', 'usuario_modificacion', 'status', 'tenant_origen',
)


def estilar(form, col='6', ver=False):
    """Clases Bootstrap 5 por tipo de widget.

    Un `form-control` sobre un checkbox o un select no sirve: el check sale como
    una caja gigante y el desplegable pierde el estilo. Cada tipo lleva la suya y
    los FK arrancan Select2 con la clase que inicializa `form-controls-init.js`.
    """
    for nombre, campo in form.fields.items():
        widget = campo.widget
        if isinstance(widget, forms.CheckboxInput):
            widget.attrs['class'] = 'form-check-input'
        elif isinstance(campo, forms.ModelChoiceField):
            widget.attrs['class'] = 'form-select jselect2'
        elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
            widget.attrs['class'] = 'form-select'
        else:
            widget.attrs['class'] = 'form-control'
        widget.attrs['col'] = col
        if ver:
            widget.attrs['disabled'] = 'disabled'


class RagAseguradoraAMForm(forms.ModelForm):
    """Alta de una base de conocimiento AM: la de una aseguradora, o la memoria de un
    bróker. Son excluyentes — una fila es una cosa o la otra, nunca las dos."""

    class Meta:
        model = RagAseguradora
        # El índice de texto es gratis y la semántica se hereda por cascada:
        # no pedimos proveedor/api_key de embeddings al admin.
        exclude = _EXCLUDE_BASE + ('es_general', 'proveedor_embeddings', 'api_key_embeddings')

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver') if 'ver' in kwargs else False
        self.request = kwargs.pop('request') if 'request' in kwargs else None
        super(RagAseguradoraAMForm, self).__init__(*args, **kwargs)
        from cotizador_am.models import AseguradoraAM
        from seguridad.models import Empresa
        propio = self.instance.pk if self.instance and self.instance.pk else None
        otros = RagAseguradora.objects.filter(status=True).exclude(pk=propio)
        self.fields['aseguradora'].queryset = AseguradoraAM.objects.filter(status=True).exclude(
            pk__in=[x for x in otros.values_list('aseguradora_id', flat=True) if x]
        ).order_by('nombre')
        # Un bróker tiene UNA memoria: los que ya la tienen no vuelven a ofrecerse.
        self.fields['empresa'].queryset = Empresa.objects.filter(status=True).exclude(
            pk__in=[x for x in otros.values_list('empresa_id', flat=True) if x]
        ).order_by('nombre')
        self.fields['aseguradora'].required = False
        self.fields['empresa'].required = False
        estilar(self, col='6', ver=ver)

    def clean(self):
        datos = super().clean()
        aseguradora = datos.get('aseguradora')
        empresa = datos.get('empresa')
        if aseguradora and empresa:
            raise forms.ValidationError(
                'Elegí una sola cosa: el conocimiento de una aseguradora o la memoria de '
                'un bróker. Una fila no puede ser las dos.')
        if not aseguradora and not empresa:
            raise forms.ValidationError(
                'Elegí de qué es esta base: de una aseguradora (su catálogo) o de un '
                'bróker (su información propia).')
        return datos


class DocumentoRagAseguradoraAMForm(forms.ModelForm):
    class Meta:
        model = DocumentoRagAseguradora
        exclude = _EXCLUDE_BASE + ('rag',)

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver') if 'ver' in kwargs else False
        self.request = kwargs.pop('request') if 'request' in kwargs else None
        super(DocumentoRagAseguradoraAMForm, self).__init__(*args, **kwargs)
        estilar(self, col='12', ver=ver)
        # Permite seleccionar VARIOS archivos de una vez (un documento por archivo).
        self.fields['archivo'].widget.attrs['multiple'] = 'multiple'


class CredencialIAForm(forms.ModelForm):
    class Meta:
        model = CredencialIA
        exclude = _EXCLUDE_BASE

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Al editar se muestra la llave guardada (pantalla solo de administrador).
        self.fields['api_key'].widget = forms.TextInput(attrs={'autocomplete': 'off'})
        estilar(self, col='6')
        self.fields['notas'].widget.attrs['col'] = '12'
        for nombre, campo in self.fields.items():
            if nombre != 'nombre':
                campo.required = False

    def clean_api_key(self):
        valor = (self.cleaned_data.get('api_key') or '').strip()
        if not valor and self.instance.pk:
            return self.instance.api_key
        return valor


class ModeloLLMForm(forms.ModelForm):
    """Alta y edición de una fila del catálogo de modelos LLM."""

    class Meta:
        model = ModeloLLM
        exclude = _EXCLUDE_BASE

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        estilar(self, col='6')
        self.fields['clave'].widget.attrs['col'] = '12'
        self.fields['etiqueta'].widget.attrs['col'] = '12'
        self.fields['notas'].widget.attrs['col'] = '12'
        self.fields['clave'].widget.attrs['placeholder'] = 'gemini-flash-latest'
        for nombre, campo in self.fields.items():
            if nombre != 'clave':
                campo.required = False

    def clean_clave(self):
        clave = (self.cleaned_data.get('clave') or '').strip()
        if not clave:
            raise forms.ValidationError('La clave del modelo es obligatoria.')
        repetida = ModeloLLM.objects.filter(clave=clave).exclude(pk=self.instance.pk or 0)
        if repetida.exists():
            raise forms.ValidationError('Ya existe un modelo con esa clave en el catálogo.')
        return clave


class ConfiguracionIAEmpresaForm(forms.ModelForm):
    class Meta:
        model = ConfiguracionIAEmpresa
        exclude = _EXCLUDE_BASE + ('proveedor', 'modelo', 'api_key', 'base_url', 'credencial')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from seguridad.models import Empresa
        ya = ConfiguracionIAEmpresa.todos.exclude(pk=self.instance.pk or 0).values_list(
            'empresa_id', flat=True)
        self.fields['empresa'].queryset = Empresa.objects.filter(status=True).exclude(
            pk__in=list(ya))
        estilar(self, col='6')
        for nombre, campo in self.fields.items():
            if nombre != 'empresa':
                campo.required = False
