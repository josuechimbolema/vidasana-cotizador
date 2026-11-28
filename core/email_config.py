import smtplib
import threading
from email.utils import formataddr
from django.core.mail import get_connection
from django.core.mail.message import EmailMessage
from django.template.loader import get_template

from core.funciones import Dict2Obj
from backcotizador.settings import EMAIL_USE_TLS, EMAIL_HOST, EMAIL_PORT, DEFAULT_FROM_EMAIL, EMAIL_HOST_PASSWORD, \
    BASE_URL_PRODUCCION


def conectar_cuenta():
    conectar = get_connection(use_tls=EMAIL_USE_TLS, host=EMAIL_HOST, port=EMAIL_PORT, username=DEFAULT_FROM_EMAIL,
                              password=EMAIL_HOST_PASSWORD)
    return conectar


class EmailThread(threading.Thread):
    def __init__(self, subject, html_content, recipient_list, recipient_list_cc,
                 adjuntosrender, adjuntossave, coneccion, remitente=None,
                 responder_a=None):
        # El From SIGUE siendo la casilla global: es la unica verificada ante el
        # proveedor de envio, y firmar con el correo del broker haria rebotar el mail o lo
        # mandaria a spam. Lo que cambia es el NOMBRE visible y el Reply-To: el cliente ve
        # a su asesor y, si responde, le responde a el.
        self.remitente = remitente or DEFAULT_FROM_EMAIL
        self.responder_a = responder_a
        self.subject = subject
        self.recipient_list = recipient_list
        self.recipient_list_cc = recipient_list_cc
        self.html_content = html_content
        self.adjuntosrender = adjuntosrender
        self.adjuntossave = adjuntossave
        self.coneccion = coneccion

        threading.Thread.__init__(self)

    def run(self):
        msg = EmailMessage(self.subject, self.html_content, self.remitente,
                           self.recipient_list, bcc=self.recipient_list_cc,
                           reply_to=[self.responder_a] if self.responder_a else None)
        msg.content_subtype = "html"
        if self.adjuntosrender:
            for adjunto in self.adjuntosrender:
                obj = Dict2Obj(adjunto)
                msg.attach(
                    obj.filename,
                    obj.content,
                    adjunto.get("mimetype")
                )
        if self.adjuntossave:
            for adjunto in self.adjuntossave:
                if type(adjunto) is str:
                    msg.attach_file(adjunto)
                else:
                    msg.attach_file(adjunto.file.name)
        try:
            msg.send()
        except smtplib.SMTPServerDisconnected as e:
            print(f"Failed to send email: {e}")


def send_html_mail(subject, html_template, datos, recipient_list, recipient_list_cc, adjuntosrender=None, adjuntossave=None, coneccion=None):
    try:
        if recipient_list.__len__() or recipient_list_cc.__len__():
            template = get_template(html_template)
            datos['BASE_URL_PRODUCCION'] = BASE_URL_PRODUCCION
            # La plantilla base del correo necesita la identidad del sitio y no siempre
            # llega por el contexto de la vista que dispara el envio.
            from seguridad.models import Configuracion
            # La marca del correo es la del BROKER que lo dispara, no la global: quien
            # cotizo en el portal de su asesor tiene que recibir el correo de su asesor.
            # Fuera de un request (cron, comando) no hay empresa y responde la global.
            from core.custom_middleware import get_empresa_actual
            empresa = get_empresa_actual()
            confi = Configuracion.get_instancia(empresa)
            nombre = (getattr(empresa, "nombre", "") or "").strip() or confi.nombre_empresa
            datos.setdefault('nombreempresa', nombre)
            logo = ""
            if empresa is not None and getattr(empresa, "logo", None):
                logo = empresa.logo.url
            elif confi.logo_sistema:
                logo = confi.logo_sistema.url
            datos.setdefault('logo', logo)
            correo_broker = (getattr(empresa, "correo_contacto", "") or "").strip()
            remitente = formataddr((nombre, DEFAULT_FROM_EMAIL)) if nombre else None
            d = datos
            html_content = template.render(d)
            EmailThread(subject, html_content, recipient_list, recipient_list_cc,
                        adjuntosrender, adjuntossave, coneccion,
                        remitente=remitente, responder_a=correo_broker or None).start()
    except Exception as ex:
        print(f"Envio de correos {ex}")