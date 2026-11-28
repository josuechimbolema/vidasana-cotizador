import io
import os
import re

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADMIN = os.path.join(BASE, 'templates', 'cotizador_am', 'admin')

ARCHIVOS = ('catalogo.html', 'cotizaciones.html', 'trazabilidad.html')

EXTRA = (os.path.join(BASE, 'templates', 'ia', 'rag', 'listado.html'),)

COLORES = {
    'success': 'text-success', 'info': 'text-info', 'primary': 'text-primary',
    'danger': 'text-danger', 'warning': 'text-warning', 'secondary': 'text-secondary',
    'dark': 'text-dark', 'light': 'text-muted',
}

CELDA = re.compile(
    r'( *)<td class="text-center(?: text-nowrap)?">\s*\n((?:\s*<a [^>]*class="btn btn-sm[^"]*"[^>]*>.*?</a>\s*\n)+)( *)</td>',
    re.S)

ANCLA = re.compile(r'<a\s+(?P<attrs>[^>]*?)>(?P<cuerpo>.*?)</a>', re.S)
ICONO = re.compile(r'<i class="(?P<clase>[^"]+)"[^>]*>\s*</i>')


def _atributo(attrs, nombre):
    m = re.search(r'%s="(.*?)"' % nombre, attrs, re.S)
    return m.group(1) if m else ''


def _color(attrs):
    m = re.search(r'class="btn btn-sm btn-(\w+)"', attrs)
    return COLORES.get(m.group(1), 'text-primary') if m else 'text-primary'


def _item(attrs, cuerpo, sangria):
    href = _atributo(attrs, 'href') or 'javascript:void(0)'
    onclick = _atributo(attrs, 'onclick')
    titulo = _atributo(attrs, 'title')
    icono = ICONO.search(cuerpo)
    clase_icono = icono.group('clase') if icono else 'fas fa-circle-dot'
    texto = ICONO.sub('', cuerpo)
    texto = re.sub(r'\s+', ' ', texto).strip() or titulo or 'Acción'
    texto = texto.split(':')[0].strip()
    if len(texto) > 28:
        texto = texto[:28].rstrip() + '…'

    partes = ['<a class="dropdown-item" href="%s"' % href]
    if onclick:
        partes.append('onclick="%s"' % onclick)
    if titulo:
        partes.append('title="%s"' % titulo)
    apertura = (' ' * (sangria + 12)) + ' '.join(partes) + '>'
    cuerpo_item = (' ' * (sangria + 16)) + '<i class="%s me-2 %s"></i>%s' % (
        clase_icono, _color(attrs), texto)
    return '%s\n%s\n%s</a>' % (apertura, cuerpo_item, ' ' * sangria)


def _menu(m):
    sangria = len(m.group(1))
    anclas = list(ANCLA.finditer(m.group(2)))
    if len(anclas) < 2:
        return m.group(0)
    s = ' ' * sangria
    items = '\n'.join(
        '%s    <li>\n%s\n%s    </li>' % (s, _item(a.group('attrs'), a.group('cuerpo'), sangria + 8), s)
        for a in anclas)
    return (
        '{s}<td class="text-center">\n'
        '{s}    <div class="dropdown">\n'
        '{s}        <button class="btn btn-icon" type="button" data-bs-toggle="dropdown"\n'
        '{s}                aria-expanded="false" style="background:none;border:none;">\n'
        '{s}            <i class="fas fa-ellipsis-v"></i>\n'
        '{s}        </button>\n'
        '{s}        <ul class="dropdown-menu dropdown-menu-end">\n'
        '{items}\n'
        '{s}        </ul>\n'
        '{s}    </div>\n'
        '{s}</td>'
    ).format(s=s, items=items)


if __name__ == '__main__':
    total = 0
    rutas = [os.path.join(ADMIN, n) for n in ARCHIVOS] + list(EXTRA)
    for ruta in rutas:
        nombre = os.path.basename(ruta)
        original = io.open(ruta, encoding='utf-8').read()
        texto, n = CELDA.subn(_menu, original)
        if not n:
            print('  {:<22} sin celdas de acciones que convertir'.format(nombre))
            continue
        io.open(ruta, 'w', encoding='utf-8').write(texto)
        total += n
        print('  {:<22} {} menu(s) de acciones'.format(nombre, n))
    print('TOTAL: {}'.format(total))
