# backcotizador

Cotizador de **asistencia médica** multi-empresa: cotización de grupos familiares, emisión en
línea contra la aseguradora y portal público por bróker. Varios brókers operan sobre una sola
base de datos, separados por una columna `empresa`.

---

## Estado

La **base de plataforma** está montada y levanta: usuarios, perfiles, menú y permisos por URL,
parámetros del sistema, geografía y el layout de la aplicación.

El **dominio del cotizador** todavía no se trajo. Se porta desde `mgaseguros`:
catálogo de aseguradoras y planes, cotización, emisión Vida Buena y el asistente.

## Stack

| | |
|---|---|
| Backend | Python 3.11 · Django 4.2.15 · PostgreSQL 15 |
| Frontend | Bootstrap 5 · jQuery · DataTables · SweetAlert2 (legacy) |
| Auth | Sesiones de Django · `AUTH_USER_MODEL = autenticacion.Usuario` |
| PDF | WeasyPrint 62.3 |

Sin Redis, sin Celery, sin dependencias de IA instaladas. Son decisiones, no pendientes.

## Apps

```
core/             ModeloBase (auditoría + soft-delete), ConsultasAjax, middleware, forms base
autenticacion/    Usuario custom, login y recuperación (el rol son los Group de Django)
seguridad/        Menú y permisos por URL, Configuracion, credenciales de API, sesiones, auditoría
area_geografica/  País → Provincia → Ciudad → Parroquia
public/           Landing y vistas no autenticadas
pwa/              Manifest, service worker, web push
```

## Multi-tenancy

Un solo esquema de PostgreSQL. Lo que separa a un bróker de otro es una FK `empresa` y un
manager que la aplica por defecto. Tres alcances:

- **Global** — catálogo del mercado (aseguradoras, planes, tarifas) y geografía. Sin columna.
- **Por empresa** — cotizaciones, emisiones, parámetros, configuración, credenciales.
- **Por usuario** — perfiles, sesión, permisos.

Comandos, crons e hilos de fondo reciben `empresa_id` explícito: fuera de un request el manager
no tiene de dónde deducir la empresa.

## Puesta en marcha

1. Copiar `credenciales_template.json` a `credenciales.json` y completarlo. **Sin ese archivo el
   proyecto no importa** — `settings.py` lo lee al arrancar.
   En desarrollo: `"DEBUG": true`, `"USE_SSL": false`.
2. Crear la base y restaurar o migrar:

```bash
createdb -U postgres cotizadortenant
.venv/Scripts/python.exe manage.py migrate
```

3. Levantar:

```bash
.venv/Scripts/python.exe manage.py runserver 0.0.0.0:8000
```

Respaldo de la base: `scripts/backup_db.bat` (deja el `.dump` en `backups/`).

## Documentación

| Ruta | Qué contiene |
|---|---|
| `CLAUDE.md` | Reglas duras del repo: patrón de views, AJAX, templates, diseño |
| `.ai/agents/backend.md` | Modelos, vistas, queries, permisos, forms, transacciones |
| `.ai/agents/frontend.md` | Listados, modales, toasts, Select2, DataTables |
| `.ai/context/conventions.md` | Naming, estructura de archivos, CSS y JS |
| `.ai/context/dependencies.md` | Stack, versiones y lo que el proyecto no usa |
| `.ai/docs/_index.md` | Índice del vault de documentación técnica |
| `RUNBOOK_base.md` | Cómo se armó esta base y qué se quitó |
