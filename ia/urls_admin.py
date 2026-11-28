# -*- coding: utf-8 -*-
"""URLs de ADMINISTRACIÓN del asistente IA de asistencia médica.

Montadas bajo /ia/admin/ vía `urls_sistema`.
"""
from django.urls import re_path as url

from ia.view_catalogo_llm import catalogoLLMView
from ia.view_centro import centroIAView
from ia.view_configuracion import configuracionIAView, credencialesIAView
from ia.view_configuracion_sistema import configuracionIASistemaView
from ia.view_consumo import consumoIAView
from ia.view_conversaciones import conversacionesIAView
from ia.view_laboratorio_voz import laboratorioVozView
from ia.view_operacion import operacionIAView
from ia.view_rag_am import ragsIAAMView

# Registro para el menú de módulos (`urls_sistema` en mgaseguros/urls.py)
ia_urls = (
    {
        "nombre": "Centro IA",
        "url": 'centro/',
        "vista": centroIAView,
    },
    {
        "nombre": "Consumo y gasto",
        "url": 'consumo/',
        "vista": consumoIAView,
    },
    {
        "nombre": "Conversaciones IA",
        "url": 'conversaciones/',
        "vista": conversacionesIAView,
    },
    {
        "nombre": "Asistente por empresa",
        "url": 'configuracion/',
        "vista": configuracionIAView,
    },
    {
        "nombre": "ApiKeys IA",
        "url": 'credenciales/',
        "vista": credencialesIAView,
    },
    {
        "nombre": "Catálogo LLM",
        "url": 'catalogo-llm/',
        "vista": catalogoLLMView,
    },
    {
        # Los endpoints del motor. Vivian como pestaña de Seguridad → Configuracion,
        # mezclados con la identidad grafica y los respaldos: no pertenecen ahi.
        "nombre": "IA del sistema",
        "url": 'configuracion-sistema/',
        "vista": configuracionIASistemaView,
    },
    {
        "nombre": "Base de conocimiento",
        "url": 'rags/',
        "vista": ragsIAAMView,
    },
    {
        "nombre": "Laboratorio de voz",
        "url": 'laboratorio-voz/',
        "vista": laboratorioVozView,
    },
    {
        "nombre": "Operación IA",
        "url": 'operacion/',
        "vista": operacionIAView,
    },
)

urlpatterns = []
for u in ia_urls:
    urlpatterns.append(url(r'^{}$'.format(u["url"]), u["vista"]))
