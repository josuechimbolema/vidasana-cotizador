# -*- coding: utf-8 -*-
"""Registry central de providers de LLM del asistente de cotizaciones.

Punto de entrada único: `get_provider(nombre_o_id)` devuelve la instancia
BaseProvider correspondiente. Los ids numéricos vienen de
`ia.constantes.proveedores.PROVEEDOR_IA_CHOICES`.

Cómo agregar un proveedor nuevo:
  1. Crear `ia/providers/<nombre>.py` con `class <Nombre>Provider(BaseProvider)`.
  2. Agregar el `(id, 'NOMBRE')` a `PROVEEDOR_IA_CHOICES` en `ia/constantes_proveedores.py`.
  3. Registrarlo aquí en `_PROVIDERS` y `PROVEEDOR_ID_TO_NAME`.
"""

from .base import BaseProvider
from .gemini import GeminiProvider
from .openai import OpenAIProvider
from .claude import ClaudeProvider
from .ollama import OllamaProvider
from .deepseek import DeepSeekProvider
from .huawei import HuaweiProvider

# Registry: nombre interno → instancia singleton del provider
_PROVIDERS = {
    GeminiProvider.name: GeminiProvider(),
    OpenAIProvider.name: OpenAIProvider(),
    ClaudeProvider.name: ClaudeProvider(),
    OllamaProvider.name: OllamaProvider(),
    DeepSeekProvider.name: DeepSeekProvider(),
    HuaweiProvider.name: HuaweiProvider(),
}

# Mapeo id (PROVEEDOR_IA_CHOICES) → nombre interno
PROVEEDOR_ID_TO_NAME = {
    2: 'gemini',
    3: 'openai',
    4: 'claude',
    5: 'ollama',
    6: 'deepseek',
    7: 'huawei',
}


def get_provider(name_or_id):
    """Devuelve la instancia del provider por nombre ('gemini', 'openai', ...)
    o por id numérico (2=gemini, 3=openai, ...). ValueError si no existe."""
    if isinstance(name_or_id, int):
        name = PROVEEDOR_ID_TO_NAME.get(name_or_id)
        if name is None:
            raise ValueError(
                'Provider id %s no registrado. Ids válidos: %s' % (name_or_id, list(PROVEEDOR_ID_TO_NAME))
            )
    else:
        name = str(name_or_id).lower()

    provider = _PROVIDERS.get(name)
    if provider is None:
        raise ValueError("Provider '%s' no registrado. Disponibles: %s" % (name, list(_PROVIDERS)))
    return provider


__all__ = [
    'BaseProvider', 'GeminiProvider', 'OpenAIProvider', 'ClaudeProvider',
    'OllamaProvider', 'DeepSeekProvider', 'HuaweiProvider',
    'get_provider', 'PROVEEDOR_ID_TO_NAME',
]
