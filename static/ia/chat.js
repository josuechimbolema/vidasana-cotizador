/* Asistente IA de Cotización — widget del cliente (botón flotante + ventana chat).
   Endpoint: POST /cotizacion-ia/chat/ con action = abrir | enviar | feedback.
   La cotización se resuelve por sesión (cotpk), igual que /elegir-plan/. */
(function () {
    'use strict';

    /* URL configurable: el widget de asistencia médica (cotizacion_am_ia) reusa
       este mismo JS apuntando a su endpoint con window.COTIA_URL. */
    var URL_CHAT = window.COTIA_URL || '/cotizacion-ia/chat/';

    /* Id de ESTA carga de pagina. En el paso 1 —antes de cotizar— el chat arranca
       limpio en cada visita: al recargar cambia y el backend abre un hilo nuevo en
       vez de reanudar el anterior. Con una cotizacion detras no se usa: ahi el hilo
       es uno solo y sigue al cliente hasta la emision. */
    var VENTANA = Math.random().toString(36).slice(2) + Date.now().toString(36);
    window.COTIA_VENTANA = VENTANA;
    var abierto = false;
    var cargado = false;
    var enviando = false;

    var $panel, $mensajes, $input, $btnEnviar;

    document.addEventListener('DOMContentLoaded', function () {
        var widget = document.getElementById('cotiaWidget');
        if (!widget) return;

        $panel = document.getElementById('cotiaPanel');
        // Sacar widget y panel al <body>: si quedan dentro de contenedores con
        // transform/animaciones (cards de elegir-plan), position:fixed se rompe
        // y la pantalla completa "daña" el layout.
        document.body.appendChild(widget);
        document.body.appendChild($panel);
        $mensajes = document.getElementById('cotiaMensajes');
        $input = document.getElementById('cotiaInput');
        $btnEnviar = document.getElementById('cotiaBtnEnviar');

        document.getElementById('cotiaFab').addEventListener('click', togglePanel);
        document.getElementById('cotiaCerrar').addEventListener('click', togglePanel);
        document.getElementById('cotiaReiniciar').addEventListener('click', reiniciarChat);
        document.getElementById('cotiaExpandir').addEventListener('click', function () {
            var full = $panel.classList.toggle('pantalla-completa');
            this.querySelector('i').className = full ? 'fas fa-compress-alt' : 'fas fa-expand-alt';
            scrollAbajo();
        });
        $btnEnviar.addEventListener('click', enviar);
        window.cotiaPintarMensaje = pintarMensaje;
        window.cotiaPanel = {
            abrir: function () { if (!abierto) togglePanel(); },
            cerrar: function () { if (abierto) togglePanel(); },
            reiniciar: function () { return new Promise(function (listo) { ejecutarReinicio(listo); }); },
            mensajesDelCliente: function () { return $mensajes.querySelectorAll('.cotia-msg.humano').length; }
        };
        $input.addEventListener('keydown', function (e) {
            if (e.key === 'Enter') { e.preventDefault(); enviar(); }
        });

        // Tooltip: SIEMPRE visible (no se auto-oculta). Solo desaparece si el
        // cliente lo cierra con la × o si abre el chat. Al cargar suena un aviso.
        var tip = document.getElementById('cotiaTooltip');
        if (tip) {
            tip.style.display = 'flex';
            sonarAviso();
        }
    });

    /* Sonidito de aviso al cargar el widget (dos notas suaves, sin archivo:
       se sintetiza con Web Audio). Por la política de autoplay, si el audio
       arranca suspendido se reproduce en el primer gesto del usuario. */
    function sonarAviso() {
        try {
            var AC = window.AudioContext || window.webkitAudioContext;
            if (!AC) return;
            var ctx = new AC();
            function chime() {
                var t0 = ctx.currentTime;
                [[880, 0], [1174.66, 0.11]].forEach(function (n) {
                    var o = ctx.createOscillator(), g = ctx.createGain();
                    o.type = 'sine';
                    o.frequency.value = n[0];
                    var ini = t0 + n[1];
                    g.gain.setValueAtTime(0.0001, ini);
                    g.gain.exponentialRampToValueAtTime(0.12, ini + 0.02);
                    g.gain.exponentialRampToValueAtTime(0.0001, ini + 0.22);
                    o.connect(g); g.connect(ctx.destination);
                    o.start(ini); o.stop(ini + 0.24);
                });
            }
            if (ctx.state === 'suspended') {
                var armar = function () {
                    ctx.resume().then(chime);
                    document.removeEventListener('pointerdown', armar);
                    document.removeEventListener('keydown', armar);
                };
                document.addEventListener('pointerdown', armar);
                document.addEventListener('keydown', armar);
            } else {
                chime();
            }
        } catch (e) { /* audio no disponible en este navegador */ }
    }

    /* Nombre del asistente. El template ya pinta el configurado del tenant
       (ALMA por defecto); esto lo re-sincroniza con lo que devuelve el backend,
       que es la fuente de verdad si el bróker lo renombró. */
    function ponerNombreBot(nombre) {
        if (!nombre) return;
        var titulo = document.getElementById('cotiaTitulo');
        if (titulo) titulo.textContent = nombre;
        if ($input && !$input.disabled) $input.placeholder = 'Escríbele a ' + nombre + '...';
    }

    function togglePanel() {
        abierto = !abierto;
        $panel.classList.toggle('abierto', abierto);
        var tip = document.getElementById('cotiaTooltip');
        if (tip) tip.style.display = 'none';
        if (abierto && !cargado) { abrirConversacion(); }
        if (abierto) { $input.focus(); }
    }

    function abrirConversacion() {
        mostrarTyping();
        post({action: 'abrir'}, function (data) {
            quitarTyping();
            cargado = true;
            ponerNombreBot(data.nombre_bot);
            if (data.error) {
                pintarMensaje(data.message || 'Asistente no disponible.', 'error-msg');
                return;
            }
            if (data.bloqueado) {
                bloquearWidget(data.mensaje_bloqueo);
                return;
            }
            if (data.historial && data.historial.length) {
                data.historial.forEach(function (m) {
                    pintarMensaje(m.contenido, m.role === 'human' ? 'humano' : 'bot',
                        m.role === 'ai' ? m.id : null, m.util);
                });
            } else {
                pintarMensaje(data.bienvenida, 'bot');
            }
            renderChips(data.planes);
            document.dispatchEvent(new CustomEvent('cotia:abierto', {detail: data}));
        });
    }

    /* Servicio inactivo (presupuesto/límite del tenant alcanzado): widget bloqueado */
    function bloquearWidget(mensaje) {
        var aviso = document.createElement('div');
        aviso.className = 'cotia-bloqueado';
        aviso.innerHTML = '<i class="fas fa-pause-circle"></i><div>' +
            (mensaje || 'Servicio inactivo.') + '</div>';
        $mensajes.appendChild(aviso);
        $input.disabled = true;
        $input.placeholder = 'Servicio inactivo';
        $btnEnviar.disabled = true;
        var chips = document.getElementById('cotiaChips');
        if (chips) chips.style.display = 'none';
        var reiniciar = document.getElementById('cotiaReiniciar');
        if (reiniciar) reiniciar.style.display = 'none';
    }

    /* Chips de productos: seleccionar un plan enfoca TODA la conversación en él.
       "Todos" vuelve a hablar de la cotización completa. Si además el cliente
       marcó checkboxes "comparar" en la página, esos planes son el foco. */
    var planSeleccionado = null;

    function planesFoco() {
        if (planSeleccionado) return String(planSeleccionado);
        // Checkboxes "Comparar este producto" marcados en la página de planes
        var marcados = [];
        document.querySelectorAll('input[name="comparar"]:checked').forEach(function (c) {
            marcados.push(c.value);
        });
        return marcados.join(',');
    }

    /* Los nombres de plan/aseguradora vienen de la BD y se insertan como HTML
       en el chip: se escapan para que un nombre con < o & no rompa el widget. */
    function esc(valor) {
        return String(valor === undefined || valor === null ? '' : valor)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function renderChips(planes) {
        var cont = document.getElementById('cotiaChips');
        if (!cont) return;
        cont.innerHTML = '';
        planSeleccionado = null;
        if (!planes || !planes.length) { cont.style.display = 'none'; return; }
        cont.style.display = 'flex';

        var chipTodos = document.createElement('button');
        chipTodos.type = 'button';
        chipTodos.className = 'cotia-chip activo';
        chipTodos.innerHTML = '<b>Todos</b>';
        chipTodos.title = 'Hablar de todos los planes de la cotización';
        chipTodos.addEventListener('click', function () {
            planSeleccionado = null;
            marcarChipActivo(cont, chipTodos);
        });
        cont.appendChild(chipTodos);

        planes.forEach(function (p) {
            var chip = document.createElement('button');
            chip.type = 'button';
            chip.className = 'cotia-chip';
            chip.title = p.nombre + ' — ' + p.aseguradora;
            /* El nombre del PLAN manda; la aseguradora va de apoyo. Al revés
               (como estaba) dos planes de la misma aseguradora se leían igual:
               "Vida Sana" y "Vida Sana", sin forma de distinguirlos. */
            var etiqueta = esc(p.nombre || p.aseguradora || 'Plan');
            var secundaria = (p.nombre && p.aseguradora) ? esc(p.aseguradora) : '';
            chip.innerHTML = '<b>' + etiqueta + '</b>' +
                (secundaria ? '<span class="cotia-chip-aseg">' + secundaria + '</span>' : '') +
                '<span class="cotia-chip-precio">$' + esc(p.total) +
                (p.periodo ? esc(p.periodo) : '') + '</span>';
            chip.addEventListener('click', function () {
                if (enviando) return;
                planSeleccionado = p.id;
                marcarChipActivo(cont, chip);
                $input.value = 'Explícame en detalle el plan "' + p.nombre + '" de ' + p.aseguradora +
                    ': qué cubre, deducibles y precio.';
                enviar();
            });
            cont.appendChild(chip);
        });
    }

    function marcarChipActivo(cont, chip) {
        cont.querySelectorAll('.cotia-chip').forEach(function (c) { c.classList.remove('activo'); });
        chip.classList.add('activo');
    }

    function reiniciarChat() {
        if (enviando) return;
        if (document.getElementById('cotiaConfirmReinicio')) return; // ya visible
        var caja = document.createElement('div');
        caja.className = 'cotia-confirm';
        caja.id = 'cotiaConfirmReinicio';
        caja.innerHTML =
            '<div class="cotia-confirm-texto">¿Reiniciar el chat? Se borra esta conversación ' +
            'y vuelvo a estudiar su cotización actual.</div>' +
            '<div class="cotia-confirm-botones">' +
            '<button type="button" class="cotia-btn-confirmar">Sí, reiniciar</button>' +
            '<button type="button" class="cotia-btn-cancelar">Cancelar</button>' +
            '</div>';
        caja.querySelector('.cotia-btn-confirmar').addEventListener('click', ejecutarReinicio);
        caja.querySelector('.cotia-btn-cancelar').addEventListener('click', function () {
            caja.remove();
        });
        $mensajes.appendChild(caja);
        scrollAbajo();
    }

    function ejecutarReinicio(listo) {
        $mensajes.innerHTML = '';
        mostrarTyping();
        post({action: 'reiniciar'}, function (data) {
            quitarTyping();
            if (data.error) {
                pintarMensaje(data.message || 'No se pudo reiniciar.', 'error-msg');
                if (listo) listo(false);
                return;
            }
            cargado = true;
            pintarMensaje(data.bienvenida, 'bot');
            renderChips(data.planes);
            $input.focus();
            if (listo) listo(true);
        });
    }

    function enviar() {
        if (enviando) return;
        var texto = ($input.value || '').trim();
        if (!texto) return;
        $input.value = '';
        pintarMensaje(texto, 'humano');
        if (window.cotiaDesvioVoz && window.cotiaDesvioVoz(texto)) return;
        enviando = true;
        $btnEnviar.disabled = true;
        mostrarTyping();

        /* Streaming si el navegador soporta leer el cuerpo por trozos; si no,
           el POST clásico de siempre (mismo endpoint, otra acción). */
        var turnoId = Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
        if (window.fetch && window.ReadableStream && window.TextDecoder) {
            enviarStream(texto, turnoId);
        } else {
            post({action: 'enviar', mensaje: texto, plan_ids: planesFoco(), turno_id: turnoId}, terminarEnvio);
        }
    }

    function terminarEnvio(data) {
        quitarTyping();
        enviando = false;
        $btnEnviar.disabled = false;
        if (data.error) {
            pintarMensaje(data.respuesta || data.message || 'No pude responder, inténtelo de nuevo.', 'error-msg');
        } else {
            pintarMensaje(data.respuesta, 'bot', data.mensaje_id);
        }
        $input.focus();
    }

    /* Respuesta en vivo por SSE: la etapa se muestra en el indicador de "typing"
       y el texto se va pintando conforme llega, en vez de esperar el turno
       completo (hasta 60s con un spinner). */
    function enviarStream(texto, turnoId) {
        var $burbuja = null, acumulado = '';

        function pintarParcial(delta) {
            if (!$burbuja) {
                quitarTyping();
                $burbuja = pintarMensaje('', 'bot');
            }
            acumulado += delta;
            $burbuja.innerHTML = formatearBot(acumulado);
            scrollAbajo();
        }

        function procesarEvento(carga) {
            if (carga.tipo === 'token') {
                pintarParcial(carga.texto || '');
            } else if (carga.tipo === 'etapa') {
                etiquetaTyping(carga.texto || '');
            } else if (carga.tipo === 'fin') {
                quitarTyping();
                enviando = false;
                $btnEnviar.disabled = false;
                if (carga.error) {
                    if ($burbuja) $burbuja.remove();
                    pintarMensaje(carga.respuesta || 'No pude responder, inténtelo de nuevo.', 'error-msg');
                } else if ($burbuja) {
                    /* Se reemplaza la burbuja parcial por la definitiva: así trae
                       su id y los botones de 👍/👎. */
                    $burbuja.remove();
                    pintarMensaje(carga.respuesta, 'bot', carga.mensaje_id);
                } else {
                    pintarMensaje(carga.respuesta, 'bot', carga.mensaje_id);
                }
                $input.focus();
            }
        }

        postStream({action: 'enviar_stream', mensaje: texto, plan_ids: planesFoco(), turno_id: turnoId},
            procesarEvento,
            function () {   // sin streaming utilizable → se reintenta el modo clásico
                if (!enviando) return;
                post({action: 'enviar', mensaje: texto, plan_ids: planesFoco(), turno_id: turnoId}, terminarEnvio);
            });
    }

    function feedback(mensajeId, util, contenedor) {
        post({action: 'feedback', mensaje_id: mensajeId, util: util ? 'true' : 'false'}, function () {
            var botones = contenedor.querySelectorAll('button');
            botones.forEach(function (b) { b.classList.remove('elegido'); b.disabled = true; });
            contenedor.querySelector(util ? '.cotia-fb-si' : '.cotia-fb-no').classList.add('elegido');
        });
    }

    /* Render seguro de markdown básico (negritas y viñetas) en respuestas del bot:
       primero se escapa TODO el HTML y recién después se aplican los reemplazos. */
    /* Contactos como accesos directos: correo → mailto, teléfono → WhatsApp */
    function enlazarContactos(html) {
        html = html.replace(/([a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,})/g,
            '<a href="mailto:$1" target="_blank" rel="noopener">$1</a>');
        html = html.replace(/(^|[\s(])(\+?593\s?\d{8,10}|09\d{8})(?=$|[\s).,;<])/gm,
            function (m, pre, num) {
                var d = num.replace(/\D/g, '');
                if (d.indexOf('09') === 0) d = '593' + d.slice(1);        // 099… → 59399…
                if (d.indexOf('5930') === 0) d = '593' + d.slice(4);      // +593 0 99… mal guardado
                return pre + '<a href="https://wa.me/' + d + '" target="_blank" rel="noopener">' +
                    num + ' <i class="fab fa-whatsapp"></i></a>';
            });
        return html;
    }

    function formatearBot(texto) {
        var esc = String(texto)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
        esc = esc.replace(/\*\*([^*\n]+)\*\*/g, '<b>$1</b>');       // **negrita**
        esc = enlazarContactos(esc);
        var lineas = esc.split('\n');
        var html = '', enLista = false;
        lineas.forEach(function (l) {
            var t = l.trim();
            if (/^-{3,}$/.test(t)) {                                 // --- separador
                if (enLista) { html += '</ul>'; enLista = false; }
                html += '<hr class="cotia-sep">';
                return;
            }
            var m = l.match(/^\s*[*\-•]\s+(.*)$/);                   // * viñeta / - viñeta
            if (m) {
                if (!enLista) { html += '<ul style="margin:4px 0 4px 18px;padding:0">'; enLista = true; }
                html += '<li>' + m[1] + '</li>';
            } else {
                if (enLista) { html += '</ul>'; enLista = false; }
                if (t === '') return;
                // Línea que es SOLO una negrita → encabezado de bloque (plan/aseguradora)
                if (/^<b>[^<]+<\/b>:?$/.test(t)) {
                    html += '<div class="cotia-h">' + t + '</div>';
                } else {
                    html += '<div>' + l + '</div>';
                }
            }
        });
        if (enLista) { html += '</ul>'; }
        return html || esc;
    }

    function pintarMensaje(texto, clase, mensajeId, utilPrevio) {
        var div = document.createElement('div');
        div.className = 'cotia-msg ' + clase;
        if (clase === 'bot') {
            div.innerHTML = formatearBot(texto);
        } else {
            div.textContent = texto;
        }
        $mensajes.appendChild(div);

        // 👍/👎 solo en respuestas del asistente
        if (clase === 'bot' && mensajeId) {
            var fb = document.createElement('div');
            fb.className = 'cotia-feedback';
            fb.innerHTML =
                '<button type="button" class="cotia-fb-si" title="Respuesta útil">👍</button>' +
                '<button type="button" class="cotia-fb-no" title="No me sirvió">👎</button>';
            fb.querySelector('.cotia-fb-si').addEventListener('click', function () {
                feedback(mensajeId, true, fb);
            });
            fb.querySelector('.cotia-fb-no').addEventListener('click', function () {
                feedback(mensajeId, false, fb);
            });
            if (utilPrevio === true || utilPrevio === false) {
                fb.querySelectorAll('button').forEach(function (b) { b.disabled = true; });
                fb.querySelector(utilPrevio ? '.cotia-fb-si' : '.cotia-fb-no').classList.add('elegido');
            }
            $mensajes.appendChild(fb);
        }
        scrollAbajo();
        return div;
    }

    function mostrarTyping() {
        var t = document.createElement('div');
        t.className = 'cotia-typing';
        t.id = 'cotiaTyping';
        t.innerHTML = '<span></span><span></span><span></span>';
        $mensajes.appendChild(t);
        scrollAbajo();
        return t;
    }

    /* Etapa en curso ("Revisando tu cotización…") junto a los puntitos: el
       cliente ve QUÉ está haciendo el asistente mientras no llega texto. */
    function etiquetaTyping(texto) {
        var t = document.getElementById('cotiaTyping') || mostrarTyping();
        var $et = t.querySelector('.cotia-typing-etapa');
        if (!$et) {
            $et = document.createElement('em');
            $et.className = 'cotia-typing-etapa';
            t.appendChild($et);
        }
        $et.textContent = texto;
        scrollAbajo();
    }

    function quitarTyping() {
        var t = document.getElementById('cotiaTyping');
        if (t) t.remove();
    }

    function scrollAbajo() {
        $mensajes.scrollTop = $mensajes.scrollHeight;
    }

    function cuerpoPost(datos) {
        if (window.COTIA_COTPK && !datos.cotpk) { datos.cotpk = window.COTIA_COTPK; }
        /* Asistencia médica: la cotización se resuelve por token firmado. */
        if (window.COTIA_TOKEN && !datos.token) { datos.token = window.COTIA_TOKEN; }
        datos.etapa = window.COTIA_ETAPA || 'planes';
        datos.origen = window.COTIA_ORIGEN || 'cotizacion';
        if (window.COTIA_PANTALLA) { datos.pantalla = window.COTIA_PANTALLA; }
        if (window.COTIA_CP) { datos.cp = window.COTIA_CP; }
        datos.ventana = VENTANA;
        return Object.keys(datos).map(function (k) {
            return encodeURIComponent(k) + '=' + encodeURIComponent(datos[k]);
        }).join('&');
    }

    /* POST que lee la respuesta SSE por trozos. `onFallo` se llama cuando el
       servidor no responde en modo evento (p.ej. un proxy que acumula el
       cuerpo o un error 4xx/5xx): ahí el chat sigue por el camino clásico. */
    function postStream(datos, onEvento, onFallo) {
        fetch(URL_CHAT, {
            method: 'POST',
            headers: {'Content-Type': 'application/x-www-form-urlencoded'},
            credentials: 'same-origin',
            body: cuerpoPost(datos)
        }).then(function (r) {
            var tipo = (r.headers.get('Content-Type') || '');
            if (!r.ok || !r.body || tipo.indexOf('text/event-stream') === -1) {
                onFallo();
                return;
            }
            var lector = r.body.getReader(), decoder = new TextDecoder('utf-8'), buffer = '';

            function leer() {
                return lector.read().then(function (res) {
                    if (res.done) return;
                    buffer += decoder.decode(res.value, {stream: true});
                    var partes = buffer.split('\n\n');
                    buffer = partes.pop();
                    partes.forEach(function (bloque) {
                        var linea = bloque.replace(/^data:\s?/, '').trim();
                        if (!linea) return;
                        try { onEvento(JSON.parse(linea)); } catch (e) { /* trozo incompleto */ }
                    });
                    return leer();
                });
            }
            return leer();
        }).catch(function () {
            onFallo();
        });
    }

    function post(datos, cb) {
        var body = cuerpoPost(datos);
        fetch(URL_CHAT, {
            method: 'POST',
            headers: {'Content-Type': 'application/x-www-form-urlencoded'},
            credentials: 'same-origin',
            body: body
        }).then(function (r) { return r.json(); }).then(cb).catch(function () {
            quitarTyping();
            enviando = false;
            if ($btnEnviar) $btnEnviar.disabled = false;
            pintarMensaje('Error de conexión. Inténtelo de nuevo.', 'error-msg');
        });
    }
})();
