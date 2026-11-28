"""Wrappers ligeros de la respuesta de la API de Vida Buena.

Todos los catálogos (planes/enfermedades/bancos) devuelven ``{id, text}``. Las
enfermedades vienen agrupadas por categoría (``children``); ``EnfermedadVB``
representa la hoja ya aplanada, con la categoría de origen para mostrarla.
"""
import re

# El catálogo CIE10 llega con los saltos de línea del PDF original dentro del
# nombre ("...COMPLICA EL EMBARAZO, EL PARTO Y\nEL PUERPERIO"), lo que parte
# la opción en el Select2 de preexistencias. Se normaliza el espaciado al leerlo.
_ESPACIOS = re.compile(r'\s+')


class ItemVB:
    """Ítem genérico {id, text} de un catálogo Vida Buena."""

    def __init__(self, data):
        data = data or {}
        self.id = '' if data.get('id') is None else str(data.get('id'))
        self.text = _ESPACIOS.sub(' ', data.get('text') or '').strip()

    def as_select2(self):
        return {'id': self.id, 'text': self.text}


class PlanVB(ItemVB):
    pass


class BancoVB(ItemVB):
    pass


class EnfermedadVB(ItemVB):
    def __init__(self, data, categoria=''):
        super().__init__(data)
        self.categoria = categoria or ''

    def as_select2(self):
        # Select2 usa 'text' para el label; añadimos la categoría como grupo.
        return {'id': self.id, 'text': self.text, 'categoria': self.categoria}
