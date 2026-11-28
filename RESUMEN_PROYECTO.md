# backcotizador — resumen del proyecto

**Qué es:** un cotizador de asistencia médica multi-empresa. Un bróker entra a su portal,
carga un grupo familiar, compara planes de las aseguradoras que tiene habilitadas, envía la
cotización en PDF y —cuando corresponde— emite la póliza en línea contra la aseguradora.
Varios brókers conviven en la misma base, cada uno viendo solo lo suyo.

**Dónde está hoy:** la base de plataforma levanta. El dominio del cotizador todavía no se trajo.

---

## Las dos fuentes

| | Aporta | Cómo llega |
|---|---|---|
| Base Django 4.2 propia | Usuario custom, menú y permisos por URL por `Group`, geografía, layout Bootstrap 5 | Ya está en el repo, reducida a 6 apps |
| `mgaseguros` | Catálogo AM, cotización del grupo familiar, PDFs, emisión Vida Buena, asistente IA | Se porta módulo por módulo |

`mgaseguros` corre Django 2.2 sobre Python 3.8 con un esquema de PostgreSQL por marca. Acá el
salto es a Django 4.2 / Python 3.11 y a **un solo esquema**: lo que separa a los brókers es una
columna, no un esquema. El código que se porta cruza cuatro años de Django, pero está sano
(usa `on_delete`, apenas rastros de `url(r'…')`); el trabajo es de repaso, no de reescritura.
Lo que sí cambia de verdad es WeasyPrint 52 → 62: el CSS de los PDF hay que revisarlo.

---

## La decisión que ordena todo: la empresa

Un solo esquema, una entidad `Empresa`, un middleware que la resuelve por hostname y un manager
que filtra por defecto. Tres alcances:

| Alcance | Qué va ahí |
|---|---|
| **Global** | Aseguradoras, planes, coberturas, tarifas, reglas de recomendación, geografía. La empresa elige qué expone con un M2M — no mantiene su propia copia del catálogo |
| **Por empresa** | Cotizaciones, emisiones, conversaciones, RAG, parámetros, configuración, credenciales de aseguradora |
| **Por usuario** | Perfiles, sesión y dispositivo, permisos por URL |

El patrón de `Empresa` + `IntegranteEmpresa` (tabla puente con `unique_together`) ya existió en
este código y se retiró; las migraciones viejas de `seguridad` todavía lo describen y sirven de
plantilla. Se mantiene la tabla puente en lugar de un FK directo en `Usuario` porque un asesor
puede pertenecer a más de un bróker, y la empresa activa se elige en sesión.

**El riesgo conocido:** el manager filtra leyendo el request desde un thread-local. Un comando,
un cron o un hilo de fondo corre sin request y el filtro no aplica. Esos caminos reciben
`empresa_id` explícito. En `mgaseguros` el equivalente son tres sitios que hoy usan
`schema_context`; acá desaparecen.

---

## Qué falta construir en la base

1. `Empresa` + `IntegranteEmpresa` en `core`, con host, logo, tema y aseguradoras habilitadas.
2. Middleware de resolución por hostname + empresa activa en sesión para el usuario multi-empresa.
3. Columna `empresa` en `ModeloBase` y manager que filtra por defecto, con `.todas()` explícito
   para el administrador de plataforma.
4. `Configuracion` con una fila por empresa, y `ConfiguracionCredenciales` para las llaves de
   API — **con la clave de caché incluyendo la empresa**, que es lo que rompe en silencio si se
   olvida.
5. `EmpresaModulo` (qué módulos contrata cada empresa) + `PermisoUsuarioUrl` portado desde
   `mgaseguros`, que es lo que las vistas del cotizador ya consumen.
7. Namespace por empresa en las rutas de media e índices.

---

## Qué se trae de mgaseguros

| Módulo | Tamaño | Nota |
|---|---|---|
| `cotizador_am` | ~8.500 líneas, 12 modelos | Catálogo, cotización, emisión, portal de 3 pasos, back-office, 27 templates |
| `cotizador_am/vidabuena` | ~560 líneas | Emisión en línea; bloque cerrado |
| `cotizacion_am_ia` | ~2.700 líneas, 4 modelos | Asistente sobre la cotización; necesita un core de IA debajo |

Se traen además, recortados: los helpers de `core` que usan las vistas (`addData`,
`secure_module`, permisos), `consulta_personas` (autocompletar por cédula, sin dependencias) y
un modelo de clientes mínimo de unos 12 campos. **No** se trae `django-tenant-schemas` ni la
geografía de `mgaseguros` — `area_geografica` ya cubre eso.

---

## Orden de trabajo

| Fase | Qué deja andando |
|---|---|
| F1 | La empresa en la base: entidad, middleware, `ModeloBase`, parámetros y configuración por empresa, permisos. **Es la fase que no se corrige barato después** |
| F2 | Catálogo y cotización: se cotiza un grupo familiar de punta a punta |
| F3 | Emisión en línea Vida Buena con credenciales por empresa |
| F4 | Asistente IA sobre un core neutral extraído de `cotizacion_ia` |
| F5 | Portal público y tema por empresa: dos brókers, dos portales, una sola base |
| F6 | Datos, dominio y convivencia con `mgaseguros` |

`mgaseguros` conserva el disparo de cross-sell desde el cotizador vehicular apuntando al webhook
de este proyecto —el contrato ya existe en su `services/webhook_am.py`—, así que el apagado en el
origen deja de ser un evento de todo o nada.

---

## Decisiones abiertas

1. **Resolución de la empresa:** subdominio, dominio propio o selector en sesión.
2. **Catálogo:** global con exposición por M2M, y tarifa negociada por empresa en una tabla puente.
3. **Consumo de IA:** registrarlo por empresa desde el día uno, aunque todavía no se cobre.
4. **Core de IA:** portar el de `mgaseguros` o incorporar un motor más nuevo.
5. **Convivencia:** cuánto tiempo `mgaseguros` conserva su cotizador médico antes de apagarlo.
