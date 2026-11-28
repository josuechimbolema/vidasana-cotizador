"""Preparación de una empresa recién creada.

Equivale a lo que en mgaseguros hacía `tenant.creacion_background`: allá crear un
tenant significaba crear y migrar un schema de Postgres, un proceso lento que tenía
que ir a un hilo aparte. Acá la empresa es UNA fila y el alta es inmediata, así que
al hilo va solo lo que puede tardar o fallar sin que el operador deba esperar:
habilitar las aseguradoras y avisar por notificación.

La empresa se da de alta desde el módulo Empresas; la ficha del cliente solo la
muestra (`empresa_de_usuario`).
"""
import logging
import threading

logger = logging.getLogger(__name__)


def empresa_de_usuario(usuario):
    from seguridad.models import Empresa
    return Empresa.objects.filter(usuario=usuario).select_related('ciudad').first()


def preparar_empresa_en_background(empresa, aviso_a=None):
    """Habilita las aseguradoras y notifica, sin bloquear la respuesta."""
    empresa_id = empresa.pk
    aviso_id = getattr(aviso_a, 'pk', None)
    try:
        hilo = threading.Thread(
            target=_preparar, args=(empresa_id, aviso_id, True), daemon=True)
        hilo.start()
    except Exception:
        logger.exception('No se pudo lanzar la preparación de la empresa %s', empresa_id)
        _preparar(empresa_id, aviso_id)


def _preparar(empresa_id, aviso_id=None, en_hilo=False):
    from seguridad.models import Empresa
    try:
        empresa = Empresa.objects.filter(pk=empresa_id).first()
        if empresa is None:
            return
        habilitadas = _habilitar_aseguradoras(empresa)
        _crear_configuracion_ia(empresa)
        _crear_memoria_rag(empresa)
        _notificar(empresa, habilitadas, aviso_id)
    except Exception:
        logger.exception('Falló la preparación de la empresa %s', empresa_id)
    finally:
        # Un hilo abre SU propia conexión a Postgres y Django no la cierra solo:
        # sin esto queda colgada hasta que el proceso muera (y en los tests
        # impide borrar la base de prueba).
        if en_hilo:
            from django.db import connection
            connection.close()


def _crear_memoria_rag(empresa):
    """Le deja al broker nuevo su MEMORIA propia (RAG de empresa), vacia.

    El asistente consulta tres bases a la vez y se complementan: el catalogo de la
    aseguradora dice QUE cubre el plan, la memoria del broker dice COMO se trabaja con
    el —sus horarios, sus formas de pago, sus promociones— y el RAG general aporta lo
    que otros clientes marcaron como util.

    Sin la fila, esa memoria habia que darla de alta a mano y en la practica ningun
    broker la tenia. Nace VACIA: existe para que se le puedan cargar documentos, y
    hasta que tenga contenido no aporta nada ni estorba —`tiene_rag()` da False y el
    asistente simplemente la saltea. Nunca lanza: que falle esto no puede dejar a
    medias la preparacion del tenant.
    """
    try:
        from ia.rag.espacios import RAMO_AM, SCOPE_EMPRESA, path_espacio
        from ia.models import RagAseguradora
        _fila, creada = RagAseguradora.objects.get_or_create(
            empresa=empresa, es_general=False, aseguradora=None,
            defaults={'vectorstore_path': path_espacio(RAMO_AM, SCOPE_EMPRESA, empresa.pk)})
        return creada
    except Exception:
        logger.exception("No se pudo crear la memoria RAG de la empresa %s",
                         getattr(empresa, "pk", None))
        return False


def _crear_configuracion_ia(empresa):
    """Le deja al broker nuevo su fila de configuracion del asistente, APAGADA.

    Sin la fila, la empresa no aparece en «Asistente por empresa» y encenderle la IA
    obligaba a darla de alta a mano. Nace apagada y sin llave propia: al encenderla
    responde con la llave global del chatbot (IA del sistema). Nunca lanza — que
    falle esto no puede dejar a medias la preparacion del tenant.
    """
    try:
        from ia.models import ConfiguracionIAEmpresa
        _fila, creada = ConfiguracionIAEmpresa.todos.get_or_create(
            empresa=empresa, defaults={"activo": False})
        return creada
    except Exception:
        logger.exception("No se pudo crear la configuracion de IA de la empresa %s",
                         getattr(empresa, "pk", None))
        return False


def _habilitar_aseguradoras(empresa):
    """Le deja a la empresa nueva las aseguradoras AM activas del catálogo."""
    from cotizador_am.models import AseguradoraAM, AseguradoraEmpresaAM
    habilitadas = 0
    for aseguradora in AseguradoraAM.objects.filter(status=True):
        _fila, creada = AseguradoraEmpresaAM.todos.get_or_create(
            empresa=empresa, aseguradora=aseguradora,
            defaults={'habilitada': True})
        habilitadas += 1 if creada else 0
    return habilitadas


def _notificar(empresa, habilitadas, aviso_id=None):
    from autenticacion.models import Usuario
    from core.funciones import notificacion

    destinatarios = []
    if empresa.usuario_id:
        destinatarios.append(empresa.usuario_id)
    if aviso_id and aviso_id not in destinatarios:
        destinatarios.append(aviso_id)

    mensaje = ('La empresa «{}» quedó lista en {} con {} aseguradora(s) '
               'habilitada(s).').format(empresa.nombre, empresa.host, habilitadas)
    for uid in destinatarios:
        usuario = Usuario.objects.filter(pk=uid).first()
        if usuario is None:
            continue
        try:
            notificacion('Empresa lista', mensaje, usuario, '/seguridad/tenants/', 2)
        except Exception:
            logger.exception('No se pudo notificar a %s la empresa %s',
                             usuario.username, empresa.pk)


# ─────────────── Tenant del asesor ───────────────
# En mgaseguros el tenant del asesor se generaba al guardar el usuario con
# `es_broker` + `usa_cotizador` en SI, y la ficha tenía un botón "Reparar entorno"
# para los que quedaban a medias. Aquí el tenant de un asesor ES su `Empresa`, con
# él como dueño, y se resuelve por el subdominio que sale de su nombre de usuario.

def dominio_de_username(username):
    from django.conf import settings
    from core.validadores import etiqueta_dns_desde
    base = (getattr(settings, 'DOMINIO_GENERAL', '') or '').strip().lower()
    etiqueta = etiqueta_dns_desde(username)
    if not base or not etiqueta:
        return ''
    protocolo = 'https' if getattr(settings, 'USE_SSL', False) else 'http'
    return '{}://{}.{}'.format(protocolo, etiqueta, base)


def estado_tenant(usuario):
    """{tiene, empresa, link, motivo} — para el badge y el link del listado."""
    from seguridad.models import Empresa
    info = {'tiene': False, 'empresa': None, 'link': '', 'motivo': ''}
    if usuario is None:
        return info
    empresa = Empresa.objects.filter(usuario=usuario).first()
    if empresa is None:
        info['motivo'] = 'Sin tenant generado'
        return info
    info.update({'tiene': True, 'empresa': empresa,
                 'link': dominio_de_username(empresa.subdominio or subdominio_de(usuario))})
    if not empresa.activa:
        info['motivo'] = 'Tenant inactivo'
    return info


def subdominio_de(usuario):
    """Etiqueta de host del entorno de este usuario.

    NO es el username tal cual: un nombre como `demo_mlopez` produce un host que
    Django rechaza con `DisallowedHost` (el guion bajo no es valido en un dominio),
    y el entorno queda inalcanzable. Se normaliza a una etiqueta DNS valida.
    """
    from core.validadores import etiqueta_dns_desde
    return etiqueta_dns_desde(getattr(usuario, 'username', '') or '')


def puede_generar_tenant(usuario):
    """(bool, motivo) — si a este asesor se le puede generar el entorno."""
    from seguridad.models import Empresa
    if usuario is None:
        return False, 'Usuario inexistente.'
    if Empresa.objects.filter(usuario=usuario).exists():
        return False, 'Este asesor ya tiene su entorno generado.'
    etiqueta = subdominio_de(usuario)
    if not etiqueta:
        return False, ('Del nombre de usuario "{}" no sale un subdominio válido: '
                       'use letras, números o guiones medios.').format(
                           getattr(usuario, 'username', ''))
    if Empresa.objects.filter(subdominio=etiqueta).exists():
        return False, 'Ya existe un entorno con el subdominio "{}".'.format(etiqueta)
    return True, ''


def generar_tenant(usuario, request=None, nombre=None):
    """Genera el tenant (Empresa) del asesor y lo prepara en segundo plano.

    Devuelve {ok, empresa, mensaje}. El subdominio sale del nombre de usuario,
    igual que en mgaseguros el `domain_url` del Schema.
    """
    from django.db import transaction
    from seguridad.models import Empresa

    ok, motivo = puede_generar_tenant(usuario)
    if not ok:
        return {'ok': False, 'empresa': None, 'mensaje': motivo}

    try:
        with transaction.atomic():
            empresa = Empresa(
                nombre=(nombre or '').strip() or (usuario.get_full_name() or usuario.username),
                usuario=usuario,
                modo_resolucion='subdominio',
                subdominio=subdominio_de(usuario),
                correo_contacto=(usuario.email or '').strip(),
                telefono=(usuario.telefono or '').strip(),
                activa=usuario.is_active,
            )
            empresa.save(request) if request is not None else empresa.save()
    except Exception as ex:
        logger.exception('No se pudo generar el tenant de %s', usuario.username)
        return {'ok': False, 'empresa': None,
                'mensaje': 'No se pudo generar el tenant: {}'.format(ex)}

    preparar_empresa_en_background(empresa, aviso_a=getattr(request, 'user', None))
    return {'ok': True, 'empresa': empresa,
            'mensaje': 'Tenant generado en {}. Se está preparando en segundo plano.'.format(
                empresa.host)}


def reparar_tenant(usuario, request=None):
    """Vuelve a disparar la preparación de un tenant que quedó a medias.

    Equivale al botón "Reparar entorno" de mgaseguros: allá recreaba el schema,
    aquí vuelve a habilitar las aseguradoras y a notificar.
    """
    estado = estado_tenant(usuario)
    if not estado['tiene']:
        return generar_tenant(usuario, request)
    preparar_empresa_en_background(estado['empresa'], aviso_a=getattr(request, 'user', None))
    return {'ok': True, 'empresa': estado['empresa'],
            'mensaje': 'Se relanzó la preparación de {}.'.format(estado['empresa'].host)}
