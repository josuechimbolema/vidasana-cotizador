import openpyxl

COLOR_CABECERA = '1E4263'


def _estilos_cabecera():
    return (
        openpyxl.styles.Font(bold=True, color='FFFFFF'),
        openpyxl.styles.PatternFill('solid', fgColor=COLOR_CABECERA),
    )


def escribir_cabeceras(ws, cabeceras, fila=1):
    font, fill = _estilos_cabecera()
    for col, titulo in enumerate(cabeceras, start=1):
        celda = ws.cell(row=fila, column=col, value=titulo)
        celda.font = font
        celda.fill = fill
        ws.column_dimensions[openpyxl.utils.get_column_letter(col)].width = max(18, len(titulo) + 2)
    ws.freeze_panes = ws.cell(row=fila + 1, column=1)


def agregar_hoja_referencia(wb, titulo_hoja, encabezado, valores, ancho=40):
    font, fill = _estilos_cabecera()
    ws = wb.create_sheet(titulo_hoja[:31])
    celda = ws.cell(row=1, column=1, value=encabezado)
    celda.font = font
    celda.fill = fill
    ws.column_dimensions['A'].width = ancho
    for i, valor in enumerate(valores, start=2):
        ws.cell(row=i, column=1, value=valor)
    return ws


def agregar_hoja_instrucciones(wb, lineas, titulo_hoja='Instrucciones'):
    font, fill = _estilos_cabecera()
    ws = wb.create_sheet(titulo_hoja)
    celda = ws.cell(row=1, column=1, value='CÓMO LLENAR ESTA PLANTILLA')
    celda.font = font
    celda.fill = fill
    ws.column_dimensions['A'].width = 120
    for i, linea in enumerate(lineas, start=2):
        c = ws.cell(row=i, column=1, value=f'{i - 1}. {linea}')
        c.alignment = openpyxl.styles.Alignment(wrap_text=True, vertical='top')
    return ws


def fila_vacia(fila):
    return fila is None or not any(c not in (None, '') for c in fila)


def split_multi(valor):
    if valor is None:
        return []
    texto = str(valor).replace('\n', ';')
    return [p.strip() for p in texto.split(';') if p.strip()]
