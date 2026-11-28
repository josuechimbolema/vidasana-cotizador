# -*- coding: utf-8 -*-
"""Publicación de índices locales: un escritor y lectores protegidos en Linux."""
import os
import shutil
import tempfile
from contextlib import contextmanager


@contextmanager
def bloqueo_indice(ruta, escritor=False, lectura=False):
    """Separa construir (lento) de publicar (corto); leer no espera embeddings.

    Los locks viven junto al directorio para no depender de los archivos que
    se reemplazan. El sistema operativo libera el bloqueo si muere el worker.
    """
    try:
        import fcntl
    except ImportError:
        # Windows (desarrollo): sin flock. Un solo runserver no compite consigo mismo.
        yield
        return
    os.makedirs(os.path.dirname(os.path.abspath(ruta)), exist_ok=True)
    archivo = ruta.rstrip(os.sep) + ('.escritura.lock' if escritor else '.publicacion.lock')
    control = _abrir_lock(archivo)
    try:
        modo = fcntl.LOCK_SH if lectura else fcntl.LOCK_EX
        try:
            fcntl.flock(control, modo | (fcntl.LOCK_NB if escritor else 0))
        except BlockingIOError:
            raise RuntimeError('Este RAG ya se está actualizando. Espera a que termine.')
        try:
            yield
        finally:
            fcntl.flock(control, fcntl.LOCK_UN)
    finally:
        os.close(control)


def _abrir_lock(archivo):
    """Descriptor del lock, creado 0664 (root y www-data lo comparten). Si el
    archivo es de otro usuario y no se puede escribir, flock sirve igual sobre un
    descriptor de solo lectura."""
    try:
        control = os.open(archivo, os.O_CREAT | os.O_RDWR, 0o664)
    except PermissionError:
        return os.open(archivo, os.O_RDONLY)
    try:
        os.chmod(archivo, 0o664)
    except OSError:
        pass
    return control


def publicar_faiss(indice, ruta, guardar_firma=None):
    """Serializa fuera del lock; publica el par de archivos sin lecturas intermedias."""
    os.makedirs(ruta, exist_ok=True)
    temporal = tempfile.mkdtemp(prefix='.ia-indice-', dir=os.path.dirname(ruta))
    try:
        indice.save_local(temporal)
        with bloqueo_indice(ruta):
            try:
                for nombre in ('index.faiss', 'index.pkl'):
                    os.replace(os.path.join(temporal, nombre), os.path.join(ruta, nombre))
                if guardar_firma:
                    guardar_firma()
            except Exception:
                # Si falla la segunda sustitución, no dejar un par incompatible.
                # El índice de texto sigue disponible para recuperación BM25.
                for nombre in ('index.faiss', 'index.pkl'):
                    try:
                        os.remove(os.path.join(ruta, nombre))
                    except FileNotFoundError:
                        pass
                raise
    finally:
        shutil.rmtree(temporal, ignore_errors=True)
