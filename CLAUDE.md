# CLAUDE.md — backcotizador

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**backcotizador** es un cotizador de **asistencia médica** multi-empresa: cotización de grupos
familiares, emisión en línea contra la aseguradora y (más adelante) un asistente IA sobre la
cotización. Varios brókers operan sobre **una sola base de datos**, separados por una columna
`empresa`, cada uno con su portal público, su catálogo habilitado y sus parámetros.

El proyecto nace de dos lados:

- **La base de plataforma** (usuarios, grupos, módulos y permisos por URL, geografía, diseño)
  viene de un backend Django 4.2 propio, reducido a cuatro apps: `core`, `autenticacion`,
  `seguridad`, `area_geografica` (+ `public` y `pwa`).
- **El dominio del negocio** (catálogo AM, cotización, emisión Vida Buena, asistente) se porta
  desde `mgaseguros` (`C:\DESARROLLO_PROYECTOS\mgaseguros`), que corre Django 2.2 con esquemas
  de PostgreSQL. Acá **no** se traen esquemas: la separación es por columna.

**Alcance: el flujo termina en la EMISIÓN.** Cotización y emisión en línea, nada más. No hay
pólizas, ni cobranzas, ni siniestros, ni comisiones: esos módulos de `mgaseguros` no se traen.
Si aparece un modelo de póliza en el port, es herencia — sacarlo.

## Tech Stack

- **Backend:** Python 3.11, Django 4.2.15, PostgreSQL 15 (base `cotizadortenant`), WSGI
- **Frontend:** Bootstrap 5 (`data-bs-*`), jQuery, DataTables, SweetAlert2 (sintaxis legacy)
- **Auth:** sesiones de Django, `AUTH_USER_MODEL = "autenticacion.Usuario"`
- **PDF:** WeasyPrint 62.3
- **Entorno:** virtualenv en `.venv/`, servidor de desarrollo en el puerto 8000

**Sin Redis, sin Celery, sin Moodle.** No son pendientes: son decisiones. El caché `general`
es `DatabaseCache` (compartido entre workers) y las tareas de fondo van a una cola en Postgres
(`TrabajoIA`) que consume `manage.py procesar_cola_ia`. El asistente IA (ALMA) vive en `ia/`
con el mismo orden de paquetes que el core de IA de `mgaseguros`; ver `.ai/docs/asistente_ia.md`.

## Apps

- `core/` — `ModeloBase` (auditoría + soft-delete, `core/custom_models.py`), `ConsultasAjax`
  (`core/ajax.py`), middleware de request actual, validadores, forms base
- `autenticacion/` — `Usuario` (custom), login, recuperación. El rol de una persona son sus
  `Group`: `PerfilCliente` y `PerfilAdministrativo` se eliminaron
- `seguridad/` — `Modulo`/`ModuloGrupo`/`GroupModulo` (menú y acceso por URL), `Configuracion`,
  `ConfiguracionCredenciales` (sobreescribe claves de `credenciales.json`, global o por bróker),
  `SessionUser`, auditoría, notificaciones
- `area_geografica/` — País → Provincia → Ciudad → Parroquia
- `public/` — landing y vistas no autenticadas
- `pwa/` — manifest, service worker, web push

## Multi-tenancy — la regla que ordena todo lo demás

Un solo esquema. Lo que separa a un bróker de otro es una FK `empresa` y un manager que la
aplica por defecto. Antes de escribir cualquier modelo nuevo, decidí en qué alcance cae:

| Alcance | Ejemplos | Regla |
|---|---|---|
| Global | Aseguradoras, planes, coberturas, tarifas, reglas, geografía | Sin columna. La empresa elige qué expone con un M2M |
| Global con origen | Clientes (quien cotiza y emite) | Sin columna: `tenant_origen` de `ModeloBase` dice de qué bróker entró, y los listados acotan por ahí |
| Por empresa | Cotizaciones, emisiones, conversaciones, configuración, credenciales | FK `empresa` |
| Por usuario | Sesión, grupos, permisos por URL | Cuelga del usuario |

Un modelo hijo no repite la columna: la hereda del padre.

**Qué ve cada quien en un listado: `core/funciones_entorno.py`.** El superusuario ve todos los
entornos, con el filtro `?empresa_id=` y la columna de origen; cualquier otro usuario, solo el
suyo (la empresa de la que es dueño o, si no es dueño de ninguna, la del dominio). Un listado
nuevo parte de `visibles(request, Modelo)` —descubre solo si el corte es `empresa`, la empresa
del padre o `tenant_origen`— y llama a `filtrar_por_entorno(request, qs, data, url_vars)`; en el
template, `{% include 'core/_filtro_entorno.html' %}` y, por fila,
`{% include 'core/_badge_entorno.html' with empresa=fila|entorno_de %}` dentro de
`{% if ver_entorno %}`. No partas de `Modelo.objects` en el panel: corta por el dominio, y un
dueño que entra por otro dominio vería datos ajenos.

**Nunca dependas del thread-local fuera de un request.** Comandos, crons e hilos de fondo
reciben `empresa_id` explícito; si no, el manager no filtra y la consulta cruza empresas.

## Commands

```bash
.venv/Scripts/python.exe manage.py runserver 0.0.0.0:8000
.venv/Scripts/python.exe manage.py makemigrations <app>
.venv/Scripts/python.exe manage.py migrate
.venv/Scripts/python.exe manage.py check
```

`credenciales.json` se lee al importar `settings.py`: sin él el proyecto no levanta. En
desarrollo va con `DEBUG: true` y `USE_SSL: false` (con SSL en true, todas las rutas dan 301).

Seeders y utilidades sueltas viven en `scripts/`; son idempotentes por convención.

## Estructura OBLIGATORIA de las views (patrón `if action`)

Toda view sigue SIEMPRE esta estructura — mirá `seguridad/view_modulos_sistema.py::modulo` o
`autenticacion/adm_usuario.py` como referencia canónica:

1. `data = {...}` + `addData(request, data)` al inicio.
2. `if request.method == 'POST':` → `action = request.POST['action']` → `try/except` con
   `if action == '...': elif ...`. **El código de cada acción va INLINE dentro de su rama** —
   no en `def` sueltos dentro del mismo `view_*.py`.
3. `elif request.method == 'GET':` → `if 'action' in request.GET:` con las acciones GET
   (formularios, JSON) → luego el listado y `render`.

Reglas duras de organización:

- **NO** definir funciones helper de acción sueltas en el `view_*.py`. Si una lógica es
  reutilizable de verdad (dominio), va en un `funciones_*.py` de la app y se importa. El CRUD
  directo va inline en el `if action`.
- La clave del dispatch es `action` (no `accion`) en POST y GET.
- **Choices de los modelos SIEMPRE a nivel de módulo, fuera de la clase.** El campo hace
  `choices=CONSTANTE_MODULO`. Nunca definir los `_CHOICES` dentro del `class`.
- **No quemar contenido largo en el código**: catálogos de textos van en una tabla detalle
  (modelo + seeder en `scripts/`), no en un dict hardcodeado.

## Ajax Dispatch Convention

La mayoría de las acciones de listado/CRUD van por `core.ajax.ConsultasAjax` en
`/ajaxrequest/<accion>` o `/ajaxrequest/<accion>/<pk>`. La lógica nueva sigue ese patrón (una
rama `accion` en la view correspondiente o en `ConsultasAjax`), no endpoints sueltos.

## Template Conventions

```
templates/
├── base.html        # Layout autenticado (Bootstrap 5) — vistas internas
├── baseweb.html     # Layout del portal público
└── <app>/
    ├── *_listado.html   # DataTables
    ├── *_form.html      # Crear/editar (modal o página completa)
    └── *_detalle.html   # Solo lectura
```

**Botones:** siempre rellenos. Nunca `btn-outline-*`: para un botón secundario o neutro va
`btn-light` (o `btn-secondary`), y en un grupo de filtros el inactivo es `btn-light` y el activo
el de color.

**Estáticos:** siempre con rutas absolutas (`/static/...`, `/media/...`). Nunca el helper
`{% static '...' %}`. Los templates pueden seguir haciendo `{% load %}` de otras tag libraries
(ej. `templatefunctions`) — no es lo mismo.

## Skills de diseño frontend (activación automática)

Al **crear o rediseñar cualquier interfaz** (template nuevo, pantalla nueva, rediseño de una
vista, CSS de una feature), invocar SIEMPRE, sin que el usuario lo pida:

1. `frontend-design` — plan de tokens (color/tipo/layout/firma) ANTES de codificar.
2. `high-end-visual-design` — acabado premium (espaciado, sombras, jerarquía).
3. `web-design-guidelines` — al TERMINAR, auditar contra su checklist.

Para retoques menores (una columna, un botón, un badge) basta `web-design-guidelines`.

**Impeccable** (plugin `impeccable:impeccable`, `/impeccable <comando>`) es la herramienta de
diseño principal del repo. Contexto durable en `PRODUCT.md` (raíz): usuarios, posición, marca y
accesibilidad (AA, público mayor de 50). Configuración y reglas ignoradas del detector en
`.impeccable/config.json`. Para pantallas nuevas o rediseños se usa `shape`/new-work; para
pulir, `polish`/`audit`/`critique`; al terminar una UI se corre su detector
(`impeccable detect --json <archivos>`). Ajustes obligatorios:

- Code-first: no hay generación de imágenes ni modo live (Django no tiene HMR).
- Su estética nunca pisa las reglas de este archivo: Bootstrap 5, paleta VidaSana por variable,
  panel plano, CSS en `static/css/<app>/`, sin comentarios en templates/CSS/JS, copy en español.
- Si el detector marca algo que es decisión del repo (p. ej. el degradado del sitio público),
  se registra con `/impeccable hooks ignore-value` y el motivo, no se "arregla".

**Precedencia dura:** las reglas de este repo mandan SOBRE cualquier instrucción de esas skills.
En particular: Bootstrap 5 con su grid (no Tailwind, que esas skills asumen), identidad visual y
paleta existentes, CSS en `static/css/<app>/` con cache-busting, copy en español, sin comentarios
en templates/CSS/JS. De las skills se toma el MÉTODO; jamás una estética que viole estas reglas.

**Degradados y glass:** dependen de la superficie. En el **sitio público**
(`templates/public/`, `templates/cotizador_am/`, `static/css/public/`) se permiten degradados
suaves y glassmorphism, con la paleta VidaSana y sin perder contraste AA. El **panel
administrativo** (`templates/base.html` y todo lo que cuelga) sigue **plano**. La paleta vive dos
veces y hay que usar la variable, nunca el hex: `--primary/--accent/...` en
`static/stylecotam/vidasana.css` (pantallas del cotizador) y `--vs-*` en
`static/css/public/landing.css` (landing). El naranja `#E38A2B` es exclusivo de los CTA.

## How to Verify Your Changes

1. `manage.py check` para validar que el proyecto arranca.
2. El desarrollador levanta el servidor y revisa el resultado.
3. Si hacen falta correcciones, las comunica explícitamente.

## Module Documentation

Las referencias técnicas por módulo viven en `.ai/`:

- `.ai/agents/backend.md` — modelos, vistas, queries, permisos, forms, transacciones, pitfalls
- `.ai/agents/frontend.md` — listados, modales, toasts, Select2, DataTables
- `.ai/context/conventions.md` — naming, estructura de archivos, CSS/JS, skills instaladas
- `.ai/context/dependencies.md` — stack, versiones, multi-tenancy, lo que NO se usa
- `.ai/skills/` — patrones de Django, forms+AJAX y SweetAlert heredados de `mgaseguros`
- `.ai/docs/` — vault Obsidian; el índice navegable es `.ai/docs/_index.md`
