import ast
import io
import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MGA = os.path.join(os.path.dirname(BASE), 'mgaseguros', 'cotizacion_ia')


def extraer(ruta, nombres):
    fuente = io.open(ruta, encoding='utf-8').read()
    lineas = fuente.split('\n')
    arbol = ast.parse(fuente)
    trozos = {}
    for nodo in arbol.body:
        nombre = None
        if isinstance(nodo, (ast.FunctionDef, ast.ClassDef)):
            nombre = nodo.name
        elif isinstance(nodo, ast.Assign) and len(nodo.targets) == 1 and isinstance(nodo.targets[0], ast.Name):
            nombre = nodo.targets[0].id
        if nombre not in nombres:
            continue
        inicio = nodo.lineno - 1
        if getattr(nodo, 'decorator_list', None):
            inicio = min(d.lineno for d in nodo.decorator_list) - 1
        trozos[nombre] = '\n'.join(lineas[inicio:nodo.end_lineno])
    faltan = [n for n in nombres if n not in trozos]
    if faltan:
        print('  NO encontrados en {}: {}'.format(os.path.basename(ruta), faltan))
    return [trozos[n] for n in nombres if n in trozos]


DESTINOS = (
    (
        os.path.join(BASE, 'ia', 'funciones', 'registros.py'),
        os.path.join(MGA, 'models.py'),
        ('_ahora_local', 'base_url_de_credencial', 'registrar_traza_rag', 'registrar_log_ia'),
        'import logging\nimport traceback\n\nfrom django.utils import timezone\n\nlogger = logging.getLogger(__name__)\n',
    ),
    (
        os.path.join(BASE, 'ia', 'motores', 'base.py'),
        os.path.join(MGA, 'motores', 'vehiculo_chat.py'),
        ('registrar_consumo', '_datos_asesor', '_bloque_contacto_asesor',
         '_texto_de_chunk', 'credencial_respaldo'),
        'import logging\n\nfrom ia.funciones.registros import registrar_log_ia\n\nlogger = logging.getLogger(__name__)\n',
    ),
    (
        os.path.join(BASE, 'ia', 'motores', 'tools_base.py'),
        os.path.join(MGA, 'motores', 'vehiculo_tools.py'),
        ('_MAX_ITER', '_TEMPERATURE_TOOLS', '_TOPE_TOKENS_TURNO_TOOLS',
         'tools_habilitado', 'provider_soporta_tools', '_recortar'),
        'import logging\n\nlogger = logging.getLogger(__name__)\n',
    ),
)

if __name__ == '__main__':
    for destino, origen, nombres, cabecera in DESTINOS:
        trozos = extraer(origen, nombres)
        texto = cabecera + '\n\n' + '\n\n\n'.join(t.strip('\n') for t in trozos) + '\n'
        io.open(destino, 'w', encoding='utf-8').write(texto)
        ast.parse(texto)
        print('  {}: {} piezas, {} lineas'.format(
            os.path.relpath(destino, BASE), len(trozos), len(texto.split('\n'))))
