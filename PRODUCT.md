# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Primario: la familia que cotiza sola.** Una persona en Ecuador, casi siempre desde el
  celular, que arma su grupo familiar (a menudo incluye a sus padres), compara planes de
  asistencia médica y emite en línea sin hablar con nadie. El asesor entra solo si se traba.
- **Secundario: el asesor del bróker.** Opera el panel (`templates/base.html`): cotizaciones,
  emisiones, clientes, catálogo habilitado, su entorno y la configuración del asistente.
- **Administrador del sistema.** Catálogo global, brókers (empresas), ApiKeys y parámetros IA.

## Product Purpose

Cotizador de asistencia médica multi-bróker que va del grupo familiar a la póliza emitida en
una sola sesión. **El flujo termina en la emisión**: no hay pólizas administradas, cobranzas,
siniestros ni comisiones. Éxito = el cliente emite sin abandonar y sin llamar.

## Positioning

- Compara planes de varias aseguradoras lado a lado, con el precio real del grupo familiar.
- Emite en línea al instante contra la aseguradora (Vida Buena hoy), sin papeles.
- **ALMA**, el asistente IA (chat y, próximamente, voz), explica coberturas y precios con los
  datos reales de la cotización del cliente.
- Detrás hay un asesor humano del bróker con nombre y WhatsApp.

## Operating Context

- Cada bróker tiene su portal por subdominio; la raíz del bróker es el cotizador. Una sola
  base, separada por la columna `empresa`.
- Embudo público: tus datos → elegir plan → cotización enviada (enlace/PDF) → emisión.
- PDFs con WeasyPrint 52.5. Correo y WhatsApp como canales de envío.

## Capabilities and Constraints

- Django 4.2 con templates del servidor, Bootstrap 5, jQuery, DataTables, SweetAlert2. Sin
  Tailwind, sin SPA, sin Redis ni Celery.
- Dos superficies con reglas distintas: **sitio público** (`templates/public/`,
  `templates/cotizador_am/`) admite degradados suaves y glass; **panel administrativo**
  (`templates/base.html` y lo que cuelga) es plano, listados en cards, nunca botones outline.
- Estáticos con rutas absolutas `/static/...`, CSS en `static/css/<app>/` con cache-busting,
  sin comentarios en templates/CSS/JS, copy en español.

## Brand Commitments

- **Vida Sana** es la marca; **MiVidaSana** (mividasana.ec) el espacio del afiliado; **ALMA** el
  asistente ("Hola, soy ALMA"). El nombre del bot sale de `ConfiguracionIAEmpresa.nombre_bot`,
  nunca hardcodeado.
- Paleta VidaSana fija, por variable y nunca por hex: `--primary/--accent/...` en
  `static/stylecotam/vidasana.css` (pantallas del cotizador) y `--vs-*` en
  `static/css/public/landing.css` (landing). El naranja `#E38A2B` es exclusivo de los CTA.

## Evidence on Hand

- Catálogo real de planes, coberturas y tarifas AM; cotizaciones de prueba en la base local.
- No hay testimonios, cifras de clientes ni logos de aseguradoras aprobados para mostrar: no
  inventarlos.

## Product Principles

1. Cada paso acerca a emitir: nada que obligue a llamar para terminar.
2. El precio mostrado es el que se cobra; el asistente nunca inventa un monto.
3. Una persona mayor de 50 desde el celular tiene que poder terminar sola.
4. El bróker es dueño de su portal: su contacto, su catálogo, su asistente.

## Accessibility & Inclusion

- WCAG 2.2 AA mínimo en todo el sitio público (contraste incluido en degradados y glass).
- Público mayor de 50: texto base generoso, contraste alto, objetivos táctiles grandes, pocos
  pasos y lenguaje llano.
