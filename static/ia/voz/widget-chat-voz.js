/* Voz dentro del chat público de un cotizador (Cotimédica y vehículos).

   Cuando el chat abre (evento `cotia:abierto` de chat.js) y la configuración
   global tiene la voz activa, aparece el botón "Hablar" junto al campo de texto.
   Al tocarlo se abre una capa a pantalla completa, tipo Gemini Live, con la
   ventana compartida (ventana.js). Voz y chat nunca están abiertos a la vez:
   "Minimizar" deja la llamada en una burbuja a un costado y "Salir del modo en vivo"
   la termina y abre el chat. Si ya había conversación, se pregunta si continuar
   o empezar de cero. Cada turno hablado se guarda en la MISMA conversación del
   chat y se pinta en él, así al volver al texto está todo.

   El motor lo decide la configuración (llega en `live.motor` al abrir el chat):
   'chatbot' = el mismo cerebro del chat con la voz del navegador o de IA
   (chatbot-voz.js); 'live' = Gemini Live (motor.js). */
(function () {
    'use strict';

    // El mismo endpoint y los mismos campos que chat.js: cada cotizador fija COTIA_URL.
    var URL_CHAT = window.COTIA_URL || '/cotizacion-ia/chat/';
    var URL_WORKLET = '/static/ia/voz/captura-worklet.js?v=1';
    var capa = null;
    var ventana = null;
    var nombreBot = 'Asistente';
    var estiloAvatar = 'asistente';
    var rotulo = '';
    var motorVoz = 'live';
    // Textos de la versión activa del agente (llegan en live.textos al abrir el chat).
    var textos = {
        voz_continuar_titulo: 'Ya venimos conversando',
        voz_continuar_pregunta: '¿Seguimos donde quedamos o empezamos de cero?',
        voz_continuar_si: 'Continuar donde quedamos',
        voz_continuar_no: 'Empezar de cero'
    };
    var pintadosEnChat = [];   // preguntas escritas en el chat durante la llamada (ya pintadas)

    /* Lo que identifica la cotización, igual que chat.js: token firmado (Cotimédica)
       o cotpk (vehículos en la página de la cotización enviada). */
    function identidad(agregar) {
        if (window.COTIA_COTPK) agregar('cotpk', window.COTIA_COTPK);
        if (window.COTIA_TOKEN) agregar('token', window.COTIA_TOKEN);
        agregar('etapa', window.COTIA_ETAPA || 'planes');
        if (window.COTIA_ORIGEN) agregar('origen', window.COTIA_ORIGEN);
        if (window.COTIA_PANTALLA) agregar('pantalla', window.COTIA_PANTALLA);
        if (window.COTIA_CP) agregar('cp', window.COTIA_CP);
        if (window.COTIA_VENTANA) agregar('ventana', window.COTIA_VENTANA);
    }

    function pedir(datos, senal) {
        identidad(function (k, v) { if (!datos[k]) datos[k] = v; });
        var cuerpo = Object.keys(datos).map(function (k) {
            return encodeURIComponent(k) + '=' + encodeURIComponent(datos[k]);
        }).join('&');
        return fetch(URL_CHAT, {
            method: 'POST', credentials: 'same-origin', body: cuerpo, signal: senal,
            headers: {'Content-Type': 'application/x-www-form-urlencoded'}
        });
    }

    function post(datos, senal) {
        return pedir(datos, senal).then(function (r) { return r.json(); });
    }

    function pintarEnChat(t, mensajeId) {
        var pintar = window.cotiaPintarMensaje;
        if (!pintar) return;
        var yaPintado = pintadosEnChat.indexOf(t.humano);
        if (yaPintado >= 0) pintadosEnChat.splice(yaPintado, 1);
        else if (t.humano && t.entrada !== 'saludo') pintar(t.humano, 'humano');
        if (t.ia) pintar(t.ia, 'bot', mensajeId);
    }

    /* Cada turno queda como mensaje del chat (con su id para el 👍/👎). */
    function guardarTurno(t) {
        return post({
            action: 'live_turno', modelo: t.modelo, turno_id: t.turnoId,
            humano: t.entrada === 'saludo' ? '' : t.humano, ia: t.ia,
            metricas: JSON.stringify({primer_audio_ms: t.primerAudioMs, audio_s: Math.round(t.audioS * 10) / 10,
                                      herramientas: t.herramientas, interrumpido: t.interrumpido, entrada: t.entrada}),
            uso: JSON.stringify(t.uso)
        }).then(function (r) { pintarEnChat(t, r && r.mensaje_id); });
    }

    // Si el cliente elige "Empezar de cero", la sesión de voz espera al reinicio del chat.
    var esperaReinicio = Promise.resolve();

    function crearMotor(callbacks) {
        if (motorVoz === 'chatbot') {
            // El servidor ya guardó cada turno (es el mismo chat): solo se pinta.
            return window.VidaSanaChatbotVoz(Object.assign({
                pedirSesion: function () {
                    return esperaReinicio.then(function (ok) {
                        if (ok === false) throw new Error('No se pudo reiniciar el chat. Vuelva al chat escrito para intentarlo de nuevo.');
                        return post({action: 'voz_sesion'});
                    });
                },
                preguntar: function (texto, senal) { return pedir({action: 'voz_preguntar', mensaje: texto}, senal); },
                decir: function (texto, senal) { return post({action: 'voz_decir', texto: texto}, senal); },
                reportarVoz: function (datos) { return post(Object.assign({action: 'voz_reporte'}, datos)); },
                // Opera, Brave y Firefox: la frase grabada va como WAV (multipart) y la transcribe el servidor.
                transcribir: function (wav) {
                    var datos = new FormData();
                    datos.append('action', 'voz_transcribir');
                    identidad(function (k, v) { datos.append(k, v); });
                    datos.append('audio', wav, 'frase.wav');
                    return fetch(URL_CHAT, {method: 'POST', credentials: 'same-origin', body: datos})
                        .then(function (r) { return r.json(); });
                },
                alError: function (detalle) { post({action: 'live_error', detalle: detalle}); },
                guardarTurno: function (t) { pintarEnChat(t, t.mensajeId); }
            }, callbacks));
        }
        return window.VidaSanaMotor(Object.assign({
            urlWorklet: URL_WORKLET,
            pedirSesion: function (handle) {
                return esperaReinicio.then(function (ok) {
                    if (ok === false) throw new Error('No se pudo reiniciar el chat. Vuelva al chat escrito para intentarlo de nuevo.');
                    return post({action: 'live_sesion', handle: handle || ''});
                });
            },
            ejecutarTool: function (nombre, args) {
                return post({action: 'live_tool', nombre: nombre, args: JSON.stringify(args)});
            },
            guardarTurno: guardarTurno,
            alError: function (detalle) { post({action: 'live_error', detalle: detalle}); }
        }, callbacks));
    }

    function boton(clase, html, titulo) {
        var b = document.createElement('button');
        b.type = 'button';
        b.className = clase;
        b.title = titulo;
        b.setAttribute('aria-label', titulo);
        b.innerHTML = html;
        return b;
    }

    function construirCapa() {
        capa = document.createElement('div');
        capa.className = 'vsw-capa';
        capa.setAttribute('role', 'dialog');
        capa.setAttribute('aria-label', 'Llamada de voz con el asistente');
        capa.hidden = true;

        var barra = document.createElement('div');
        barra.className = 'vsw-barra';
        var minimizar = boton('vsw-accion', '<i class="fas fa-compress-alt"></i><span>Minimizar</span>',
            'Seguir la llamada en pequeño mientras ves la página');
        minimizar.addEventListener('click', function () { modoMini(true); });
        var alChat = boton('vsw-accion', '<i class="fas fa-keyboard"></i><span>Salir del modo en vivo</span>',
            'Terminar la llamada y volver al chat escrito');
        alChat.addEventListener('click', volverAlChat);
        barra.appendChild(minimizar);
        barra.appendChild(alChat);

        var contenedor = document.createElement('div');
        var mini = document.createElement('div');
        mini.className = 'vsw-mini-acciones';
        var expandir = boton('vsw-mini-btn', '<i class="fas fa-expand-alt"></i><span>Ampliar</span>', 'Ver la llamada en grande');
        expandir.addEventListener('click', function () { modoMini(false); });
        var chatMini = boton('vsw-mini-btn', '<i class="fas fa-keyboard"></i><span>Chat escrito</span>', 'Salir del modo en vivo y volver al chat escrito');
        chatMini.addEventListener('click', volverAlChat);
        mini.appendChild(expandir);
        mini.appendChild(chatMini);

        capa.appendChild(barra);
        capa.appendChild(contenedor);
        capa.appendChild(mini);
        document.body.appendChild(capa);

        ventana = window.VidaSanaVentana(contenedor, {
            nombreBot: nombreBot,
            estiloAvatar: estiloAvatar,
            rotulo: rotulo,
            crearMotor: crearMotor,
            // Colgar desde la burbuja pequeña cierra todo; en grande queda el botón "Hablar".
            alFin: function () { if (capa.classList.contains('vsw-mini')) cerrarCapa(); }
        });
        contenedor.querySelector('.vsv-avatar').addEventListener('click', function () {
            if (capa.classList.contains('vsw-mini')) modoMini(false);
        });
        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape' && !capa.hidden && !capa.classList.contains('vsw-mini')) modoMini(true);
        });
    }

    /* Voz y chat nunca a la vez: con la voz abierta (grande o pequeña) el chat
       se cierra y su botón flotante se oculta. En pequeño la llamada sigue
       mientras el cliente mira la página. */
    function modoMini(si) {
        capa.classList.toggle('vsw-mini', si);
        capa.setAttribute('aria-modal', si ? 'false' : 'true');
        document.documentElement.classList.toggle('vsw-bloqueo', !si);
        if (si && !ventana.activa()) cerrarCapa();
    }

    function abrirCapa() {
        if (!capa) construirCapa();
        if (window.cotiaPanel) window.cotiaPanel.cerrar();
        document.documentElement.classList.add('vsw-voz-activa');
        capa.hidden = false;
        modoMini(false);
        if (ventana.activa()) return;
        var previas = window.cotiaPanel ? window.cotiaPanel.mensajesDelCliente() : 0;
        if (!previas) { iniciarLlamada(false); return; }
        ventana.elegir(textos.voz_continuar_titulo,
            'Tiene ' + previas + (previas === 1 ? ' pregunta' : ' preguntas') +
            ' en este chat. ' + textos.voz_continuar_pregunta, [
                {texto: textos.voz_continuar_si, principal: true, accion: function () { iniciarLlamada(false); }},
                {texto: textos.voz_continuar_no, accion: function () { iniciarLlamada(true); }}
            ]);
    }

    /* El toque del cliente habilita el audio: la llamada arranca en el mismo
       gesto; si reinicia, la sesión espera a que el chat quede limpio. */
    function iniciarLlamada(reiniciar) {
        esperaReinicio = (reiniciar && window.cotiaPanel) ? window.cotiaPanel.reiniciar() : Promise.resolve();
        ventana.iniciar();
    }

    function volverAlChat() {
        cerrarCapa();
        if (window.cotiaPanel) window.cotiaPanel.abrir();
    }

    function cerrarCapa() {
        if (ventana && ventana.activa()) ventana.terminar();
        capa.hidden = true;
        capa.classList.remove('vsw-mini');
        document.documentElement.classList.remove('vsw-bloqueo', 'vsw-voz-activa');
    }

    function agregarBoton() {
        if (document.getElementById('cotiaBtnLive')) return;
        var zona = document.querySelector('#cotiaPanel .cotia-input-zone');
        if (!zona) return;
        var btn = document.createElement('button');
        btn.type = 'button';
        btn.id = 'cotiaBtnLive';
        btn.className = 'vsw-btn-hablar';
        btn.title = 'Volver al asistente guiado por voz';
        btn.setAttribute('aria-label', 'Volver al asistente guiado por voz');
        btn.innerHTML = '<i class="fas fa-headset"></i>';
        btn.addEventListener('click', abrirCapa);
        zona.insertBefore(btn, zona.firstChild);
    }

    /* Lo que se escribe en el chat durante una llamada lo contesta la voz. */
    window.cotiaDesvioVoz = function (texto) {
        if (!ventana || !ventana.activa() || !ventana.preguntar(texto)) return false;
        pintadosEnChat.push(texto);
        return true;
    };

    document.addEventListener('cotia:abierto', function (e) {
        var datos = e.detail || {};
        if (datos.nombre_bot) nombreBot = datos.nombre_bot;
        if (datos.live && datos.live.estilo_avatar) {
            estiloAvatar = datos.live.estilo_avatar;
            if (ventana) ventana.cambiarEstilo(estiloAvatar);
        }
        if (datos.live && datos.live.rotulo) {
            rotulo = datos.live.rotulo;
            if (ventana) ventana.cambiarRotulo(rotulo);
        }
        if (datos.live && datos.live.motor) motorVoz = datos.live.motor;
        if (datos.live && datos.live.textos) {
            Object.keys(textos).forEach(function (k) { if (datos.live.textos[k]) textos[k] = datos.live.textos[k]; });
        }
        var motorCargado = motorVoz === 'chatbot' ? window.VidaSanaChatbotVoz : window.VidaSanaMotor;
        if (datos.live && datos.live.disponible && motorCargado) agregarBoton();
    });
})();
