# -*- coding: utf-8 -*-
"""Contrato personalizado de asistencia médica (PDF).

Se genera con los datos de la cotización y, si ya existe, de la emisión:
  * antes de emitir: para que el cliente lo LEA antes de aceptar;
  * después de emitir: con el número de póliza, en la página de la póliza y en el correo.

Estructura (como un contrato real):
  Portada · Parte I Condiciones particulares · Parte II Condiciones generales
  (cláusulas numeradas) · Firmas · Anexo A Coberturas · Anexo B Declaraciones.

Las condiciones (vigencia, permanencia para cambiar de plan, carencias, plazos de
reclamo...) viven en CONDICIONES, un solo lugar para ajustarlas por aseguradora.
Mientras sean de ejemplo, el PDF se marca como DOCUMENTO DE PRUEBA: el contrato con
validez legal lo emite la aseguradora.
"""
import hashlib
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

# ── Condiciones por aseguradora ───────────────────────────────────────────────
# Clave: nombre de la aseguradora tal como está en el catálogo. '__default__' aplica
# a cualquiera que no tenga las suyas. `es_demo=True` marca el PDF como de prueba.
CONDICIONES = {
    '__default__': {
        'es_demo': True,
        'vigencia_meses': 12,
        'renovacion': 'automática al vencer, salvo aviso del contratante con 30 días de anticipación',
        'permanencia_cambio_meses': 6,
        'carencia_general_dias': 30,
        'carencia_maternidad_dias': 300,
        'carencia_preexistencias_dias': 365,
        'periodo_gracia_dias': 30,
        'aviso_cancelacion_dias': 30,
        'plazo_presentar_reclamo_dias': 90,
        'plazo_pago_reembolso_dias': 30,
        'edad_maxima_hijos': 24,
        'ambito': 'territorio de la República del Ecuador',
        'exclusiones': [
            'Tratamientos estéticos o cosméticos sin causa médica que los justifique.',
            'Enfermedades o lesiones preexistentes no declaradas al contratar.',
            'Lesiones causadas intencionalmente por el propio asegurado.',
            'Tratamientos experimentales o no reconocidos por la autoridad sanitaria nacional.',
            'Atenciones fuera del ámbito geográfico del plan, salvo emergencias.',
            'Lesiones derivadas de la participación en actos delictivos, riñas o deportes '
            'profesionales de alto riesgo.',
            'Gastos no relacionados con la atención médica, como transporte particular, '
            'alimentación de acompañantes o artículos de uso personal.',
        ],
    },

    # Cada aseguradora cambia solo lo que la diferencia; el resto sale de '__default__'.
    # `exclusiones_extra` se suma a las exclusiones generales.
    'DEMO Salud Andina': {
        # Condiciones estándar del mercado: usa los valores por defecto.
        'exclusiones_extra': [
            'Tratamientos de fertilidad y reproducción asistida.',
        ],
    },
    'DEMO Vida Plena': {
        'carencia_maternidad_dias': 280,
        'periodo_gracia_dias': 20,
        'plazo_presentar_reclamo_dias': 60,
        'exclusiones_extra': [
            'Tratamientos de fertilidad y reproducción asistida.',
            'Lentes, audífonos y prótesis no quirúrgicas.',
        ],
    },
    'DEMO Medicuidar': {
        # Plan económico: condiciones más estrictas a cambio de una prima menor.
        'carencia_general_dias': 60,
        'carencia_maternidad_dias': 365,
        'carencia_preexistencias_dias': 540,
        'periodo_gracia_dias': 15,
        'plazo_presentar_reclamo_dias': 60,
        'plazo_pago_reembolso_dias': 45,
        'permanencia_cambio_meses': 12,
        'edad_maxima_hijos': 21,
        'exclusiones_extra': [
            'Tratamientos de fertilidad y reproducción asistida.',
            'Lentes, audífonos y prótesis no quirúrgicas.',
            'Atenciones en prestadores fuera de la red, salvo emergencias.',
        ],
    },
    'DEMO Bienestar Total': {
        # Plan premium: carencias cortas, reembolso rápido y emergencias en el exterior.
        'carencia_general_dias': 15,
        'carencia_maternidad_dias': 270,
        'carencia_preexistencias_dias': 300,
        'periodo_gracia_dias': 45,
        'plazo_presentar_reclamo_dias': 120,
        'plazo_pago_reembolso_dias': 15,
        'permanencia_cambio_meses': 3,
        'edad_maxima_hijos': 25,
        'ambito': 'territorio de la República del Ecuador y emergencias médicas en el exterior',
    },
}


def condiciones_de(aseguradora):
    base = dict(CONDICIONES['__default__'])
    propias = CONDICIONES.get(getattr(aseguradora, 'nombre', ''), {})
    base.update({k: v for k, v in propias.items() if k != 'exclusiones_extra'})
    base['exclusiones'] = list(base['exclusiones']) + list(propias.get('exclusiones_extra', []))
    return base


def _sumar_meses(fecha, meses):
    mes = fecha.month - 1 + meses
    anio = fecha.year + mes // 12
    mes = mes % 12 + 1
    dias_mes = [31, 29 if anio % 4 == 0 and (anio % 100 != 0 or anio % 400 == 0) else 28,
                31, 30, 31, 30, 31, 31, 30, 31, 30, 31][mes - 1]
    return date(anio, mes, min(fecha.day, dias_mes))


# ── Montos en letras (como en los contratos formales) ─────────────────────────
_HASTA_29 = ['CERO', 'UNO', 'DOS', 'TRES', 'CUATRO', 'CINCO', 'SEIS', 'SIETE', 'OCHO',
             'NUEVE', 'DIEZ', 'ONCE', 'DOCE', 'TRECE', 'CATORCE', 'QUINCE', 'DIECISÉIS',
             'DIECISIETE', 'DIECIOCHO', 'DIECINUEVE', 'VEINTE', 'VEINTIUNO', 'VEINTIDÓS',
             'VEINTITRÉS', 'VEINTICUATRO', 'VEINTICINCO', 'VEINTISÉIS', 'VEINTISIETE',
             'VEINTIOCHO', 'VEINTINUEVE']
_DECENAS = {3: 'TREINTA', 4: 'CUARENTA', 5: 'CINCUENTA', 6: 'SESENTA', 7: 'SETENTA',
            8: 'OCHENTA', 9: 'NOVENTA'}
_CENTENAS = ['', 'CIENTO', 'DOSCIENTOS', 'TRESCIENTOS', 'CUATROCIENTOS', 'QUINIENTOS',
             'SEISCIENTOS', 'SETECIENTOS', 'OCHOCIENTOS', 'NOVECIENTOS']


def _menor_mil(n):
    if n == 0:
        return ''
    if n == 100:
        return 'CIEN'
    c, r = divmod(n, 100)
    partes = [_CENTENAS[c]] if c else []
    if r:
        if r < 30:
            partes.append(_HASTA_29[r])
        else:
            d, u = divmod(r, 10)
            partes.append(_DECENAS[d] + (' Y ' + _HASTA_29[u] if u else ''))
    return ' '.join(partes)


def _apocopar(texto):
    """Delante de MIL/MILLONES: 'VEINTIUNO' -> 'VEINTIÚN', '... UNO' -> '... UN'."""
    if texto.endswith('VEINTIUNO'):
        return texto[:-9] + 'VEINTIÚN'
    if texto.endswith('UNO'):
        return texto[:-3] + 'UN'
    return texto


def numero_a_letras(n):
    n = int(n)
    if n == 0:
        return 'CERO'
    millones, resto = divmod(n, 1_000_000)
    miles, unidades = divmod(resto, 1000)
    partes = []
    if millones:
        partes.append('UN MILLÓN' if millones == 1 else _apocopar(_menor_mil(millones)) + ' MILLONES')
    if miles:
        partes.append('MIL' if miles == 1 else _apocopar(_menor_mil(miles)) + ' MIL')
    if unidades:
        partes.append(_menor_mil(unidades))
    return ' '.join(partes)


def monto_en_letras(valor):
    valor = Decimal(str(valor or 0)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    enteros = int(valor)
    centavos = int((valor - enteros) * 100)
    return f'{numero_a_letras(enteros)} CON {centavos:02d}/100 DÓLARES DE LOS ESTADOS UNIDOS DE AMÉRICA'


def _logo_uri(objeto):
    """Ruta local del logo como file:// para WeasyPrint (sin pedirlo por HTTP)."""
    logo = getattr(objeto, 'logo', None)
    if not logo:
        return ''
    try:
        ruta = Path(logo.path)
        return ruta.as_uri() if ruta.exists() else ''
    except Exception:
        return ''


def _hex_a_rgb(color):
    color = (color or '').strip().lstrip('#')
    if len(color) == 3:
        color = ''.join(ch * 2 for ch in color)
    try:
        return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))
    except (ValueError, IndexError):
        return None


def _mezclar(rgb, con, proporcion):
    r = tuple(round(a + (b - a) * proporcion) for a, b in zip(rgb, con))
    return '#{:02x}{:02x}{:02x}'.format(*r)


def colores_de(aseguradora):
    """Paleta del contrato a partir del color de la aseguradora (color_primario)."""
    rgb = _hex_a_rgb(getattr(aseguradora, 'color_primario', '')) or (15, 42, 71)
    negro, blanco = (0, 0, 0), (255, 255, 255)
    return {
        'base': _mezclar(rgb, negro, 0),
        'oscuro': _mezclar(rgb, negro, 0.30),     # títulos y textos de marca
        'portada': _mezclar(rgb, negro, 0.40),    # fondo de la portada
        'linea': _mezclar(rgb, blanco, 0.70),     # bordes de tablas
        'suave': _mezclar(rgb, blanco, 0.86),     # encabezados de tablas
        'muy_suave': _mezclar(rgb, blanco, 0.95), # celdas de etiqueta
    }


def _codigo_verificacion(*partes):
    huella = hashlib.sha256('|'.join(str(p) for p in partes).encode('utf-8')).hexdigest()[:12].upper()
    return '-'.join(huella[i:i + 4] for i in range(0, 12, 4))


def contexto_contrato(cp, emision=None):
    """Todo lo que lleva el contrato, a partir del plan cotizado (y la emisión si existe)."""
    from cotizador_am.funciones_cotizador_am import _datos_plan, _info_asesor_de_empresa
    from cotizador_am.funciones_presentacion import coberturas_agrupadas
    from cotizador_am.view_emitir_cliente import PAGO_LEGIBLE, _presentacion_plan

    cot = cp.cotizacion
    cond = condiciones_de(cp.aseguradora)
    presentacion = _presentacion_plan(cp)

    inicio = emision.fecha_registro.date() if emision is not None and emision.fecha_registro else date.today()
    fin = _sumar_meses(inicio, cond['vigencia_meses']) - timedelta(days=1)
    cambio_desde = _sumar_meses(inicio, cond['permanencia_cambio_meses'])

    pago = []
    if emision is not None:
        for etiqueta, valor in (('Forma de pago', emision.payment_type),
                                ('Frecuencia', emision.payment_period),
                                ('Medio', emision.payment_method)):
            if valor:
                pago.append((etiqueta, PAGO_LEGIBLE.get(valor, valor)))

    total_mensual = presentacion['total_mensual'] or 0
    total_anual = Decimal(str(total_mensual)) * 12
    numero_poliza = (emision.policy_number if emision is not None and emision.policy_number
                     else 'Por asignar al emitir')

    return {
        'cond': cond,
        'es_demo': cond['es_demo'],
        'empresa': cot.empresa,
        'asesor_info': _info_asesor_de_empresa(cot.empresa, getattr(cot, 'asesor', None)),
        'cotizacion': cot,
        'cliente': cot.cliente,
        'emision': emision,
        'emitida': emision is not None and bool(emision.policy_number),
        'numero_poliza': numero_poliza,
        'aseguradora': cp.aseguradora,
        'logo_aseguradora': _logo_uri(cp.aseguradora),
        'c': colores_de(cp.aseguradora),
        'plan': cp.plan,
        'plan_dental': cp.plan_dental,
        'datos_plan': _datos_plan(cp.plan),
        'coberturas': coberturas_agrupadas(cp.plan, cp.plan_dental),
        'personas': presentacion['personas'],
        'es_grupo': presentacion['es_grupo'],
        'total_mensual': total_mensual,
        'total_anual': total_anual,
        'total_mensual_letras': monto_en_letras(total_mensual),
        'total_anual_letras': monto_en_letras(total_anual),
        'pago': pago,
        'inicio': inicio,
        'fin': fin,
        'cambio_desde': cambio_desde,
        'renovacion_fecha': fin + timedelta(days=1),
        'hoy': date.today(),
        'codigo_verificacion': _codigo_verificacion(
            numero_poliza, cot.numero_cotizacion, getattr(cot.cliente, 'documento', ''),
            inicio, total_mensual),
    }


def generar_contrato_pdf(request, cp, emision=None):
    from core.weasyprint import WeasyPrintPdf

    nombre = 'contrato-{}.pdf'.format(
        (emision.policy_number if emision is not None and emision.policy_number
         else cp.cotizacion.numero_cotizacion) or 'vidasana').lower()
    pdf = WeasyPrintPdf(
        base_url=request.build_absolute_uri('/') if request is not None else 'http://127.0.0.1:8000/',
        template_name='cotizador_am/contrato.html',
        context=contexto_contrato(cp, emision),
        filename=nombre,
        stylesheets=[],
        attachment=False,
    )
    return pdf.rendered_content, nombre
