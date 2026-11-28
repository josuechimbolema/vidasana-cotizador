# -*- coding: utf-8 -*-
"""URLs públicas del asistente IA de asistencia médica (widget del cotizador AM).

Se montan en mgaseguros/urls.py con:
    path('cotimedica-ia/', include('ia.urls')),
"""
from django.urls import path

from ia.view_chat_am import chat_am_view

app_name = 'ia'

urlpatterns = [
    path('chat/', chat_am_view, name='chat'),
]
