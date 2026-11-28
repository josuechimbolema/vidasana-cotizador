import logging
import re

# Tapa credenciales en el TEXTO de un log (además de & corta en comillas y espacios):
# oculta el valor de wstoken/token/password/apikey/key= venga de donde venga.
_RE_CRED = re.compile(r'((?:wstoken|token|password|apikey|api_key|key)=)[^&\s"\']+', re.IGNORECASE)


class ScrubCredentialsFilter(logging.Filter):
    """Tapa credenciales tipo `?wstoken=...` en cualquier registro antes de escribirlo.

    Defensa en profundidad: una excepción de red de `requests` reconstruye la URL final con el
    token en el mensaje, y basta un `logger.warning('%s', exc)` para dejarlo en claro en el
    archivo. Este filtro cubre todos esos sitios de una sola vez, incluidos los que se agreguen
    después. No filtra nada (siempre devuelve True); solo reescribe el mensaje si hace falta.
    """

    def filter(self, record):
        try:
            mensaje = record.getMessage()
        except Exception:
            return True
        bajo = mensaje.lower()
        if 'token=' in bajo or 'key=' in bajo or 'password=' in bajo:
            record.msg = _RE_CRED.sub(r'\1***', mensaje)
            record.args = ()
        return True
