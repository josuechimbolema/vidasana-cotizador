# -*- coding: utf-8 -*-
"""API SIMULADA de Vida Buena para probar la emision en linea en LOCAL.

No toca el proyecto ni la base: es un servidor aparte que responde como la API real
(`cotizador_am/vidabuena/`), con los mismos endpoints y el mismo formato:

    GET  /api/v1/online-issuance/plans     -> {"data": [{id, text}]}
    GET  /api/v1/online-issuance/banks     -> {"data": [{id, text}]}
    GET  /api/v1/online-issuance/disease   -> {"data": [{text, children: [{id, text}]}]}
    POST /api/v1/online-issuance           -> 201 {"data": {issuance_id, quote_id,
    POST /api/v1/issuances                        policy_id, policy_number, status}}

Cada emision creada trae `payment_link`: una pasarela de pago simulada en
    GET  /pagos/<issuance_id>          -> pagina con el resumen y el boton Pagar
    POST /pagos/<issuance_id>/pagar    -> marca la emision como pagada y avisa a VidaSana
                                          (webhook POST /cotizar/webhook/pago/)

Si faltan campos obligatorios responde 422 con `errors`, igual que Laravel, para ver
tambien como se muestra una emision rechazada.

Uso (en una terminal aparte, con el venv activo):
    python scripts/mock_vidabuena.py                 # escucha en http://127.0.0.1:8001
    python scripts/mock_vidabuena.py --fallar        # rechaza todas las emisiones (422)
    python scripts/mock_vidabuena.py --token ABC     # exige "Authorization: Bearer ABC"
"""
import argparse
import os
import json
import re
import time
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PLANES = [
    {'id': '9001', 'text': 'DEMO SALUD ANDINA ESENCIAL'},
    {'id': '9002', 'text': 'DEMO SALUD ANDINA INTEGRAL'},
    {'id': '9003', 'text': 'DEMO VIDA PLENA CLASICO'},
    {'id': '9004', 'text': 'DEMO VIDA PLENA PREMIUM'},
    {'id': '9005', 'text': 'DEMO MEDICUIDAR BASE'},
    {'id': '9006', 'text': 'DEMO MEDICUIDAR SUPERIOR'},
    {'id': '9007', 'text': 'DEMO BIENESTAR TOTAL JOVEN'},
    {'id': '9008', 'text': 'DEMO BIENESTAR TOTAL ORO'},
]

BANCOS = [
    {'id': '1', 'text': 'BANCO PICHINCHA'},
    {'id': '2', 'text': 'BANCO DEL PACIFICO'},
    {'id': '3', 'text': 'BANCO GUAYAQUIL'},
    {'id': '4', 'text': 'PRODUBANCO'},
    {'id': '5', 'text': 'BANCO INTERNACIONAL'},
    {'id': '6', 'text': 'BANCO BOLIVARIANO'},
]

ENFERMEDADES = [
    {'text': 'ENFERMEDADES ENDOCRINAS, NUTRICIONALES Y METABOLICAS', 'children': [
        {'id': 1101, 'text': 'E10 DIABETES MELLITUS TIPO 1'},
        {'id': 1102, 'text': 'E11 DIABETES MELLITUS TIPO 2'},
        {'id': 1103, 'text': 'E03 HIPOTIROIDISMO'},
    ]},
    {'text': 'ENFERMEDADES DEL SISTEMA CIRCULATORIO', 'children': [
        {'id': 1201, 'text': 'I10 HIPERTENSION ESENCIAL (PRIMARIA)'},
        {'id': 1202, 'text': 'I20 ANGINA DE PECHO'},
    ]},
    {'text': 'ENFERMEDADES DEL SISTEMA RESPIRATORIO', 'children': [
        {'id': 1301, 'text': 'J45 ASMA'},
        {'id': 1302, 'text': 'J30 RINITIS ALERGICA'},
    ]},
]

# Campos que la emision simulada exige (claves con corchetes, como llegan del multipart).
REQUERIDOS = [
    'contractor[identification_number]', 'contractor[name]', 'contractor[lastname]',
    'contractor[birthdate]', 'contractor[email]', 'plan[plan_id]',
]

_CAMPO = re.compile(rb'name="([^"]+)"\r\n\r\n(.*?)\r\n--', re.DOTALL)


def campos_multipart(cuerpo):
    """Campos de texto de un multipart/form-data (los archivos se ignoran)."""
    return {k.decode('utf-8', 'replace'): v.decode('utf-8', 'replace').strip()
            for k, v in _CAMPO.findall(cuerpo or b'')}


LEGIBLE = {
    'CREDIT_CARD': 'Tarjeta de credito', 'DEBIT_CARD': 'Tarjeta de debito',
    'BANK_ACCOUNT': 'Debito bancario', 'CASH': 'Efectivo',
    'MONTHLY': 'Mensual', 'QUARTERLY': 'Trimestral', 'SEMIANNUAL': 'Semestral',
    'SEMESTRAL': 'Semestral', 'ANNUAL': 'Anual', 'YEARLY': 'Anual',
}
NOMBRE_PLAN = {p['id']: p['text'].title() for p in PLANES}


def notificar_pago(server, issuance_id, em):
    """Webhook a VidaSana: avisa que la emision quedo pagada. Devuelve (ok, detalle)."""
    if not server.webhook:
        return False, 'webhook desactivado'
    cuerpo = json.dumps({'issuance_id': issuance_id, 'policy_number': em['policy_number'],
                         'status': 'PAID', 'paid_at': em['pagado']}).encode('utf-8')
    extra = {'Host': server.webhook_host} if getattr(server, 'webhook_host', '') else {}
    req = urllib.request.Request(server.webhook, data=cuerpo, method='POST', headers={**extra,
        'Content-Type': 'application/json',
        'Authorization': f'Bearer {server.token_webhook}'})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return True, f'HTTP {r.status}'
    except urllib.error.HTTPError as ex:
        return False, f'HTTP {ex.code}: {ex.read()[:200].decode("utf-8", "replace")}'
    except Exception as ex:
        return False, str(ex)


PAGINA = '''<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Pago simulado</title>
<style>body{{font-family:Segoe UI,Arial,sans-serif;background:#eef2f7;margin:0;padding:40px 16px;color:#1d3557}}
.c{{max-width:460px;margin:auto;background:#fff;border-radius:16px;padding:28px;box-shadow:0 8px 30px #0002}}
h1{{font-size:20px;margin:0 0 4px}} .t{{color:#6b7c93;font-size:13px;margin-bottom:20px}}
.f{{display:flex;justify-content:space-between;padding:8px 0;border-bottom:1px solid #eef}}
.k{{color:#6b7c93}} button{{width:100%;margin-top:22px;padding:14px;border:0;border-radius:30px;
background:#e8912d;color:#fff;font-size:16px;font-weight:600;cursor:pointer}}
.ok{{background:#e6f7ee;color:#137a43;padding:14px;border-radius:10px;margin-top:20px;text-align:center;font-weight:600}}
.aviso{{font-size:12px;color:#8a94a6;margin-top:18px;text-align:center}}</style></head>
<body><div class="c"><h1>Pasarela de pago</h1><div class="t">Vida Buena &middot; SIMULACION para pruebas</div>
{filas}{accion}<div class="aviso">Ningun cobro es real: esta pagina la sirve el mock local.</div></div></body></html>'''


def _fila(k, v):
    return f'<div class="f"><span class="k">{k}</span><b>{v}</b></div>'


class Handler(BaseHTTPRequestHandler):
    server_version = 'MockVidaBuena/1.0'

    def _html(self, status, html):
        data = html.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _pagina_pago(self, issuance_id):
        em = self.server.emisiones.get(issuance_id)
        if em is None:
            return self._html(404, PAGINA.format(
                filas=_fila('Emision', issuance_id),
                accion='<div class="ok" style="background:#fdecec;color:#b42318">'
                       'No existe esa emision (el mock se reinicio?)</div>'))
        filas = ''.join(_fila(k, v) for k, v in (
            ('Poliza', em['policy_number']), ('Contratante', em['nombre']),
            ('Identificacion', em['identificacion']),
            ('Plan', NOMBRE_PLAN.get(em['plan'], em['plan'])),
            ('Forma de pago', LEGIBLE.get(em['pago'], em['pago'])),
            ('Periodo', LEGIBLE.get(em['periodo'], em['periodo']))))
        if em['pagado']:
            aviso = ('VidaSana notificado &#10003;' if em.get('notificado')
                     else f'VidaSana NO notificado: {em.get("detalle_webhook", "")}')
            accion = (f'<div class="ok">Pago aprobado &#10003;<br><small>{em["pagado"]}</small>'
                      f'<br><small>{aviso}</small></div>')
        else:
            accion = (f'<form method="post" action="/pagos/{issuance_id}/pagar">'
                      '<button type="submit">Pagar ahora</button></form>')
        return self._html(200, PAGINA.format(filas=filas, accion=accion))

    def _json(self, status, body):
        data = json.dumps(body, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _autorizado(self):
        token = self.server.token
        if not token:
            return True
        return (self.headers.get('Authorization') or '') == f'Bearer {token}'

    def do_GET(self):
        url = urlparse(self.path)
        ruta = url.path.rstrip('/')
        if ruta.startswith('/pagos/'):
            return self._pagina_pago(ruta.split('/')[2])
        if not self._autorizado():
            return self._json(401, {'message': 'Unauthenticated.'})
        if ruta.endswith('/online-issuance/plans'):
            return self._json(200, {'data': PLANES})
        if ruta.endswith('/online-issuance/banks'):
            return self._json(200, {'data': BANCOS})
        if ruta.endswith('/online-issuance/disease'):
            q = (parse_qs(url.query).get('filter[search]') or [''])[0].strip().upper()
            grupos = []
            for g in ENFERMEDADES:
                hijos = [h for h in g['children'] if q in h['text'].upper()]
                if hijos:
                    grupos.append({'text': g['text'], 'children': hijos})
            return self._json(200, {'data': grupos})
        return self._json(404, {'message': f'Ruta no simulada: {url.path}'})

    def _endoso(self, issuance_id, campos):
        """POST /api/v1/issuances/<id>/endorsements: cambio de plan de una poliza emitida."""
        errores = {}
        plan_id = campos.get('plan_id', '')
        if not plan_id:
            errores['plan_id'] = ['El campo plan_id es obligatorio.']
        elif plan_id not in NOMBRE_PLAN:
            errores['plan_id'] = [f'El plan {plan_id} no existe.']
        if not campos.get('effective_date'):
            errores['effective_date'] = ['El campo effective_date es obligatorio.']
        if self.server.fallar:
            errores['plan_id'] = ['Rechazo simulado (mock iniciado con --fallar).']
        if errores:
            print(f'  [422] endoso rechazado: emision {issuance_id} -> {list(errores)}')
            return self._json(422, {'message': next(iter(errores.values()))[0], 'errors': errores})

        self.server.contador += 1
        endoso = f'END-{self.server.contador}'
        em = self.server.emisiones.get(issuance_id)
        if em is not None:
            em['plan'] = plan_id
        print(f"  [201] endoso {endoso}: emision {issuance_id} -> plan {plan_id} "
              f"desde {campos['effective_date']}")
        return self._json(201, {'message': 'Endoso aplicado (simulado).', 'data': {
            'endorsement_id': endoso,
            'issuance_id': issuance_id,
            'policy_number': campos.get('policy_number', ''),
            'plan_id': plan_id,
            'effective_date': campos['effective_date'],
            'status': 'ENDORSED',
        }})

    def do_POST(self):
        ruta = urlparse(self.path).path.rstrip('/')
        if ruta.startswith('/pagos/') and ruta.endswith('/pagar'):
            issuance_id = ruta.split('/')[2]
            em = self.server.emisiones.get(issuance_id)
            if em is not None and not em['pagado']:
                em['pagado'] = datetime.now().strftime('%d/%m/%Y %H:%M')
                ok, detalle = notificar_pago(self.server, issuance_id, em)
                em['notificado'], em['detalle_webhook'] = ok, detalle
                print(f"  [PAGO] poliza {em['policy_number']} pagada | webhook: "
                      f"{'OK' if ok else 'FALLO'} ({detalle})")
            return self._pagina_pago(issuance_id)
        if not self._autorizado():
            return self._json(401, {'message': 'Unauthenticated.'})
        es_endoso = ruta.endswith('/endorsements')
        if not (es_endoso or ruta.endswith('/online-issuance') or ruta.endswith('/issuances')):
            return self._json(404, {'message': f'Ruta no simulada: {ruta}'})

        largo = int(self.headers.get('Content-Length') or 0)
        cuerpo = self.rfile.read(largo)
        # Sin archivos adjuntos, `requests` NO manda multipart sino urlencoded.
        if 'multipart/form-data' in (self.headers.get('Content-Type') or ''):
            campos = campos_multipart(cuerpo)
        else:
            campos = {k: (v[0] or '').strip() for k, v in parse_qs(
                cuerpo.decode('utf-8', 'replace'), keep_blank_values=True).items()}

        if es_endoso:
            return self._endoso(ruta.split('/')[-2], campos)

        errores = {}
        for clave in REQUERIDOS:
            if not campos.get(clave):
                punto = clave.replace('[', '.').replace(']', '')
                errores[punto] = [f'El campo {punto} es obligatorio.']
        if campos.get('accept_terms') not in ('1', 'true'):
            errores['accept_terms'] = ['Debe aceptar los terminos y condiciones.']
        if self.server.fallar:
            errores['plan.plan_id'] = ['Rechazo simulado (mock iniciado con --fallar).']

        nombre = f"{campos.get('contractor[name]', '')} {campos.get('contractor[lastname]', '')}".strip()
        if errores:
            primero = next(iter(errores.values()))[0]
            extra = len(errores) - 1
            mensaje = primero + (f' (and {extra} more error{"s" if extra > 1 else ""})' if extra else '')
            print(f'  [422] emision rechazada: {nombre or "(sin nombre)"} -> {list(errores)}')
            return self._json(422, {'message': mensaje, 'errors': errores})

        self.server.contador += 1
        n = self.server.contador
        anio = datetime.now().year
        datos = {
            'issuance_id': str(n),
            'quote_id': f'Q{n}',
            'policy_id': f'P{n}',
            'policy_number': f'VB-DEMO-{anio}-{n}',
            'status': 'ISSUED',
        }
        datos['payment_link'] = f"{self.server.url_publica}/pagos/{datos['issuance_id']}"
        self.server.emisiones[datos['issuance_id']] = {
            'policy_number': datos['policy_number'], 'nombre': nombre,
            'identificacion': campos.get('contractor[identification_number]', ''),
            'plan': campos.get('plan[plan_id]', ''),
            'pago': campos.get('payment[payment_type]', '') or '-',
            'periodo': campos.get('payment[payment_period]', '') or '-',
            'pagado': '',
        }
        print(f"  [201] emision creada: {nombre} | plan {campos.get('plan[plan_id]')} "
              f"| poliza {datos['policy_number']}")
        return self._json(201, {'message': 'Emision creada (simulada).', 'data': datos})

    def log_message(self, formato, *args):
        print(f'{self.address_string()} - {formato % args}')


def main():
    p = argparse.ArgumentParser(description='API simulada de Vida Buena')
    p.add_argument('--port', type=int, default=8001)
    p.add_argument('--token', default='', help='Si se da, exige este Bearer token')
    p.add_argument('--fallar', action='store_true', help='Rechaza todas las emisiones (422)')
    p.add_argument('--webhook', default=os.environ.get('MOCK_WEBHOOK', 'http://127.0.0.1:8000/cotizar/webhook/pago/'),
                   help='URL de VidaSana que recibe el aviso de pago')
    # Para Docker: escuchar en todas las interfaces, armar el link de pago con la URL que
    # ve el navegador y mandar el webhook con un Host que Django acepte (ALLOWED_HOSTS).
    p.add_argument('--bind', default=os.environ.get('MOCK_BIND', '127.0.0.1'),
                   help='Interfaz donde escucha (0.0.0.0 dentro de Docker)')
    p.add_argument('--url-publica', default=os.environ.get('MOCK_URL_PUBLICA', ''),
                   help='URL base del link de pago que abre el cliente (por defecto http://127.0.0.1:<puerto>)')
    p.add_argument('--webhook-host', default=os.environ.get('MOCK_WEBHOOK_HOST', ''),
                   help='Cabecera Host del webhook (en Docker: localhost)')
    p.add_argument('--sin-webhook', action='store_true', help='No avisa a VidaSana al pagar')
    args = p.parse_args()

    servidor = ThreadingHTTPServer((args.bind, args.port), Handler)
    servidor.url_publica = (args.url_publica or f'http://127.0.0.1:{args.port}').rstrip('/')
    servidor.webhook_host = args.webhook_host
    servidor.token = args.token
    servidor.fallar = args.fallar
    # Arranca desde la hora actual: los numeros no se repiten aunque se reinicie el mock.
    servidor.contador = int(time.time()) - 1_700_000_000
    servidor.webhook = '' if args.sin_webhook else args.webhook
    servidor.token_webhook = args.token or 'demo-token-local'
    servidor.emisiones = {}
    print(f'Mock Vida Buena escuchando en http://{args.bind}:{args.port}  (Ctrl+C para salir)')
    print(f'  links de pago: {servidor.url_publica}/pagos/<id>')
    print(f"  token: {'exigido' if args.token else 'cualquiera'} | modo: "
          f"{'RECHAZA todo' if args.fallar else 'normal'}")
    print(f"  webhook de pago: {servidor.webhook or 'desactivado'}")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print('\nMock detenido.')


if __name__ == '__main__':
    main()
