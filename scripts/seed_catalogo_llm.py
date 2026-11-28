# -*- coding: utf-8 -*-
"""Siembra el catálogo de modelos LLM (tabla `ia.ModeloLLM`).

Es el arranque de la pantalla /ia/admin/catalogo-llm/: deja cargados los modelos de
cada proveedor con su tarifa, para que el reporte de consumo cotice bien desde el
primer día y el formulario de ApiKeys tenga qué ofrecer. De ahí en adelante el
mantenimiento se hace en la pantalla, no acá.

Los precios van en USD por 1M de tokens. La lista de precios de casi todos los
proveedores se publica por 1.000 tokens: acá ya están multiplicados por mil.

Uso:
    .venv/Scripts/python.exe scripts/seed_catalogo_llm.py             # crea lo que falta
    .venv/Scripts/python.exe scripts/seed_catalogo_llm.py --pisar     # además pisa lo editado

Idempotente. Sin --pisar respeta lo que ya se corrigió en la pantalla: solo crea las
filas que faltan y completa las que quedaron sin tarifa.

Nota: MiniMax no está en el catálogo porque este proyecto no lo tiene como proveedor
(`ia/constantes/proveedores.py`). Si se agrega el proveedor, sus modelos entran acá.
"""
import os
import sys
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')

import django
django.setup()

from ia.constantes.proveedores import (PROVEEDOR_CLAUDE, PROVEEDOR_DEEPSEEK,
                                       PROVEEDOR_GEMINI, PROVEEDOR_HUAWEI,
                                       PROVEEDOR_OLLAMA, PROVEEDOR_OPENAI)
from ia.models import ModeloLLM

D = Decimal

NOTA_GEMINI_3 = ('NO usar con herramientas mientras siga langchain-google-genai 2.1.12: '
                 'Gemini 3 exige reenviar thought_signature y la librería no lo preserva, '
                 'el 2do turno muere con HTTP 400 (medido 2026-09-01).')
NOTA_HUAWEI_RETIRADO = ('Retirado del catálogo de Huawei MaaS el 2026-08-31 (404 '
                        'ModelArts.81009). Se conserva con su precio para que el consumo '
                        'histórico siga cotizando bien, fuera del selector para que nadie '
                        'lo vuelva a elegir.')
NOTA_OLLAMA_CLOUD = ('Ollama Cloud es una suscripción mensual: este precio es la referencia '
                     'de costo para calcular el margen, no una factura por token.')

# (proveedor, clave, etiqueta, entrada, salida, cache, en_selector, es_embedding, orden, notas)
CATALOGO = (
    # ── Gemini ──────────────────────────────────────────────────────────────
    (PROVEEDOR_GEMINI, 'gemini-flash-latest', '[Gemini] Flash (última versión) — rápido y económico (default)',
     D('0.75'), D('3.75'), None, True, False, 0, NOTA_GEMINI_3),
    (PROVEEDOR_GEMINI, 'gemini-flash-lite-latest', '[Gemini] Flash Lite (última versión) — el más barato',
     D('0.30'), D('2.50'), None, True, False, 1, NOTA_GEMINI_3),
    (PROVEEDOR_GEMINI, 'gemini-pro-latest', '[Gemini] Pro (última versión) — máxima calidad',
     D('1.25'), D('10.00'), None, True, False, 2, ''),
    (PROVEEDOR_GEMINI, 'gemini-2.5-flash', '[Gemini] 2.5 Flash — rápido y económico',
     D('0.30'), D('2.50'), D('0.03'), True, False, 3, ''),
    (PROVEEDOR_GEMINI, 'gemini-2.5-flash-lite', '[Gemini] 2.5 Flash Lite — el más barato',
     D('0.10'), D('0.40'), D('0.01'), True, False, 4, ''),
    (PROVEEDOR_GEMINI, 'gemini-2.5-pro', '[Gemini] 2.5 Pro — máxima calidad',
     D('1.25'), D('10.00'), D('0.125'), True, False, 5, ''),
    (PROVEEDOR_GEMINI, 'gemini-1.5-flash', '[Gemini] 1.5 Flash — versión anterior, estable',
     D('0.30'), D('2.50'), None, False, False, 6, ''),
    (PROVEEDOR_GEMINI, 'gemini-1.5-flash-8b', '[Gemini] 1.5 Flash 8B — versión anterior, ultra barato',
     D('0.10'), D('0.40'), None, False, False, 7, ''),
    (PROVEEDOR_GEMINI, 'gemini-1.5-pro', '[Gemini] 1.5 Pro — versión anterior, alta calidad',
     D('1.25'), D('10.00'), None, False, False, 8, ''),
    (PROVEEDOR_GEMINI, 'gemini-embedding-001', '[Gemini] gemini-embedding-001 — 3072 dims (default)',
     D('0.15'), D('0'), None, True, True, 10, ''),
    (PROVEEDOR_GEMINI, 'models/gemini-embedding-001', '[Gemini] gemini-embedding-001 — misma cosa, ruta larga',
     D('0.15'), D('0'), None, False, True, 11, 'Algunas librerías reportan el modelo con el prefijo models/.'),
    (PROVEEDOR_GEMINI, 'text-embedding-004', '[Gemini] Text Embedding 004 — versión anterior',
     D('0.15'), D('0'), None, False, True, 12, ''),

    # ── OpenAI ──────────────────────────────────────────────────────────────
    (PROVEEDOR_OPENAI, 'gpt-4o-mini', '[OpenAI] GPT-4o Mini — rápido y económico (default)',
     D('0.15'), D('0.60'), D('0.075'), True, False, 20, ''),
    (PROVEEDOR_OPENAI, 'gpt-4o', '[OpenAI] GPT-4o — alta calidad',
     D('2.50'), D('10.00'), D('1.25'), True, False, 21, ''),
    (PROVEEDOR_OPENAI, 'gpt-4.1', '[OpenAI] GPT-4.1 — máxima calidad',
     D('2.00'), D('8.00'), D('0.50'), True, False, 22, ''),
    (PROVEEDOR_OPENAI, 'gpt-4.1-mini', '[OpenAI] GPT-4.1 Mini — balanceado',
     D('0.40'), D('1.60'), D('0.10'), True, False, 23, ''),
    (PROVEEDOR_OPENAI, 'gpt-4.1-nano', '[OpenAI] GPT-4.1 Nano — el más barato',
     D('0.10'), D('0.40'), D('0.025'), True, False, 24, ''),
    (PROVEEDOR_OPENAI, 'gpt-4-turbo', '[OpenAI] GPT-4 Turbo — versión anterior',
     D('10.00'), D('30.00'), None, False, False, 25, ''),
    (PROVEEDOR_OPENAI, 'gpt-3.5-turbo', '[OpenAI] GPT-3.5 Turbo — más económico, menor calidad',
     D('0.50'), D('1.50'), None, False, False, 26, ''),
    (PROVEEDOR_OPENAI, 'gpt-5.6-luna', '', D('0.20'), D('1.20'), D('0.02'), False, False, 27, ''),
    (PROVEEDOR_OPENAI, 'gpt-5.6-terra', '', D('2.00'), D('12.00'), D('0.20'), False, False, 28, ''),
    (PROVEEDOR_OPENAI, 'gpt-5.6-sol', '', D('4.00'), D('20.00'), D('0.40'), False, False, 29, ''),
    (PROVEEDOR_OPENAI, 'text-embedding-3-small', '[OpenAI] text-embedding-3-small — 1536 dims (default)',
     D('0.02'), D('0'), None, True, True, 30, ''),
    (PROVEEDOR_OPENAI, 'text-embedding-3-large', '[OpenAI] text-embedding-3-large — 3072 dims, máxima calidad',
     D('0.13'), D('0'), None, True, True, 31, ''),
    (PROVEEDOR_OPENAI, 'text-embedding-ada-002', '[OpenAI] Ada 002 — heredado',
     D('0.10'), D('0'), None, False, True, 32, ''),

    # ── Claude ──────────────────────────────────────────────────────────────
    (PROVEEDOR_CLAUDE, 'claude-haiku-4-5-20251001', '[Claude] Haiku 4.5 — rápido y económico (default)',
     D('1.00'), D('5.00'), D('0.10'), True, False, 40, ''),
    (PROVEEDOR_CLAUDE, 'claude-sonnet-5', '[Claude] Sonnet 5 — balanceado',
     D('2.00'), D('10.00'), D('0.20'), True, False, 41, ''),
    (PROVEEDOR_CLAUDE, 'claude-opus-5', '[Claude] Opus 5 — máxima calidad',
     D('5.00'), D('25.00'), D('0.50'), True, False, 42, ''),
    (PROVEEDOR_CLAUDE, 'claude-haiku-4-5', '[Claude] Haiku 4.5 — alias sin fecha',
     D('1.00'), D('5.00'), D('0.10'), False, False, 43, ''),
    (PROVEEDOR_CLAUDE, 'claude-sonnet-4-6', '[Claude] Sonnet 4.6 — generación anterior',
     D('3.00'), D('15.00'), D('0.30'), False, False, 44, ''),
    (PROVEEDOR_CLAUDE, 'claude-sonnet-4-5', '[Claude] Sonnet 4.5 — generación anterior',
     D('3.00'), D('15.00'), D('0.30'), False, False, 45, ''),
    (PROVEEDOR_CLAUDE, 'claude-opus-4-8', '[Claude] Opus 4.8 — generación anterior',
     D('5.00'), D('25.00'), D('0.50'), False, False, 46, ''),
    (PROVEEDOR_CLAUDE, 'claude-opus-4-7', '[Claude] Opus 4.7 — generación anterior',
     D('5.00'), D('25.00'), D('0.50'), False, False, 47, ''),
    (PROVEEDOR_CLAUDE, 'claude-opus-4-6', '[Claude] Opus 4.6 — generación anterior',
     D('5.00'), D('25.00'), D('0.50'), False, False, 48, ''),
    (PROVEEDOR_CLAUDE, 'claude-fable-5', '', D('10.00'), D('50.00'), D('1.00'), False, False, 49, ''),

    # ── DeepSeek ────────────────────────────────────────────────────────────
    (PROVEEDOR_DEEPSEEK, 'deepseek-chat', '[DeepSeek] V3 (deepseek-chat) — muy económico (default)',
     D('0.28'), D('0.42'), D('0.028'), True, False, 60, ''),
    (PROVEEDOR_DEEPSEEK, 'deepseek-reasoner', '[DeepSeek] R1 (deepseek-reasoner) — razonamiento',
     D('0.28'), D('0.42'), D('0.028'), True, False, 61, ''),
    (PROVEEDOR_DEEPSEEK, 'deepseek-v4-flash', '', D('0.44'), D('1.32'), D('0.014'), False, False, 62, ''),
    (PROVEEDOR_DEEPSEEK, 'deepseek-v4-pro', '', D('1.32'), D('3.96'), D('0.044'), False, False, 63, ''),
    (PROVEEDOR_DEEPSEEK, 'deepseek-v3.2', '[DeepSeek] V3.2 — general, con razonamiento',
     D('0.28'), D('0.40'), D('0.0028'), False, False, 64, NOTA_HUAWEI_RETIRADO),

    # ── Huawei MaaS ─────────────────────────────────────────────────────────
    (PROVEEDOR_HUAWEI, 'DeepSeek-V3', '[Huawei MaaS] DeepSeek V3 — general',
     D('0.14'), D('0.28'), None, False, False, 70, NOTA_HUAWEI_RETIRADO),
    (PROVEEDOR_HUAWEI, 'DeepSeek-R1', '[Huawei MaaS] DeepSeek R1 — razonamiento',
     D('0.435'), D('0.87'), None, False, False, 71, NOTA_HUAWEI_RETIRADO),
    (PROVEEDOR_HUAWEI, 'Qwen3-32B', '[Huawei MaaS] Qwen3 32B',
     D('0.60'), D('0.60'), None, False, False, 72, NOTA_HUAWEI_RETIRADO),
    (PROVEEDOR_HUAWEI, 'GLM-4-32B', '[Huawei MaaS] GLM-4 32B',
     D('0.60'), D('0.60'), None, False, False, 73, NOTA_HUAWEI_RETIRADO),
    (PROVEEDOR_HUAWEI, 'huawei:deepseek-v3', '', D('0.27'), D('1.078'), None, False, False, 74, ''),
    (PROVEEDOR_HUAWEI, 'huawei:DeepSeek-V3', '', D('0.27'), D('1.078'), None, False, False, 75, ''),
    (PROVEEDOR_HUAWEI, 'huawei:deepseek-v3.2', '', D('0.27'), D('0.404'), None, False, False, 76, ''),
    (PROVEEDOR_HUAWEI, 'huawei:deepseek-r1', '', D('0.539'), D('2.156'), None, False, False, 77, ''),
    (PROVEEDOR_HUAWEI, 'huawei:deepseek-r1-250528', '', D('0.539'), D('2.156'), None, False, False, 78, ''),
    (PROVEEDOR_HUAWEI, 'huawei:DeepSeek-R1-0528', '', D('0.539'), D('2.156'), None, False, False, 79, ''),
    (PROVEEDOR_HUAWEI, 'huawei:deepseek-v4-flash', '', D('0.135'), D('0.27'), None, False, False, 80, ''),
    (PROVEEDOR_HUAWEI, 'huawei:deepseek-v4-pro', '', D('1.617'), D('3.235'), None, False, False, 81, ''),
    (PROVEEDOR_HUAWEI, 'huawei:glm-5', '', D('0.809'), D('2.965'), None, False, False, 82, ''),
    (PROVEEDOR_HUAWEI, 'huawei:glm-5.1', '', D('1.078'), D('3.774'), None, False, False, 83, ''),
    (PROVEEDOR_HUAWEI, 'huawei:glm-5.2', '', D('1.40'), D('4.40'), None, False, False, 84, ''),
    (PROVEEDOR_HUAWEI, 'huawei:qwen3-32b', '', D('0.27'), D('2.695'), None, False, False, 85, ''),
    (PROVEEDOR_HUAWEI, 'huawei:qwen3-32b-32k', '', D('0.27'), D('2.695'), None, False, False, 86, ''),

    # ── Ollama ──────────────────────────────────────────────────────────────
    (PROVEEDOR_OLLAMA, 'gemma4:31b', '[Ollama Cloud] Gemma 4 31B',
     D('0.14'), D('0.40'), None, True, False, 90, NOTA_OLLAMA_CLOUD),
    (PROVEEDOR_OLLAMA, 'gpt-oss:20b', '[Ollama Cloud] GPT-OSS 20B — rápido y económico (default)',
     D('0'), D('0'), None, True, False, 91, ''),
    (PROVEEDOR_OLLAMA, 'gpt-oss:120b', '[Ollama Cloud] GPT-OSS 120B — alta calidad',
     D('0'), D('0'), None, True, False, 92, ''),
    (PROVEEDOR_OLLAMA, 'deepseek-v3.1:671b', '[Ollama Cloud] DeepSeek V3.1 671B — general',
     D('0'), D('0'), None, True, False, 93, ''),
    (PROVEEDOR_OLLAMA, 'qwen3-coder:480b', '[Ollama Cloud] Qwen3 Coder 480B — código',
     D('0'), D('0'), None, True, False, 94, ''),
    (PROVEEDOR_OLLAMA, 'gemma3:12b', '[Ollama] Gemma 3 12B', D('0'), D('0'), None, True, False, 95, ''),
    (PROVEEDOR_OLLAMA, 'llama3.1', '[Ollama] Llama 3.1', D('0'), D('0'), None, True, False, 96, ''),
    (PROVEEDOR_OLLAMA, 'llama3.2', '[Ollama] Llama 3.2 — liviano', D('0'), D('0'), None, True, False, 97, ''),
    (PROVEEDOR_OLLAMA, 'mistral', '[Ollama] Mistral', D('0'), D('0'), None, False, False, 98, ''),
    (PROVEEDOR_OLLAMA, 'nomic-embed-text', '[Ollama] nomic-embed-text — 768 dims (default)',
     D('0'), D('0'), None, True, True, 99, ''),
    (PROVEEDOR_OLLAMA, 'mxbai-embed-large', '[Ollama] mxbai-embed-large — 1024 dims, mejor calidad',
     D('0'), D('0'), None, True, True, 100, ''),
    (PROVEEDOR_OLLAMA, 'bge-m3', '[Ollama] bge-m3 — 1024 dims, multilingüe',
     D('0'), D('0'), None, False, True, 101, ''),
    (PROVEEDOR_OLLAMA, 'all-minilm', '[Ollama] all-minilm — 384 dims, el más liviano',
     D('0'), D('0'), None, False, True, 102, ''),
)


def sembrar(pisar=False):
    creadas, actualizadas, saltadas = [], [], []
    for (proveedor, clave, etiqueta, entrada, salida, cache,
         en_selector, es_embedding, orden, notas) in CATALOGO:
        fila = ModeloLLM.objects.filter(clave=clave).first()
        if fila is None:
            fila = ModeloLLM(clave=clave)
            destino = creadas
        elif pisar or fila.precio_entrada is None:
            destino = actualizadas
        else:
            saltadas.append(clave)
            continue
        fila.proveedor = proveedor
        fila.etiqueta = etiqueta
        fila.precio_entrada = entrada
        fila.precio_salida = salida
        fila.precio_cache = cache
        fila.en_selector = en_selector
        fila.es_embedding = es_embedding
        fila.orden = orden
        fila.notas = notas
        fila.status = True
        fila.save()
        destino.append(clave)

    print('=' * 78)
    print('CATALOGO DE MODELOS LLM (la tabla manda sobre el precio del codigo)')
    print('=' * 78)
    for titulo, filas in (('CREADAS', creadas), ('ACTUALIZADAS', actualizadas),
                          ('SALTADAS (ya tenian tarifa, no se pisaron)', saltadas)):
        print('\n{} ({}):'.format(titulo, len(filas)))
        for clave in filas:
            print('  {}'.format(clave))
    print('\nEditar en /ia/admin/catalogo-llm/')


if __name__ == '__main__':
    sembrar(pisar='--pisar' in sys.argv)
