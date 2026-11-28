import ast
import io
import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUTA = os.path.join(BASE, 'core', 'funciones.py')

A_BORRAR = ('paginador_api', 'paginador_old', 'paginador_eficiente', 'mi_paginador')

fuente = io.open(RUTA, encoding='utf-8').read()
lineas = fuente.split('\n')
arbol = ast.parse(fuente)

rangos = []
for nodo in arbol.body:
    if isinstance(nodo, ast.FunctionDef) and nodo.name in A_BORRAR:
        inicio = nodo.lineno - 1
        if nodo.decorator_list:
            inicio = min(d.lineno for d in nodo.decorator_list) - 1
        rangos.append((inicio, nodo.end_lineno, nodo.name))

if not rangos:
    print('  ya no quedaba ninguno')
else:
    for inicio, fin, nombre in sorted(rangos, reverse=True):
        del lineas[inicio:fin]
        print('  borrada: {} ({} lineas)'.format(nombre, fin - inicio))
    texto = '\n'.join(lineas)
    ast.parse(texto)
    io.open(RUTA, 'w', encoding='utf-8').write(texto)
    print('  core/funciones.py: {} -> {} lineas'.format(
        len(fuente.split('\n')), len(texto.split('\n'))))
