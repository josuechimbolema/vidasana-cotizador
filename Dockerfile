# ─────────────────────────────────────────────────────────────────────────────
# VidaSana · imagen de la aplicación (Django + Gunicorn)
# Linux + Python 3.12, como indica requirements-servidor.txt
# ─────────────────────────────────────────────────────────────────────────────
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=America/Guayaquil

# Librerías nativas de WeasyPrint (PDF) y fuentes para los PDF.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libcairo2 libpango-1.0-0 libpangocairo-1.0-0 libpangoft2-1.0-0 \
        libgdk-pixbuf-2.0-0 libffi-dev shared-mime-info \
        fonts-dejavu-core fonts-liberation tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Dependencias primero: así Docker reutiliza esta capa si solo cambia el código.
# El motor de IA va en un segundo paso porque fija sus propias versiones (tenacity 8.x).
COPY requirements-servidor.txt requirements_ia.lock.txt ./
RUN pip install --upgrade pip wheel \
    && pip install -r requirements-servidor.txt \
    && pip install -r requirements_ia.lock.txt

COPY . .

# Si el archivo llegó con saltos de línea de Windows (CRLF), el script no arranca.
RUN sed -i 's/\r$//' docker/entrypoint.sh && chmod +x docker/entrypoint.sh \
    && mkdir -p logs media static

EXPOSE 8000
ENTRYPOINT ["docker/entrypoint.sh"]
CMD ["gunicorn", "backcotizador.wsgi:application", \
     "--bind", "0.0.0.0:8000", "--workers", "2", "--threads", "4", \
     "--timeout", "120", "--access-logfile", "-", "--error-logfile", "-"]
