import io
import os
import re

RAIZ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'ia')

CAMBIOS = [
    (r'\bcotizacion_am_ia\b', 'ia'),
    (r'\bcotizacion_ia\b', 'ia'),
    (r'\bConfiguracionIATenant\b', 'ConfiguracionIAEmpresa'),
    (r'\bConversacionIACotizacion\b', 'ConversacionIA'),
    (r'\bMensajeIACotizacion\b', 'MensajeIA'),
    (r'\bConsumoIACotizacion\b', 'ConsumoIA'),
    (r'\bLogIACotizacion\b', 'LogIA'),
    (r'\bRagAseguradoraAM\b', 'RagAseguradora'),
    (r'\bDocumentoRagAseguradoraAM\b', 'DocumentoRagAseguradora'),
    (r'\bConversacionIAAM\b', 'ConversacionIA'),
    (r'\bMensajeIAAM\b', 'MensajeIA'),
    (r'\bdel tenant\b', 'de la empresa'),
    (r'\bal tenant\b', 'a la empresa'),
    (r'\bel tenant\b', 'la empresa'),
    (r'\bun tenant\b', 'una empresa'),
    (r'\blos tenants\b', 'las empresas'),
    (r'\balgún tenant\b', 'alguna empresa'),
    (r'\bpor tenant\b', 'por empresa'),
    (r'\btenants\b', 'empresas'),
    (r'\btenant_actual\b', 'empresa_actual'),
    (r'\btenant\b', 'empresa'),
]

if __name__ == '__main__':
    tocados = 0
    for base, _dirs, archivos in os.walk(RAIZ):
        if '__pycache__' in base:
            continue
        for nombre in archivos:
            if not nombre.endswith(('.py', '.html')):
                continue
            ruta = os.path.join(base, nombre)
            original = io.open(ruta, encoding='utf-8').read()
            texto = original
            for patron, destino in CAMBIOS:
                texto = re.sub(patron, destino, texto)
            if texto != original:
                io.open(ruta, 'w', encoding='utf-8').write(texto)
                tocados += 1
                print('  {}'.format(os.path.relpath(ruta, RAIZ)))
    print('archivos adaptados: {}'.format(tocados))
