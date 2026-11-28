from fileinput import FileInput
from django import forms
from django.contrib.auth.models import Permission
from django.utils.safestring import mark_safe
from django.forms.widgets import DateTimeBaseInput


class CustomDateInput(DateTimeBaseInput):
    def format_value(self, value):
        return str(value or '')


class FormError(Exception):
    def __init__(self, form):
        super().__init__("Error en el formulario")
        if isinstance(form, list) or isinstance(form, tuple):
            self.errors = []
            for x in form:
                for k, v in x.errors.items():
                    self.errors.append({k: v[0]})
        else:
            self.errors = [{k: v[0]} for k, v in form.errors.items()]
        self.dict_error = {
            'error': True,
            "form": self.errors,
            "message": "Los datos enviados son inconsistentes"
        }


class ModeloBaseFormularios(forms.ModelForm):
    class Media:
        css = {
            'all': ('/static/assets/plugins/switchery/switchery.min.css', )
        }
        js = (
            '/static/assets/plugins/switchery/switchery.min.js',
            '/static/js/renderSwicheryControl.js',
            # '/static/js/forms.js?version=9',
            # '/static/panel/js/inline_forms.js?version=7',
        )

    def __init__(self, *args, **kwargs):
        self.ver = kwargs.pop('ver') if 'ver' in kwargs else False
        self.editando = 'instance' in kwargs
        super(ModeloBaseFormularios, self).__init__(*args, **kwargs)
        Modelo = self.Meta.model
        nombre_app, nombre_model = Modelo._meta.app_label, Modelo._meta.model_name
        for k, v in self.fields.items():
            field = self.fields[k]
            if isinstance(field, forms.TimeField):
                self.fields[k].widget = CustomDateInput(attrs={'type': 'time'})
            if isinstance(field, forms.DateField):
                self.fields[k].widget = CustomDateInput(attrs={'type': 'date'})
            elif isinstance(field, forms.BooleanField):
                self.fields[k].widget.attrs['class'] = "js-switch"
                self.fields[k].widget.attrs['data-render'] = "switchery"
                self.fields[k].widget.attrs['data-theme'] = "default"
            elif isinstance(field.widget, forms.Select):
                self.fields[k].widget.attrs['class'] = self.fields[k].widget.attrs.get('class', "") + " form-select"
            else:
                self.fields[k].widget.attrs['class'] = f"{ self.fields[k].widget.attrs.get('class') or ''} form-control"
            # if self.fields[k].required and self.fields[k].label:
            #     self.fields[k].label = mark_safe(
            #         self.fields[k].label + '<span style="color:red;margin-left:2px;"><strong>*</strong></span>')
            self.fields[k].widget.attrs['data-nameinput'] = k
            if self.ver:
                self.fields[k].widget.attrs['readonly'] = "readonly"