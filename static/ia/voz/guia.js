/* Guía del Laboratorio de voz: alertas según la configuración y el navegador,
   y un tutorial paso a paso que resalta cada parte de la pantalla.
   No toca la lógica del laboratorio (lab.js): solo lee el formulario y el DOM. */
(function () {
    'use strict';

    var raiz = document.getElementById('vslLab');
    if (!raiz) return;
    function $(id) { return document.getElementById(id); }
    var form = $('vslConfig');
    var CLAVE_VISTO = 'vsl_tutorial_visto';

    function leer(clave) { try { return window.localStorage.getItem(clave); } catch (e) { return null; } }
    function guardar(clave, valor) { try { window.localStorage.setItem(clave, valor); } catch (e) { /* sin storage */ } }

    /* ── Alertas ─────────────────────────────────────────────────────── */
    var sinGuardar = false;
    var micBloqueado = false;

    function vocesEspanol() {
        if (!window.speechSynthesis) return 0;
        return window.speechSynthesis.getVoices().filter(function (v) { return /^es([-_]|$)/i.test(v.lang); }).length;
    }

    function calcularAlertas() {
        var lista = [];
        var gratis = $('cfgModo').value !== 'ia';
        var opcion = $('cfgCredencial').selectedOptions[0];
        var esLive = !gratis && opcion && opcion.dataset.live === '1';
        var chatbotPrueba = $('vslChatbot') && $('vslChatbot').value;
        if (raiz.dataset.tieneChatbot !== '1' && !esLive && !chatbotPrueba) {
            lista.push(['peligro', 'fa-robot', 'Este entorno (' + raiz.dataset.entorno + ') no tiene chatbot configurado: elige una "API Key del chatbot" para la prueba, o ábrela desde el entorno de un cliente con Cotiza IA activo.']);
        }
        var ua = navigator.userAgent;
        var sinReco = /OPR\/|Opera/.test(ua) ? 'Opera' : (navigator.brave ? 'Brave' :
            (!(window.SpeechRecognition || window.webkitSpeechRecognition) ? 'este navegador' : ''));
        if (!esLive && sinReco) {
            lista.push(['info', 'fa-microphone', 'En ' + sinReco + ' el reconocimiento de voz propio no funciona: cada frase la transcribe el servidor con Gemini (alrededor de 1 s). Si no hay una API Key de Gemini activa, se usa Whisper dentro del navegador (la primera vez descarga ~100 MB y tarda 2 a 4 s por frase). En Chrome, Edge y Safari es inmediato.']);
        }
        if (micBloqueado) {
            lista.push(['peligro', 'fa-lock', 'El micrófono está bloqueado para esta página. Actívalo en el candado de la barra de direcciones.']);
        }
        if ($('cfgModo').value === 'gratis' && window.speechSynthesis && vocesEspanol() === 0) {
            lista.push(['aviso', 'fa-volume-mute', 'Este equipo no tiene voces en español instaladas: el asistente hablará con una voz extranjera. Prueba en otro navegador o equipo.']);
        }
        if ($('cfgModo').value === 'ia' && !(opcion && opcion.value)) {
            lista.push(['aviso', 'fa-key', 'Con IA de voz hay que elegir la credencial de "Asistente de voz" (se administra en API Keys).']);
        }
        if (!$('cfgActivo').checked) {
            lista.push(['info', 'fa-eye-slash', 'El botón Hablar NO se ve ' + (raiz.dataset.donde || 'en el chat') + '. Marca "Mostrar el botón Hablar…", guarda y publica para que lo vean.']);
        }
        if (sinGuardar) {
            lista.push(['aviso', 'fa-save', 'Tienes cambios sin guardar: la prueba ya los usa. Guárdalos en el borrador y toca "Publicar" para que los vean los clientes.']);
        }
        return lista;
    }

    function pintarAlertas() {
        var caja = $('vslAlertas');
        caja.innerHTML = '';
        calcularAlertas().forEach(function (a) {
            var n = document.createElement('div');
            n.className = 'vsl-alerta-caja vsl-alerta-' + a[0];
            n.innerHTML = '<i class="fas ' + a[1] + '"></i>';
            var t = document.createElement('span');
            t.textContent = a[2];
            n.appendChild(t);
            caja.appendChild(n);
        });
    }

    form.addEventListener('input', function () { sinGuardar = true; pintarAlertas(); });
    form.addEventListener('change', function () { sinGuardar = true; pintarAlertas(); });
    if ($('vslChatbot')) $('vslChatbot').addEventListener('change', pintarAlertas);
    // Guardado con éxito: lab.js deja el estado en verde.
    // Además refresca la barra de versiones: el borrador acaba de cambiar.
    new MutationObserver(function () {
        if ($('estadoGuardado').classList.contains('vsl-ok')) {
            sinGuardar = false;
            pintarAlertas();
            if (window.IAVersiones && window.IAVersiones.refrescar) window.IAVersiones.refrescar();
        }
    }).observe($('estadoGuardado'), {attributes: true, attributeFilter: ['class']});
    if (window.speechSynthesis) window.speechSynthesis.addEventListener('voiceschanged', pintarAlertas);
    if (navigator.permissions && navigator.permissions.query) {
        navigator.permissions.query({name: 'microphone'}).then(function (p) {
            micBloqueado = p.state === 'denied';
            p.onchange = function () { micBloqueado = p.state === 'denied'; pintarAlertas(); };
            pintarAlertas();
        }).catch(function () { /* el navegador no informa el permiso */ });
    }
    pintarAlertas();

    /* ── Tutorial paso a paso ────────────────────────────────────────── */
    function visible(sel) {
        var n = document.querySelector(sel);
        return n && n.offsetParent !== null ? n : null;
    }

    var PASOS = [
        {sel: '#cfgModo', titulo: '1. Quién responde y con qué voz',
         texto: 'Siempre responde el chatbot del entorno; lo que cambia es la voz. "Gratis": la del navegador. "Servidor Edge" o "Servidor Piper": tu servidor propio ($0 por frase). "Con IA de voz": Gemini (se paga por frase).'},
        {sel: '#vslModoAyuda', titulo: 'Qué significa el modo elegido',
         texto: 'Este recuadro cambia según el modo y te dice quién responde y cuánto cuesta.'},
        {sel: '#cfgVozNavegador', alt: '#cfgVozServidor', alt2: '#cfgVoz', titulo: '2. La voz',
         texto: 'Elige la voz y tócale ▶ para escucharla antes de decidir.'},
        {sel: '#cfgEstilo', alt: '#vslEstilos', titulo: '3. La imagen',
         texto: 'Elige la imagen del asistente (ilustración, esfera u orbe). El cambio se ve al instante en la llamada de prueba.'},
        {sel: '#cfgSilencio', titulo: '4. Cómo escucha',
         texto: 'Cuánto silencio espera para entender que terminaste de hablar. Si te corta antes de tiempo, súbelo; si tarda en responder, bájalo.'},
        {sel: '#vslCotizacion', alt: '.vsl-prueba .select2-container', titulo: 'Cotización de prueba',
         texto: 'El asistente conoce los planes, precios y coberturas de esta cotización. Elige una con varios planes.'},
        {sel: '.vsv-hablar', titulo: '5. Habla',
         texto: 'Toca Hablar y permite el micrófono. Te saluda primero. Cuando dejas de hablar, el anillo se llena y responde. Puedes pausar, silenciar tu micrófono o escribir.'},
        {sel: '.vsl-kpis', titulo: '6. Revisa',
         texto: 'Tiempo hasta que empieza a hablar, turnos y tokens. Debajo están la transcripción y los eventos; la traza con costos queda en Conversaciones IA.'},
        {sel: '#btnGuardarConfig', titulo: '7. Guardar en el borrador',
         texto: 'La prueba ya usa lo que ves aunque no guardes. Guardar lo deja en el borrador de la versión: los clientes todavía no lo ven.'},
        {sel: '#iaVersiones', alt: '.ia-versiones', titulo: '8. Publicar',
         texto: 'Publicar convierte el borrador en la versión siguiente y la aplica en TODOS los entornos donde está activo este asistente. Si algo sale mal, activa una versión anterior.'}
    ];

    var capa = null, marco = null, tarjeta = null, indice = 0, focoPrevio = null;

    function construir() {
        capa = document.createElement('div');
        capa.className = 'vsl-tuto';
        marco = document.createElement('div');
        marco.className = 'vsl-tuto-marco';
        tarjeta = document.createElement('div');
        tarjeta.className = 'vsl-tuto-tarjeta';
        tarjeta.setAttribute('role', 'dialog');
        tarjeta.setAttribute('aria-modal', 'true');
        tarjeta.setAttribute('aria-labelledby', 'vslTutoTitulo');
        tarjeta.setAttribute('aria-describedby', 'vslTutoTexto');
        capa.appendChild(marco);
        capa.appendChild(tarjeta);
        document.body.appendChild(capa);
        capa.addEventListener('click', function (e) { if (e.target === capa) cerrar(); });
        document.addEventListener('keydown', function (e) {
            if (!capa || capa.hidden) return;
            if (e.key === 'Escape') cerrar();
            // El foco no sale del diálogo mientras está abierto.
            if (e.key === 'Tab') {
                var botones = tarjeta.querySelectorAll('button:not([disabled])');
                var primero = botones[0], ultimo = botones[botones.length - 1];
                if (e.shiftKey && document.activeElement === primero) { e.preventDefault(); ultimo.focus(); }
                else if (!e.shiftKey && document.activeElement === ultimo) { e.preventDefault(); primero.focus(); }
            }
            if (e.key === 'ArrowRight') ir(indice + 1);
            if (e.key === 'ArrowLeft') ir(indice - 1);
        });
        window.addEventListener('resize', function () { if (!capa.hidden) ubicar(); });
    }

    function objetivo(paso) {
        return visible(paso.sel) || (paso.alt && visible(paso.alt)) || (paso.alt2 && visible(paso.alt2));
    }

    function ubicar() {
        var n = objetivo(PASOS[indice]);
        if (!n) return;
        var r = n.getBoundingClientRect(), m = 6;
        marco.style.cssText = 'top:' + (r.top - m) + 'px;left:' + (r.left - m) + 'px;width:' + (r.width + 2 * m) + 'px;height:' + (r.height + 2 * m) + 'px';
        var ancho = Math.min(320, window.innerWidth - 24);
        var izquierda = Math.max(12, Math.min(r.left, window.innerWidth - ancho - 12));
        var abajo = r.bottom + 14 + 170 < window.innerHeight;
        tarjeta.style.cssText = 'width:' + ancho + 'px;left:' + izquierda + 'px;' +
            (abajo ? 'top:' + (r.bottom + 14) + 'px' : 'bottom:' + (window.innerHeight - r.top + 14) + 'px');
    }

    function ir(n) {
        // Los pasos sin elemento visible (p. ej. la voz de IA en modo gratis) se saltan.
        var paso = n > indice ? 1 : -1;
        while (n >= 0 && n < PASOS.length && !objetivo(PASOS[n])) n += paso;
        if (n < 0) return;
        if (n >= PASOS.length) { cerrar(); return; }
        indice = n;
        var p = PASOS[n];
        objetivo(p).scrollIntoView({block: 'center', behavior: 'smooth'});
        tarjeta.innerHTML = '';
        var h = document.createElement('b'); h.textContent = p.titulo; h.id = 'vslTutoTitulo';
        var t = document.createElement('p'); t.textContent = p.texto; t.id = 'vslTutoTexto';
        var pie = document.createElement('div'); pie.className = 'vsl-tuto-pie';
        var cuenta = document.createElement('span'); cuenta.textContent = (n + 1) + ' de ' + PASOS.length;
        var atras = boton('btn btn-light btn-sm', 'Anterior', function () { ir(indice - 1); });
        atras.disabled = n === 0;
        var sig = boton('btn btn-primary btn-sm', n === PASOS.length - 1 ? 'Terminar' : 'Siguiente', function () { ir(indice + 1); });
        var salir = boton('btn btn-light btn-sm', 'Salir', cerrar);
        pie.appendChild(cuenta); pie.appendChild(salir); pie.appendChild(atras); pie.appendChild(sig);
        tarjeta.appendChild(h); tarjeta.appendChild(t); tarjeta.appendChild(pie);
        setTimeout(ubicar, 320);
        ubicar();
        sig.focus();
    }

    function boton(clase, texto, accion) {
        var b = document.createElement('button');
        b.type = 'button'; b.className = clase; b.textContent = texto;
        b.addEventListener('click', accion);
        return b;
    }

    function abrir() {
        if (!capa) construir();
        focoPrevio = document.activeElement;
        capa.hidden = false;
        indice = 0;
        ir(0);
    }

    function cerrar() {
        if (capa) capa.hidden = true;
        guardar(CLAVE_VISTO, '1');
        // El foco vuelve a donde estaba (el botón "Tutorial").
        if (focoPrevio && focoPrevio.focus) focoPrevio.focus();
        focoPrevio = null;
    }

    $('btnTutorial').addEventListener('click', function (e) { e.preventDefault(); abrir(); });
    // Primera visita: la guía abierta y el tutorial arranca solo.
    if (!leer(CLAVE_VISTO)) {
        $('vslGuia').open = true;
        setTimeout(abrir, 900);
    }
})();
