/* Página del Laboratorio de voz de un agente (Cotimédica, Advisor…). Lo
   propio de cada agente sale del HTML: data-bot, data-muestra (la frase de las
   muestras) y, si existe, el selector de cotización de prueba (#vslCotizacion).
   - Formulario de la configuración de voz del agente: guardar, escuchar voces.
   - Llamada de prueba con la ventana compartida (ventana.js) y el motor que
     resulta del formulario: voz gratis o credencial TTS → cerebro del chatbot
     (chatbot-voz.js); credencial Live → Gemini Live (motor.js).
   - Métricas, transcripción y eventos de cada turno. */
(function () {
    'use strict';

    var raiz = document.getElementById('vslLab');
    if (!raiz) return;

    var URL_LAB = raiz.dataset.url;
    var CSRF = (raiz.querySelector('input[name=csrfmiddlewaretoken]') || {}).value || '';
    function $(id) { return document.getElementById(id); }

    var form = $('vslConfig');
    var metricas = {latencias: [], tokens: 0, turnos: 0};
    var motorPintado = false;
    var motorActual = 'chatbot';

    /* ── Utilidades ───────────────────────────────────────────────────── */
    // Cotización de prueba con buscador (select2 viene en la base del sistema).
    var selCotizacion = $('vslCotizacion');
    if (selCotizacion && window.jQuery && window.jQuery.fn.select2) {
        window.jQuery('#vslCotizacion').select2({width: '100%', placeholder: 'Busca por número o nombre'});
    }

    // API Key del chatbot elegida para la prueba: va en cada pedido (vacío = la del entorno).
    var selChatbot = $('vslChatbot');
    function conChatbot(fd) {
        if (selChatbot) fd.append('credencial_chatbot', selChatbot.value);
        return fd;
    }

    function post(datos, senal) {
        var fd = conChatbot(new FormData());
        fd.append('csrfmiddlewaretoken', CSRF);
        Object.keys(datos).forEach(function (k) { fd.append(k, datos[k]); });
        return fetch(URL_LAB, {method: 'POST', body: fd, credentials: 'same-origin', signal: senal})
            .then(function (r) { return r.json(); });
    }

    function el(tag, clase, texto) {
        var n = document.createElement(tag);
        if (clase) n.className = clase;
        if (texto !== undefined && texto !== null) n.textContent = texto;
        return n;
    }

    function percentil(lista, p) {
        if (!lista.length) return null;
        var o = lista.slice().sort(function (a, b) { return a - b; });
        return o[Math.min(o.length - 1, Math.floor(o.length * p))];
    }

    function log(texto) {
        var caja = $('vslLog');
        caja.textContent = (texto + '\n' + caja.textContent).slice(0, 8000);
    }

    /* ── Configuración global ─────────────────────────────────────────── */
    function valoresConfig() {
        var datos = {};
        Array.prototype.forEach.call(form.elements, function (c) {
            if (!c.name) return;
            datos[c.name] = c.type === 'checkbox' ? String(c.checked) : c.value;
        });
        return datos;
    }

    function pintarValor(input) {
        var etiqueta = form.querySelector('[data-valor="' + input.id + '"]');
        if (!etiqueta) return;
        var dec = Number(input.dataset.decimales || 0);
        etiqueta.textContent = Number(input.value).toFixed(dec) + (input.dataset.unidad || '');
    }

    form.querySelectorAll('input[type="range"]').forEach(function (r) {
        r.addEventListener('input', function () { pintarValor(r); });
        pintarValor(r);
    });

    form.addEventListener('submit', function (e) {
        e.preventDefault();
        var estado = $('estadoGuardado');
        var btn = $('btnGuardarConfig');
        btn.disabled = true;
        estado.className = 'vsl-guardado';
        estado.textContent = 'Guardando…';
        var datos = valoresConfig();
        datos.action = 'guardar_config';
        post(datos).then(function (r) {
            estado.className = 'vsl-guardado ' + (r.error ? 'vsl-mal' : 'vsl-ok');
            estado.textContent = r.message;
            if (!r.error && window.IAVersiones) window.IAVersiones.refrescar();
        }).catch(function () {
            estado.className = 'vsl-guardado vsl-mal';
            estado.textContent = 'No se pudo guardar. Revisa tu conexión.';
        }).then(function () { btn.disabled = false; });
    });

    /* ── Escuchar una voz antes de elegirla ───────────────────────────── */
    var audioMuestra = $('vslMuestra');
    var FRASE_MUESTRA = raiz.dataset.muestra || ('Hola, soy ' + raiz.dataset.bot + '.');

    // Gemini TTS manda PCM crudo de 16 bits (audio/L16): se le pone cabecera WAV.
    function wavDePcm(base64, tasa) {
        var bin = atob(base64), n = bin.length, buf = new ArrayBuffer(44 + n), v = new DataView(buf), i;
        function txt(pos, t) { for (i = 0; i < t.length; i++) v.setUint8(pos + i, t.charCodeAt(i)); }
        txt(0, 'RIFF'); v.setUint32(4, 36 + n, true); txt(8, 'WAVE'); txt(12, 'fmt ');
        v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
        v.setUint32(24, tasa, true); v.setUint32(28, tasa * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
        txt(36, 'data'); v.setUint32(40, n, true);
        for (i = 0; i < n; i++) v.setUint8(44 + i, bin.charCodeAt(i));
        return new Blob([buf], {type: 'audio/wav'});
    }

    function cargarMuestra(r) {
        // La muestra anterior ocupaba memoria hasta cerrar la pestaña.
        if (audioMuestra.src && audioMuestra.src.indexOf('blob:') === 0) URL.revokeObjectURL(audioMuestra.src);
        if (/L16|pcm/i.test(r.mime)) {
            audioMuestra.src = URL.createObjectURL(wavDePcm(r.audio, Number((r.mime.match(/rate=(\d+)/) || [0, 24000])[1])));
        } else {
            audioMuestra.src = 'data:' + r.mime + ';base64,' + r.audio;
        }
    }
    $('btnEscucharVoz').addEventListener('click', function () {
        var btn = this;
        var voz = $('cfgVoz').value;
        var estado = $('estadoMuestra');
        btn.disabled = true;
        estado.textContent = 'Preparando la voz ' + voz + '…';
        post({action: 'probar_voz', voz: voz, credencial: $('cfgCredencial').value}).then(function (r) {
            if (r.error) { estado.textContent = r.message; return; }
            cargarMuestra(r);
            estado.textContent = 'Escuchando a ' + voz;
            return audioMuestra.play();
        }).catch(function () {
            estado.textContent = 'No se pudo reproducir la muestra.';
        }).then(function () { btn.disabled = false; });
    });
    audioMuestra.addEventListener('ended', function () { $('estadoMuestra').textContent = ''; });

    /* ── Voces gratis: las que tiene instaladas este navegador ─────────── */
    var selNavegador = $('cfgVozNavegador');
    function llenarVocesNavegador() {
        if (!window.speechSynthesis) return;
        var voces = window.speechSynthesis.getVoices().filter(function (v) { return /^es([-_]|$)/i.test(v.lang); });
        if (!voces.length) return;
        var elegida = selNavegador.value || selNavegador.dataset.guardada;
        while (selNavegador.options.length > 1) selNavegador.remove(1);
        voces.forEach(function (v) {
            selNavegador.add(new Option(v.name + ' · ' + v.lang, v.name, false, v.name === elegida));
        });
        if (elegida && selNavegador.value !== elegida) {
            selNavegador.add(new Option(elegida + ' (no está en este equipo)', elegida, false, true));
        }
        if (motorPintado) pintarMotor();   // las voces del navegador llegan tarde
    }
    llenarVocesNavegador();
    if (window.speechSynthesis) window.speechSynthesis.addEventListener('voiceschanged', llenarVocesNavegador);

    $('btnEscucharNavegador').addEventListener('click', function () {
        if (!window.speechSynthesis) { $('estadoMuestra').textContent = 'Este navegador no tiene voces.'; return; }
        window.speechSynthesis.cancel();
        var u = new SpeechSynthesisUtterance(FRASE_MUESTRA);
        var voz = window.VidaSanaVozNavegador(selNavegador.value);
        if (voz) { u.voice = voz; u.lang = voz.lang; } else { u.lang = 'es-EC'; }
        u.onend = function () { $('estadoMuestra').textContent = ''; };
        $('estadoMuestra').textContent = 'Escuchando ' + (voz ? voz.name : 'la voz en español del navegador');
        window.speechSynthesis.speak(u);
    });

    /* ── Métricas y transcripción ─────────────────────────────────────── */
    function registrarTurno(t) {
        metricas.turnos += 1;
        if (t.primerAudioMs !== null && t.primerAudioMs !== undefined && t.entrada !== 'saludo') {
            metricas.latencias.push(t.primerAudioMs);
        }
        metricas.tokens += (t.uso.entrada || 0) + (t.uso.salida || 0) + (t.uso.pensamiento || 0);

        var tabla = $('vslTablaTurnos');
        var vacio = tabla.querySelector('.vsl-vacio');
        if (vacio) vacio.remove();
        var fila = el('tr');
        fila.appendChild(el('td', '', String(metricas.turnos)));
        fila.appendChild(el('td', '', t.motor + (t.entrada !== 'voz' ? ' · ' + t.entrada : '') + (t.interrumpido ? ' · cortado' : '')));
        var ms = t.primerAudioMs;
        var celda = el('td', '', ms === null || ms === undefined ? '—' : (ms / 1000).toFixed(2) + ' s');
        if (ms) celda.className = ms <= 1500 ? 'vsl-rapido' : (ms > 3000 ? 'vsl-lento' : '');
        fila.appendChild(celda);
        fila.appendChild(el('td', '', t.herramientas.map(function (h) { return h.n + ' ' + h.ms + 'ms'; }).join(', ') || '—'));
        fila.appendChild(el('td', '', t.audioS ? t.audioS.toFixed(1) + ' s' : '—'));
        tabla.insertBefore(fila, tabla.firstChild);

        var p50 = percentil(metricas.latencias, 0.5), p90 = percentil(metricas.latencias, 0.9);
        $('kpiP50').textContent = p50 === null ? '—' : (p50 / 1000).toFixed(2) + ' s';
        $('kpiP90').textContent = p90 === null ? '—' : (p90 / 1000).toFixed(2) + ' s';
        $('kpiTurnos').textContent = String(metricas.turnos);
        $('kpiTokens').textContent = metricas.tokens.toLocaleString('es-EC');

        var caja = $('vslTranscripcion');
        if (t.humano) {
            var h = el('div', 'vsl-tr');
            h.appendChild(el('b', '', t.entrada === 'texto' ? 'Cliente (texto)' : 'Cliente'));
            h.appendChild(document.createTextNode(t.humano));
            caja.appendChild(h);
        }
        if (t.ia) {
            var a = el('div', 'vsl-tr vsl-tr-ia');
            a.appendChild(el('b', '', raiz.dataset.bot + (t.interrumpido ? ' (interrumpido)' : '')));
            a.appendChild(document.createTextNode(t.ia));
            caja.appendChild(a);
        }
        caja.scrollTop = caja.scrollHeight;
    }

    /* ── Motor que resulta del formulario ─────────────────────────────── */
    var MODOS_SERVIDOR = ['edge', 'piper'];
    function esServidor() { return MODOS_SERVIDOR.indexOf($('cfgModo').value) >= 0; }

    function motorDelFormulario() {
        if (esServidor()) return {motor: 'chatbot', voz: $('cfgModo').value};
        if ($('cfgModo').value !== 'ia') return {motor: 'chatbot', voz: 'navegador'};
        var opcion = $('cfgCredencial').selectedOptions[0];
        if (!opcion || !opcion.value) return {motor: '', voz: ''};
        return {motor: opcion.dataset.live === '1' ? 'live' : 'chatbot', voz: 'ia'};
    }

    /* Con IA de voz se ven la credencial y las voces de Gemini (y los ajustes
       de Live si la credencial es Live); con voz gratis, las del navegador. */
    function mostrarBloques() {
        var m = motorDelFormulario(), ia = $('cfgModo').value === 'ia', servidor = esServidor();
        form.querySelectorAll('.vsl-solo-ia').forEach(function (n) { n.hidden = !ia; });
        form.querySelectorAll('.vsl-solo-gratis').forEach(function (n) { n.hidden = ia || servidor; });
        form.querySelectorAll('.vsl-solo-servidor').forEach(function (n) { n.hidden = !servidor; });
        form.querySelectorAll('.vsl-solo-live').forEach(function (n) { n.hidden = m.motor !== 'live'; });
        $('vslModoAyuda').innerHTML = servidor
            ? '<b>Responde el chatbot del entorno</b> y la voz sale de tu servidor propio (' + (m.voz === 'edge' ? 'Edge: voces neuronales, incluidas las de Ecuador' : 'Piper: voces locales, sin internet') + '). Costo de voz: $0 por frase; solo se paga lo que responde el chatbot.'
            : !ia
            ? '<b>Responde el chatbot del entorno</b> (el mismo del chat escrito) y habla con la voz del navegador. Costo de voz: $0; solo se paga lo que responde el chatbot.'
            : m.motor === 'live'
                ? '<b>Responde Gemini Live</b> con su propio cerebro (no usa el chatbot). Voz más natural y cobra audio de entrada y salida.'
                : m.motor === 'chatbot'
                    ? '<b>Responde el chatbot del entorno</b> y la voz de IA lee cada frase. Se paga el chatbot más la voz.'
                    : 'Elige una credencial de "Asistente de voz" (se crean en API Keys).';
    }

    function textoOpcion(id) {
        var sel = $(id), o = sel && sel.selectedOptions[0];
        return o && o.value ? o.textContent.trim() : '';
    }

    /* ── "Qué usa la voz": cerebro, voz y escucha de ESTA prueba (formulario, al
       instante) y lo publicado para los clientes (servidor, vslMotorDatos). Cada
       fila dice la credencial, el modelo aparte, el costo y dónde se configura. ── */
    var MOTOR = (function () {
        var nodo = $('vslMotorDatos');
        try { return nodo ? JSON.parse(nodo.textContent) : {}; } catch (e) { return {}; }
    })();
    var URL_API_KEYS = '/ia/admin/credenciales/';
    var ETIQUETAS_COSTO = {pago: ['vsl-tag-pago', 'Se cobra por uso'], gratis: ['vsl-tag-gratis', '$0'],
                           prueba: ['vsl-tag-prueba', 'Solo esta prueba'], error: ['vsl-tag-error', 'Revisar']};

    function deOpcion(id) {
        var o = $(id) && $(id).selectedOptions[0];
        return o && o.value ? {nombre: o.dataset.nombre || o.textContent.trim(), modelo: o.dataset.modelo || ''} : null;
    }

    function fila(caja, d) {
        var f = el('div', 'vsl-motor-fila' + (d.costo === 'error' ? ' vsl-motor-fila-error' : ''));
        var ico = el('span', 'vsl-motor-ico');
        ico.appendChild(el('i', 'fas ' + d.icono));
        ico.firstChild.setAttribute('aria-hidden', 'true');
        f.appendChild(ico);
        var cuerpo = el('div', 'vsl-motor-cuerpo');
        var cab = el('div', 'vsl-motor-cab');
        cab.appendChild(el('span', 'vsl-motor-etq', d.etiqueta));
        if (d.url) {
            var a = el('a', 'vsl-motor-cfg', 'Configurar');
            a.href = d.url;
            a.title = d.donde || '';
            if (d.url.charAt(0) !== '#') { a.target = '_blank'; a.rel = 'noopener'; }
            cab.appendChild(a);
        }
        cuerpo.appendChild(cab);
        cuerpo.appendChild(el('div', 'vsl-motor-nombre', d.nombre));
        var meta = el('div', 'vsl-motor-meta');
        if (d.modelo) meta.appendChild(el('code', 'vsl-motor-modelo', d.modelo));
        if (d.detalle) meta.appendChild(el('span', 'vsl-motor-detalle', d.detalle));
        (d.costos || (d.costo ? [d.costo] : [])).forEach(function (c) {
            var t = ETIQUETAS_COSTO[c];
            if (t) meta.appendChild(el('span', 'vsl-tag ' + t[0], t[1]));
        });
        if (meta.childNodes.length) cuerpo.appendChild(meta);
        f.appendChild(cuerpo);
        caja.appendChild(f);
    }

    function grupo(titulo, nota) {
        var g = el('div', 'vsl-motor-grupo');
        g.appendChild(el('span', 'vsl-motor-grupo-t', titulo));
        if (nota) g.appendChild(el('span', 'vsl-motor-grupo-n', nota));
        info.appendChild(g);
        var caja = el('div', 'vsl-motor-filas');
        info.appendChild(caja);
        return caja;
    }

    var info = $('vslMotorInfo');

    function pintarMotor() {
        mostrarBloques();
        if (!info) return;
        var m = motorDelFormulario();
        info.innerHTML = '';
        var prueba = grupo('Esta prueba', 'lo que está en pantalla, guardado o no');
        var donde = 'Se elige en "2 · Quién responde y con qué voz"; las llaves, en API Keys';

        if (!m.motor) {
            fila(prueba, {icono: 'fa-volume-up', etiqueta: 'Voz', nombre: 'Elige una credencial de "Asistente de voz"',
                          costo: 'error', url: URL_API_KEYS, donde: donde});
        } else if (m.motor === 'live') {
            var live = deOpcion('cfgCredencial') || {};
            fila(prueba, {icono: 'fa-bolt', etiqueta: 'Cerebro y voz (Gemini Live)', nombre: live.nombre || '',
                          modelo: live.modelo, detalle: 'voz ' + $('cfgVoz').value, costo: 'pago', url: URL_API_KEYS, donde: donde});
        } else {
            var otra = deOpcion('vslChatbot');
            if (otra) {
                fila(prueba, {icono: 'fa-brain', etiqueta: 'Cerebro', nombre: otra.nombre, modelo: otra.modelo,
                              costos: ['prueba', 'pago'], url: '#vslChatbot', donde: 'Se elige arriba en "Cerebro de la prueba"'});
            } else if (MOTOR.chatbot) {
                fila(prueba, {icono: 'fa-brain', etiqueta: 'Cerebro', nombre: MOTOR.chatbot.nombre, modelo: MOTOR.chatbot.modelo,
                              detalle: 'API Key del bróker', costo: 'pago', url: '/ia/admin/configuracion/',
                              donde: 'Asistente IA → Asistente por empresa'});
            } else {
                fila(prueba, {icono: 'fa-brain', etiqueta: 'Cerebro', nombre: 'Este entorno no tiene API Key de chatbot',
                              detalle: 'elige una en "Cerebro de la prueba" o configúrala en el entorno', costo: 'error',
                              url: '/ia/admin/configuracion/', donde: 'Asistente IA → Asistente por empresa'});
            }
            if (m.voz === 'ia') {
                var cv = deOpcion('cfgCredencial') || {};
                fila(prueba, {icono: 'fa-volume-up', etiqueta: 'Voz · con IA', nombre: cv.nombre || '', modelo: cv.modelo,
                              detalle: 'voz ' + $('cfgVoz').value, costo: 'pago', url: '#cfgModo', donde: donde});
            } else if (m.voz === 'edge' || m.voz === 'piper') {
                fila(prueba, {icono: 'fa-volume-up', etiqueta: 'Voz · sin IA', nombre: 'Servidor ' + (m.voz === 'edge' ? 'Edge' : 'Piper'),
                              detalle: textoOpcion('cfgVozServidor') || 'voz por defecto', costo: 'gratis',
                              url: '/ia/admin/configuracion-sistema/', donde: 'La URL del servidor está en IA del sistema'});
            } else {
                fila(prueba, {icono: 'fa-volume-up', etiqueta: 'Voz · sin IA', nombre: 'Voz del navegador',
                              detalle: textoOpcion('cfgVozNavegador') || 'la mejor en español del equipo', costo: 'gratis',
                              url: '#cfgVozNavegador', donde: 'Se elige en "2 · Quién responde y con qué voz"'});
            }
            // Escucha: Chrome/Edge/Safari transcriben solos; Opera/Brave/Firefox, el servidor con
            // la llave de la credencial de voz si es de Gemini (si no, otra Gemini de API Keys).
            var modoEscucha = $('cfgTranscripcion') ? $('cfgTranscripcion').value : 'servidor';
            var cred = $('cfgCredencial').selectedOptions[0];
            var llave = cred && cred.value && cred.dataset.gemini === '1' ? deOpcion('cfgCredencial') : MOTOR.respaldo_transcripcion;
            var nota = 'en Opera, Brave y Firefox; Chrome, Edge y Safari transcriben solos y gratis';
            if (modoEscucha === 'servidor' && llave) {
                fila(prueba, {icono: 'fa-microphone', etiqueta: 'Escucha · con IA', nombre: llave.nombre,
                              modelo: MOTOR.modelo_transcripcion, detalle: nota, costo: 'pago',
                              url: '#cfgTranscripcion', donde: 'Se elige en "3 · Cómo escucha al cliente"'});
            } else if (modoEscucha === 'propio' && MOTOR.whisper_disponible) {
                fila(prueba, {icono: 'fa-microphone', etiqueta: 'Escucha · sin IA', nombre: 'Whisper en servidor propio',
                              detalle: nota, costo: 'gratis', url: '/ia/admin/configuracion-sistema/',
                              donde: 'La URL del servidor está en IA del sistema'});
            } else {
                fila(prueba, {icono: 'fa-microphone', etiqueta: 'Escucha · sin IA', nombre: 'Whisper dentro del navegador',
                              detalle: nota + ' (la primera vez descarga el modelo)', costo: 'gratis',
                              url: '#cfgTranscripcion', donde: 'Se elige en "3 · Cómo escucha al cliente"'});
            }
        }

        var cli = MOTOR.clientes;
        if (cli) {
            var caja = grupo('Clientes hoy' + (MOTOR.version ? ' · v' + MOTOR.version : ''),
                             cli.activo ? 'versión publicada' : 'botón Hablar oculto para los clientes');
            fila(caja, {icono: 'fa-volume-up', etiqueta: cli.voz.costo === 'pago' ? 'Voz · con IA' : 'Voz · sin IA',
                        nombre: cli.voz.nombre, modelo: cli.voz.modelo,
                        detalle: cli.voz.detalle, costo: cli.voz.costo});
            fila(caja, {icono: 'fa-microphone', etiqueta: cli.escucha.costo === 'pago' ? 'Escucha · con IA' : 'Escucha · sin IA',
                        nombre: cli.escucha.nombre, modelo: cli.escucha.modelo,
                        detalle: cli.escucha.detalle, costo: cli.escucha.costo || 'pago'});
        }
    }
    ['cfgModo', 'cfgCredencial', 'cfgVoz', 'cfgVozServidor', 'cfgVozNavegador', 'cfgTranscripcion', 'vslChatbot'].forEach(function (id) {
        if ($(id)) $(id).addEventListener('change', pintarMotor);
    });
    $('cfgModo').addEventListener('change', function () { if (esServidor()) cargarVocesServidor(); });
    pintarMotor();
    motorPintado = true;

    /* ── Voces del servidor propio (Edge / Piper): la lista sale del servidor ── */
    var selServidor = $('cfgVozServidor');
    var vocesCargadas = '';
    function cargarVocesServidor() {
        var modo = $('cfgModo').value;
        if (vocesCargadas === modo) return;
        var elegida = selServidor.dataset.guardada;
        selServidor.innerHTML = '<option value="">Cargando voces…</option>';
        post({action: 'voces_servidor', modo: modo}).then(function (r) {
            selServidor.innerHTML = '';
            if (r.error) {
                selServidor.add(new Option('Sin voces: ' + r.message, ''));
                return;
            }
            vocesCargadas = modo;
            var hay = r.voces.some(function (v) { return v[0] === elegida; });
            r.voces.forEach(function (v) {
                var preferida = hay ? v[0] === elegida : v[0] === r.defecto;
                selServidor.add(new Option(v[1] + (v[0] === r.defecto ? ' (por defecto)' : ''), v[0], false, preferida));
            });
            pintarMotor();
        }).catch(function () { selServidor.innerHTML = '<option value="">No se pudo conectar</option>'; });
    }
    if (esServidor()) cargarVocesServidor();

    $('btnEscucharServidor').addEventListener('click', function () {
        var btn = this, estado = $('estadoMuestra');
        btn.disabled = true;
        estado.textContent = 'Pidiendo la voz al servidor…';
        post({action: 'probar_servidor', modo: $('cfgModo').value, voz_servidor: selServidor.value}).then(function (r) {
            if (r.error) { estado.textContent = r.message; return; }
            cargarMuestra(r);
            estado.textContent = 'Escuchando ' + (selServidor.value || 'la voz por defecto');
            return audioMuestra.play();
        }).catch(function () { estado.textContent = 'No se pudo reproducir la muestra.'; })
          .then(function () { btn.disabled = false; });
    });

    /* ── Motores ──────────────────────────────────────────────────────── */
    function sesionDeLaboratorio(handle) {
        var datos = valoresConfig();
        datos.action = 'sesion';
        if (selCotizacion) datos.cotizacion_id = selCotizacion.value;
        if (handle) {   // reconexión: misma conversación, misma sesión de Google
            datos.handle = handle;
            datos.conversacion_id = sesionDeLaboratorio.conversacion;
        }
        return post(datos).then(function (r) {
            if (!r.error) sesionDeLaboratorio.conversacion = r.conversacion_id;
            return r;
        });
    }

    function pedirSse(datos, senal) {
        var fd = conChatbot(new FormData());
        fd.append('csrfmiddlewaretoken', CSRF);
        Object.keys(datos).forEach(function (k) { fd.append(k, datos[k]); });
        return fetch(URL_LAB, {method: 'POST', body: fd, credentials: 'same-origin', signal: senal});
    }

    function crearMotor(callbacks) {
        motorActual = motorDelFormulario().motor || 'chatbot';
        if (motorActual === 'chatbot') {
            return window.VidaSanaChatbotVoz(Object.assign({
                pedirSesion: function () { return sesionDeLaboratorio(); },
                preguntar: function (texto, senal) {
                    return pedirSse({action: 'preguntar', conversacion_id: sesionDeLaboratorio.conversacion,
                                     mensaje: texto}, senal);
                },
                decir: function (texto, senal) {
                    return post({action: 'decir', conversacion_id: sesionDeLaboratorio.conversacion, texto: texto,
                                 modo: $('cfgModo').value, credencial: $('cfgCredencial').value, voz: $('cfgVoz').value,
                                 voz_servidor: $('cfgVozServidor').value}, senal);
                },
                alError: function (detalle) {
                    post({action: 'error_cliente', conversacion_id: sesionDeLaboratorio.conversacion, detalle: detalle});
                },
                reportarVoz: function (datos) {
                    return post(Object.assign({action: 'voz_reporte', conversacion_id: sesionDeLaboratorio.conversacion}, datos));
                },
                // Opera, Brave y Firefox: la frase (WAV) la transcribe el servidor, como en el cotizador.
                transcribir: function (wav) {
                    var fd = conChatbot(new FormData());
                    fd.append('csrfmiddlewaretoken', CSRF);
                    fd.append('action', 'transcribir');
                    if ($('cfgTranscripcion')) fd.append('transcripcion', $('cfgTranscripcion').value);
                    fd.append('conversacion_id', sesionDeLaboratorio.conversacion);
                    fd.append('credencial', $('cfgCredencial').value);
                    fd.append('audio', wav, 'frase.wav');
                    return fetch(URL_LAB, {method: 'POST', body: fd, credentials: 'same-origin'})
                        .then(function (r) { return r.json(); });
                },
                guardarTurno: function () { /* el chat ya lo guardó */ }
            }, callbacks));
        }
        return window.VidaSanaMotor(Object.assign({
            urlWorklet: raiz.dataset.worklet,
            pedirSesion: sesionDeLaboratorio,
            ejecutarTool: function (nombre, args) {
                return post({action: 'tool', conversacion_id: sesionDeLaboratorio.conversacion,
                             nombre: nombre, args: JSON.stringify(args)});
            },
            alError: function (detalle) {
                post({action: 'error_cliente', conversacion_id: sesionDeLaboratorio.conversacion, detalle: detalle});
            },
            guardarTurno: function (t) {
                return post({
                    action: 'turno', conversacion_id: sesionDeLaboratorio.conversacion, modelo: t.modelo, turno_id: t.turnoId,
                    humano: t.entrada === 'saludo' ? '' : t.humano, ia: t.ia,
                    metricas: JSON.stringify({primer_audio_ms: t.primerAudioMs, audio_s: Math.round(t.audioS * 10) / 10,
                                              herramientas: t.herramientas, interrumpido: t.interrumpido, entrada: t.entrada}),
                    uso: JSON.stringify(t.uso)
                });
            }
        }, callbacks));
    }

    function bloquearPrueba(si) {
        [selCotizacion, selChatbot, $('cfgModo'), $('cfgCredencial')].forEach(function (n) { if (n) n.disabled = si; });
    }

    var ventana = window.VidaSanaVentana($('vslVentana'), {
        nombreBot: raiz.dataset.bot,
        estiloAvatar: $('cfgEstilo').value,
        rotulo: $('cfgRotulo').value,
        crearMotor: crearMotor,
        alTurno: registrarTurno,
        alLog: log,
        alIniciar: function () {
            bloquearPrueba(true);
            $('vslTranscripcion').innerHTML = '';
        },
        alFin: function () { bloquearPrueba(false); }
    });

    $('cfgRotulo').addEventListener('input', function () { ventana.cambiarRotulo(this.value.trim()); });
    $('cfgEstilo').addEventListener('change', function () { ventana.cambiarEstilo(this.value); pintarEstilos(); });

    /* Galería de imágenes: cada opción se dibuja con el MISMO componente del
       avatar (avatar.js), sin copias del dibujo; al tocarla se elige. */
    var tarjetasEstilo = [];
    function pintarEstilos() {
        tarjetasEstilo.forEach(function (t) {
            var elegida = t.valor === $('cfgEstilo').value;
            t.boton.classList.toggle('vsl-estilo-activo', elegida);
            t.boton.setAttribute('aria-checked', elegida ? 'true' : 'false');
        });
    }
    Array.prototype.forEach.call($('cfgEstilo').options, function (opcion) {
        var boton = el('button', 'vsl-estilo');
        boton.type = 'button';
        boton.setAttribute('role', 'radio');
        var figura = el('div', 'vsl-estilo-figura');
        boton.appendChild(figura);
        boton.appendChild(el('span', 'vsl-estilo-nombre', opcion.textContent));
        // Biblioteca versionada (ia/voz/avatares.py): versión y para qué sirve cada uno.
        if (opcion.dataset.version) boton.appendChild(el('span', 'vsl-estilo-version', 'v' + opcion.dataset.version));
        if (opcion.dataset.nota) boton.title = opcion.dataset.nota;
        $('vslEstilos').appendChild(boton);
        window.VidaSanaAvatar(figura, {estilo: opcion.value}).pintar('reposo');
        boton.addEventListener('click', function () {
            $('cfgEstilo').value = opcion.value;
            $('cfgEstilo').dispatchEvent(new Event('change', {bubbles: true}));
        });
        tarjetasEstilo.push({valor: opcion.value, boton: boton});
    });
    pintarEstilos();

    /* Medidor del micrófono contra el umbral elegido. */
    (function medir() {
        var umbral = Number($('cfgUmbral').value);
        $('vslMedidor').style.width = Math.min(100, ventana.nivelMicrofono() * 800) + '%';
        $('vslMedidorUmbral').style.left = Math.min(100, umbral * 800) + '%';
        requestAnimationFrame(medir);
    })();

    window.addEventListener('beforeunload', function () { ventana.terminar(); });
})();
