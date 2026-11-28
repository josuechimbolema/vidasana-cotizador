# -*- coding: utf-8 -*-
"""Construcción y mantenimiento de los RAG por aseguradora, común a todos los ramos.

`PerfilRag.construir(rag)` (re)hace el índice completo: documentos del admin
(PDF/CSV/XLSX/TXT o texto pegado), el catálogo propio del ramo, el contenido
editorial aprobado (solo el RAG general), guardado, llave de embeddings y
consumo. `mantener_al_abrir()` deja listos los RAG de las aseguradoras de una
cotización cuando el cliente abre el chat.

El conocimiento de cada ramo sigue separado (su tabla y sus carpetas, ver
`ia/rag/espacios.py`); cada ramo hereda y aporta solo su catálogo y sus nombres.
"""
import os
import traceback
from datetime import timedelta

from django.utils import timezone

# Un RAG de aseguradora se reconstruye solo si su índice tiene más de N días (el
# catálogo puede haber cambiado). Lo hace cron_rags_ia.py, no la apertura del chat.
DIAS_RECONSTRUIR_RAG = 7

# Huella de lo que entra al índice (documentos, catálogo, contenido aprobado, modelo
# de embeddings y forma de trocear). El refresco del cron compara contra la del
# último build: si nada cambió no se rehace (antes se volvían a pagar todos los
# embeddings y pasadas de Tika/OCR cada semana). Subir la versión fuerza el rebuild.
VERSION_HUELLA = '1'
ARCHIVO_HUELLA = 'huella_fuentes.txt'


class PerfilRag(object):
    RAMO = ''               # ramo de ia/rag/espacios.py (carpetas del índice)
    EDITORIAL = ''          # ramo del contenido editorial aprobado (Operación IA)
    TAREA = ''              # tipo de trabajo de la cola que construye un RAG
    TAREA_PREPARAR = ''     # tipo de trabajo que corre mantener_al_abrir() de una conversación
    CAMPO_ASEGURADORA = ''  # FK del RAG a su aseguradora
    ETIQUETA = 'RAG'        # en los mensajes al administrador
    LOG = 'construir_rag'
    CLAVE_META = 'rag'      # clave del RAG en los metadatos del consumo
    SIN_FUENTES = 'No hay documentos ni catálogo para indexar.'

    def modelo(self):
        raise NotImplementedError

    def modelo_documento(self):
        raise NotImplementedError

    def modelo_conversacion(self):
        raise NotImplementedError

    def documentos_catalogo(self, rag, manager):
        """Fragmentos del catálogo oficial de la aseguradora (planes, productos…)."""
        return []

    def documentos_archivo(self, manager, ruta, metadata):
        return manager.docs_desde_archivo(ruta, metadata=metadata)

    def aseguradoras_de(self, cotizacion):
        """Ids de las aseguradoras de una cotización."""
        raise NotImplementedError

    def al_abrir(self, conversacion):
        """Trabajo extra del ramo al abrir el chat (p. ej. alimentar el RAG del entorno)."""

    # ── Tareas de la cola (ia/operacion/cola.py → TAREAS) ─────────────────
    def tarea_construir(self, datos):
        resultado = self.construir(self.modelo().objects.get(pk=datos['id'], status=True),
                                   solo_si_cambio=bool(datos.get('solo_si_cambio')))
        if resultado.get('error'):
            raise RuntimeError(resultado.get('message', 'Falló la construcción.'))
        return resultado

    def tarea_preparar(self, datos):
        conversacion = self.modelo_conversacion().objects.filter(pk=datos['id'], status=True).first()
        if conversacion is None:
            return {'message': 'Omitido: conversación archivada o eliminada.'}
        self.mantener_al_abrir(conversacion)
        return {'message': 'Preparación completada.'}

    def vencidos(self, dias=DIAS_RECONSTRUIR_RAG):
        """RAG con índice de más de `dias` días (los refresca cron_rags_ia.py)."""
        limite = timezone.now() - timedelta(days=dias)
        return [r for r in self.modelo().objects.filter(status=True)
                if r.tiene_rag() and (r.rag_actualizado_en is None or r.rag_actualizado_en < limite)]

    # ── Construcción ──────────────────────────────────────────────────────
    def construir(self, rag, solo_si_cambio=False):
        """(Re)construye el índice completo del RAG. Devuelve {'error', 'message'[, 'aviso']}.
        `solo_si_cambio` (refresco del cron): si la huella de las fuentes es la del
        último build, no se rehace; solo se renueva la fecha."""
        from ia.funciones.registros import registrar_log_ia
        from ia.rag.vectorstore import VectorStoreManagerCotizacion
        # La key de embeddings es OPCIONAL: sin ella se construye el índice de texto
        # local (gratis); con ella se suma el índice semántico.
        proveedor_emb, key_emb, url_emb = rag.credenciales_embeddings_completas()
        try:
            manager = VectorStoreManagerCotizacion(
                proveedor_emb if key_emb else None, key_emb or None, base_url=url_emb)
            huella = self.huella_fuentes(rag, manager, key_emb)
            if solo_si_cambio and huella and rag.tiene_rag() and _leer_huella(rag.vectorstore_path) == huella:
                type(rag).objects.filter(pk=rag.pk).update(rag_actualizado_en=timezone.now())
                return {'error': False, 'message': '%s sin cambios en sus fuentes: no se reconstruyó.'
                        % self.ETIQUETA}
            documentos = self._documentos(rag, manager)
            if not documentos:
                if rag.es_general:
                    # No es una falla: el RAG general arranca vacío y se llena con el
                    # contenido que se aprueba en Operación IA. Si se retiró lo último
                    # aprobado, el índice viejo se vacía: si no, lo retirado se seguía
                    # sirviendo hasta el próximo contenido aprobado.
                    _vaciar_indice(rag)
                    return {'error': False, 'aviso': True, 'message': (
                        'El RAG General de Aprendizaje todavía no tiene nada que indexar: '
                        'requiere contenido aprobado en Operación IA o documentos del administrador.')}
                if getattr(rag, 'empresa_id', None):
                    return {'error': False, 'aviso': True, 'message': (
                        'La memoria de este bróker todavía no tiene nada que indexar. Súbele sus '
                        'documentos propios: horarios, formas de pago, promociones, lo que conteste '
                        'distinto al resto.')}
                return {'error': True, 'message': self.SIN_FUENTES}

            from ia.rag.espacios import SCOPE_ASEGURADORA, SCOPE_EMPRESA, SCOPE_GENERAL, nombre_espacio
            if rag.es_general:
                nombre_dir = nombre_espacio(self.RAMO, SCOPE_GENERAL)
            elif getattr(rag, 'empresa_id', None):
                nombre_dir = nombre_espacio(self.RAMO, SCOPE_EMPRESA, rag.empresa_id)
            else:
                nombre_dir = nombre_espacio(self.RAMO, SCOPE_ASEGURADORA, getattr(rag, self.CAMPO_ASEGURADORA + '_id'))
            vector_path, total = manager.construir_y_guardar(documentos, nombre_dir)
            self._guardar(rag, manager, vector_path, total, proveedor_emb, key_emb)
            # Con la vectorización caída el índice quedó solo de texto: sin huella, el
            # próximo refresco lo vuelve a intentar.
            _escribir_huella(vector_path, '' if manager.error_embeddings else huella)
            self._registrar_consumo(rag, manager, total)

            if manager.error_embeddings:
                registrar_log_ia(self.LOG, 'Vectorización no disponible: %s' % manager.error_embeddings,
                                 nivel='warning', metadatos={self.CLAVE_META: str(rag)})
                return {'error': False, 'aviso': True, 'message': (
                    '%s construido: %s fragmentos, pero SOLO con índice de texto — la vectorización '
                    'falló (%s). El asistente ya puede usar este conocimiento; para sumar búsqueda '
                    'semántica configura una key de embeddings que funcione (Gemini u OpenAI) en este RAG.'
                    % (self.ETIQUETA, total, manager.error_embeddings))}
            tipo_indice = ('índice de texto + semántico' if key_emb else
                           'índice de texto local, gratis — con una key de embeddings se suma búsqueda semántica')
            mensaje = '%s construido: %s fragmentos (%s).' % (self.ETIQUETA, total, tipo_indice)
            sin_texto = getattr(manager, 'documentos_sin_texto', None)
            if sin_texto:
                registrar_log_ia(self.LOG, 'Documentos sin texto: %s' % ', '.join(sin_texto),
                                 nivel='warning', metadatos={self.CLAVE_META: str(rag)})
                return {'error': False, 'aviso': True, 'message': mensaje + (
                    ' Sin texto legible (no se indexaron): %s. Si son escaneados, revisa que el '
                    'servidor Tika tenga OCR (Tesseract) o súbelos en una versión con texto.'
                    % ', '.join(sin_texto))}
            return {'error': False, 'message': mensaje}
        except Exception as e:
            registrar_log_ia(self.LOG, str(e), nivel='error', tb=traceback.format_exc(),
                             metadatos={self.CLAVE_META: str(rag)})
            return {'error': True, 'message': 'Error construyendo el %s: %s' % (self.ETIQUETA, e)}

    def huella_fuentes(self, rag, manager, key_emb):
        """sha1 de lo que entraría al índice, sin extraer los PDF (Tika/OCR es lo caro):
        de cada archivo basta nombre, tamaño y fecha. '' si no se pudo calcular."""
        import hashlib
        import json
        try:
            from ia.operacion.flags import valor_flag
            Documento = self.modelo_documento()
            partes = [VERSION_HUELLA, getattr(manager, 'nombre_proveedor', '') or '',
                      getattr(manager, 'modelo_embeddings', '') or '', bool(key_emb),
                      valor_flag('IA_CHUNK_SEMANTICO', '0'), valor_flag('IA_RAG_LIMPIEZA', '1')]
            for det in rag.get_documentos():
                fila = [det.pk, det.tipo, det.descripcion or '']
                if det.tipo == Documento.TIPO_ARCHIVO and det.archivo:
                    try:
                        info = os.stat(det.archivo.path)
                        fila += [det.archivo.name, info.st_size, int(info.st_mtime)]
                    except OSError:
                        fila += [det.archivo.name, None, None]
                else:
                    fila.append(hashlib.sha1((det.texto or '').encode('utf-8')).hexdigest())
                partes.append(fila)
            catalogo = hashlib.sha1()
            for doc in self.documentos_catalogo(rag, manager):
                catalogo.update((doc.page_content or '').encode('utf-8'))
            partes.append(catalogo.hexdigest())
            if rag.es_general:
                from ia.models import ConocimientoEditorialIA
                partes.append(list(ConocimientoEditorialIA.objects.filter(
                    status=True, estado='aprobado', ramo=self.EDITORIAL)
                    .order_by('pk').values_list('pk', 'revision')))
            return hashlib.sha1(json.dumps(partes, default=str).encode('utf-8')).hexdigest()
        except Exception:
            return ''

    def _documentos(self, rag, manager):
        Documento = self.modelo_documento()
        documentos = []
        manager.documentos_sin_texto = []
        for det in rag.get_documentos():
            meta = {'documento_id': det.pk, 'descripcion': det.descripcion}
            if det.tipo == Documento.TIPO_ARCHIVO and det.archivo:
                docs = self.documentos_archivo(manager, det.archivo.path, meta)
                if not docs:
                    # PDF de imagen sin OCR disponible, archivo vacío o ilegible: antes
                    # quedaba con 0 fragmentos y nadie se enteraba.
                    manager.documentos_sin_texto.append(det.descripcion or os.path.basename(det.archivo.name))
                documentos.extend(docs)
            elif det.tipo == Documento.TIPO_TEXTO and (det.texto or '').strip():
                documentos.extend(manager.docs_desde_texto(det.texto, metadata=meta, semantico=True))
        documentos.extend(self.documentos_catalogo(rag, manager))
        if rag.es_general:
            from ia.rag.editorial import documentos_aprobados
            documentos.extend(documentos_aprobados(manager, self.EDITORIAL))
        return documentos

    def _guardar(self, rag, manager, vector_path, total, proveedor_emb, key_emb):
        from ia.embeddings import credencial as credencial_embeddings
        rag.vectorstore_path = vector_path
        # La key heredada se fija en el RAG solo si vectorizó de verdad (una que falló
        # lo dejaría atado a un proveedor sin embeddings) y solo si no hay credencial
        # central de embeddings (entonces la llave no se copia en el RAG).
        if key_emb and not rag.api_key_embeddings and not manager.error_embeddings and credencial_embeddings() is None:
            rag.proveedor_embeddings = proveedor_emb
            rag.api_key_embeddings = key_emb
        if not rag.rag_creado_en:
            rag.rag_creado_en = timezone.now()
        rag.rag_actualizado_en = timezone.now()
        rag.total_fragmentos = total
        rag.save()

    def _registrar_consumo(self, rag, manager, total):
        """Los embeddings consumen: el proveedor cobra por el texto que se vectoriza.
        La interfaz de embeddings no expone usage, así que se estima con chars/4."""
        from ia.consumo.precios import ORIGEN_EMBEDDING
        from ia.consumo.registro import registrar_consumo
        from ia.embeddings import credencial as credencial_embeddings
        from ia.models import CredencialIA
        chars_emb = getattr(manager, 'chars_embebidos', 0) or 0
        # Vectorizar es una tarea del sistema, no de un bróker: va sin empresa y contra
        # la llave que la pagó (la de embeddings; si no hay, la administrativa).
        registrar_consumo(
            empresa=None, origen=ORIGEN_EMBEDDING, tokens_entrada=chars_emb // 4, tokens_salida=0,
            credencial=credencial_embeddings() or CredencialIA.administrativa(),
            modelo=(getattr(manager, 'modelo_embeddings', '') or 'embeddings'),
            proveedor=manager.nombre_proveedor,
            metadatos={self.CLAVE_META: str(rag), 'fragmentos': total,
                       'chars_embebidos': chars_emb, 'tokens_estimados': True})

    # ── Mantenimiento al abrir el chat ────────────────────────────────────
    def encolar_preparacion(self, conversacion):
        """Encola `mantener_al_abrir` en la cola persistente, sin bloquear el request."""
        if not conversacion.cotizacion_id:
            return None
        from ia.operacion.cola import despachar
        return despachar(self.TAREA_PREPARAR, 'conv:%s' % conversacion.pk, {'id': conversacion.pk},
                         empresa_id=conversacion.empresa_id)

    def asegurar(self, cotizacion):
        """Crea (sin construir) los RAG de las aseguradoras de una cotización que no
        tengan uno: cada entorno que empieza a cotizar deja su base lista en la
        pantalla de RAG. Best-effort, nunca lanza."""
        Modelo = self.modelo()
        campo = self.CAMPO_ASEGURADORA + '_id'
        try:
            for ident in self.aseguradoras_de(cotizacion):
                if ident and not Modelo.objects.filter(**{campo: ident}).exists():
                    Modelo(**{campo: ident}).save()
        except Exception:
            pass

    def mantener_al_abrir(self, conversacion, reconstruir_vencidos=False):
        """Al abrir el chat (best-effort, nunca lanza): crea los RAG que faltan,
        encola la construcción de los que no tienen índice y hace el trabajo extra
        del ramo. `reconstruir_vencidos` rehace también los de más de
        DIAS_RECONSTRUIR_RAG; desde la apertura va en False porque corre dentro del
        request del cliente: refrescar índices vigentes es mantenimiento (cron)."""
        from ia.funciones.registros import registrar_log_ia
        from ia.operacion.cola import despachar
        try:
            cotizacion = conversacion.cotizacion
            if cotizacion is None:
                return
            self.asegurar(cotizacion)
            limite = timezone.now() - timedelta(days=DIAS_RECONSTRUIR_RAG)
            filtro = {self.CAMPO_ASEGURADORA + '_id__in': self.aseguradoras_de(cotizacion), 'status': True}
            for rag in self.modelo().objects.filter(**filtro):
                vencido = rag.rag_actualizado_en is None or rag.rag_actualizado_en < limite
                if not rag.tiene_rag() or (reconstruir_vencidos and vencido):
                    despachar(self.TAREA, rag.pk, {'id': rag.pk}, empresa_id=conversacion.empresa_id)
            self.al_abrir(conversacion)
        except Exception as e:
            registrar_log_ia('mantener_rags', str(e), empresa=conversacion.empresa, nivel='warning',
                             metadatos={'ramo': self.RAMO})


def _leer_huella(vector_path):
    try:
        with open(os.path.join(vector_path, ARCHIVO_HUELLA), 'r') as f:
            return f.read().strip()
    except (OSError, TypeError):
        return ''


def _escribir_huella(vector_path, huella):
    """Junto al índice. Nunca lanza: sin huella solo se pierde el ahorro del próximo refresco."""
    try:
        ruta = os.path.join(vector_path, ARCHIVO_HUELLA)
        temporal = ruta + '.tmp'
        with open(temporal, 'w') as f:
            f.write(huella or '')
        os.replace(temporal, ruta)
    except (OSError, TypeError):
        pass


def _vaciar_indice(rag):
    """Borra los archivos del índice del RAG y lo deja sin construir. Nunca lanza."""
    import shutil
    ruta = (rag.vectorstore_path or '').strip()
    if not ruta:
        return
    try:
        from ia.rag.vectorstore import invalidate_vectorstore_cache
        invalidate_vectorstore_cache(ruta)
    except Exception:
        pass
    shutil.rmtree(ruta, ignore_errors=True)
    type(rag).objects.filter(pk=rag.pk).update(vectorstore_path='', total_fragmentos=0,
                                               rag_actualizado_en=timezone.now())
