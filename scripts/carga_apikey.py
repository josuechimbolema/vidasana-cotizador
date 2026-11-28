"""Carga los parametros IA del sistema y el pool de ApiKeys por uso.

Idempotente: se puede correr las veces que haga falta.

1. Parametros IA (Asistente IA -> IA del sistema): servidores, tarifa de Ollama,
   servicios de voz y lado del boton del chat. Siempre se escriben.
2. ApiKeys (Asistente IA -> ApiKeys IA): una fila por uso (chatbot, voz, pdf,
   embeddings). Las llaves NO van en el codigo: se leen del entorno y, si la
   variable no esta, esa ApiKey se salta con aviso. Si ya existe (por nombre) se
   actualiza, pero una llave ya cargada no se pisa con una vacia.

   Cada llave se busca primero en el entorno y luego en credenciales.json (que esta
   fuera de git), con las claves CRED_IA_GEMINI_KEY y CRED_IA_OLLAMA_KEY:

    .venv/Scripts/python.exe scripts/carga_apikey.py
"""
import os
import sys
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')

import django
django.setup()

from ia.constantes.proveedores import PROVEEDOR_GEMINI, PROVEEDOR_OLLAMA
from ia.models import CredencialIA, USO_CHATBOT, USO_EMBEDDINGS, USO_PDF, USO_VOZ
from seguridad.models import Configuracion

PARAMETROS_IA = {
    'ia_tika_url': 'https://tika.exducereonline.com',
    'ia_gemini_url': 'https://generativelanguage.googleapis.com/v1beta/openai/',
    'ia_ollama_url': 'https://ollama.com/v1',
    'ia_deepseek_url': 'https://api.deepseek.com',
    'ia_huawei_maas_url': 'https://api.modelarts-maas.com/v1',
    'ia_ollama_precio_entrada': Decimal('0.14'),
    'ia_ollama_precio_salida': Decimal('0.40'),
    'ia_voz_edge_url': 'http://145.223.79.221:9002',
    'ia_voz_piper_url': 'http://145.223.79.221:9001',
    'ia_voz_whisper_url': 'http://145.223.79.221:9003',
    'ia_voz_gemini_api_url': 'https://generativelanguage.googleapis.com/v1beta',
    'ia_voz_gemini_ws_url': ('wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.'
                             'v1beta.GenerativeService.BidiGenerateContentConstrained'),
    'ia_lado_boton_chat_am': 'izquierda',
}

def _llave(clave):
    valor = os.environ.get(clave, '').strip()
    if valor:
        return valor
    try:
        import json
        from django.conf import settings
        with open(os.path.join(settings.BASE_DIR, 'credenciales.json'), encoding='utf-8') as f:
            return (json.load(f).get(clave) or '').strip()
    except Exception:
        return ''


GEMINI = _llave('CRED_IA_GEMINI_KEY')
OLLAMA = _llave('CRED_IA_OLLAMA_KEY')

APIKEYS = (
    dict(nombre='Gemini Flash', uso=USO_CHATBOT, proveedor=PROVEEDOR_GEMINI,
         modelo='gemini-flash-latest', base_url='', api_key=GEMINI,
         notas='Gemini 2.5 Flash — se usa el alias -latest (el ID fijo gemini-2.5-flash quedó 404). '
               'Cambiar el modelo aquí si Google publica otro alias.'),
    dict(nombre='Gemini Flash-Lite · Chatbot', uso=USO_CHATBOT, proveedor=PROVEEDOR_GEMINI,
         modelo='gemini-flash-lite-latest', base_url='', api_key=GEMINI,
         notas='Cerebro del chatbot (texto y voz). $0,30 / $2,50 por 1M tokens.'),
    dict(nombre='Ollama Cloud · Gemma 4 31B', uso=USO_CHATBOT, proveedor=PROVEEDOR_OLLAMA,
         modelo='gemma4:31b', base_url='https://ollama.com/v1', api_key=OLLAMA,
         notas='Ollama Cloud: endpoint https://ollama.com/v1 + su token. Solo chat: 404 en /v1/embeddings.'),
    dict(nombre='Gemini Flash-Lite TTS · Asistente de voz', uso=USO_VOZ, proveedor=PROVEEDOR_GEMINI,
         modelo='gemini-3.8-flash-lite-tts', base_url='', api_key=GEMINI,
         notas='Texto a voz: lee en voz alta las respuestas del chatbot (el chatbot es el '
               'cerebro). Un modelo *live* o *native-audio* activa Gemini Live.'),
    dict(nombre='Gemini Live · Voz en vivo', uso=USO_VOZ, proveedor=PROVEEDOR_GEMINI,
         modelo='gemini-3.8-live', base_url='', api_key=GEMINI,
         notas='Gemini Live: conversación de voz en vivo (el navegador habla directo con Google). '
               'Elígela en el Laboratorio de voz para usar Live en vez de chatbot + TTS.'),
    dict(nombre='Gemini Flash · Lectura de PDFs', uso=USO_PDF, proveedor=PROVEEDOR_GEMINI,
         modelo='gemini-flash-latest', base_url='', api_key=GEMINI,
         notas='Lee e interpreta los PDFs de planes y documentos.'),
    dict(nombre='Gemini · Embeddings (RAG)', uso=USO_EMBEDDINGS, proveedor=PROVEEDOR_GEMINI,
         modelo='gemini-embedding-001', base_url='', api_key=GEMINI,
         notas='Vectoriza todos los RAG.'),
)


def cargar_parametros():
    confi = Configuracion.objects.first() or Configuracion()
    for campo, valor in PARAMETROS_IA.items():
        setattr(confi, campo, valor)
    confi.save()
    print('Parametros IA: %d campos escritos.' % len(PARAMETROS_IA))


def cargar_apikeys():
    for datos in APIKEYS:
        obj = CredencialIA.objects.filter(nombre=datos['nombre'], status=True).first()
        if obj is None:
            if not datos['api_key']:
                print('  OMITIDA %s: falta su variable de entorno con la API key.' % datos['nombre'])
                continue
            obj = CredencialIA(**datos)
            obj.activo = True
            obj.save()
            print('  Creada: %s' % obj)
            continue
        for campo, valor in datos.items():
            if campo == 'api_key' and not valor:
                continue
            setattr(obj, campo, valor)
        obj.save()
        print('  Actualizada: %s' % obj)
    embeddings = CredencialIA.objects.filter(
        status=True, activo=True, uso=USO_EMBEDDINGS).exclude(api_key='').first()
    if embeddings and not CredencialIA.objects.filter(status=True, predeterminada_embeddings=True).exists():
        embeddings.predeterminada_embeddings = True
        embeddings.save(update_fields=['predeterminada_embeddings'])
        print('  %s queda como la que vectoriza los RAG.' % embeddings.nombre)


if __name__ == '__main__':
    cargar_parametros()
    print('ApiKeys:')
    cargar_apikeys()
