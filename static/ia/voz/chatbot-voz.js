/* Motor de voz con el cerebro del CHATBOT: el mismo chat de texto (su
   credencial, memoria, RAG y reglas) contestando por la voz del asistente.
   Misma API que VidaSanaMotor (Gemini Live), así la ventana no distingue.

   var motor = VidaSanaChatbotVoz({
       pedirSesion() -> Promise<datos>     // saludo, sugerencias, voz {tipo, nombre}, ajustes, modelo
       preguntar(texto) -> Promise<Response> // SSE del chat en modo voz (etapa · token · fin)
       decir(texto) -> Promise<{mime, audio}> // voz de servidor: Edge, Piper o TTS de Gemini
       guardarTurno(turno)                 // el servidor ya guardó el turno: solo se pinta
       transcribir(wavBlob) -> Promise<{texto}> // opcional: transcripción en el servidor (Opera, Brave, Firefox)
       alEstado, alSubtitulo, alTurno, alSugerencias, alLog, alFin, alAviso, alError, alConectado
   });

   Escucha: reconocimiento de voz del navegador. El turno se cierra tras
   `silencio_ms` sin palabras nuevas. Habla: frase por frase apenas llegan del
   chat, con la voz del navegador (gratis) o con audio de un servidor (Edge,
   Piper o el TTS de Gemini). Si el
   cliente habla encima (siempre se escucha) y lo que se oye no es el eco del
   asistente, se corta y se le escucha. */
(function () {
    'use strict';

    var ENTENDIDO_MS = 600;
    // Frase confirmada por el navegador: igual se espera la mitad del silencio configurado
    // (Safari en iPhone confirma en cada respiro y cortaba al cliente a media frase).
    var CIERRE_FINAL_MS = 600;
    var SIN_TEXTO_MS = 7000;       // micrófono con voz pero el navegador no devuelve texto
    var SIN_RESPUESTA_MS = 30000;  // sin eventos del servidor: se avisa y se vuelve a escuchar
    var PLAZO_SALUDO_MS = 25000;   // si el saludo no llega a sonar, se escucha igual pasado este plazo
    var PLAZO_FRASE_MS = 12000;    // voz del servidor que no llega: esa frase la dice el navegador
    // Respuesta completa con frases por decir y nada avanza (audio suspendido en iPhone, voz
    // colgada): se cierra el turno y se vuelve a escuchar en vez de dejar el micrófono cerrado.
    var VIGILANTE_TURNO_MS = 25000;
    var ESPERA_VOZ_MS = 700;       // silencio entre frases de una respuesta antes de mostrar "cargando"
    var REINTENTOS_RED = 5;        // errores 'network' del reconocimiento antes de avisar
    // Frases que dice el propio navegador; el servidor las acepta en voz_decir (mismo texto).
    var MENSAJE_SIN_RESPUESTA = 'Se me cortó la conexión y no alcancé a responder. ¿Me repites la pregunta?';
    var MENSAJE_ERROR = 'No pude responder, ¿me repites?';
    var FACTOR_CORTE = 2.5;        // con el asistente hablando hace falta más voz (el eco no cuenta)
    var VOZ_CORTE_MS = 500;        // voz sostenida para pausarlo (menos: un golpe o una canción lo pausan)
    var ESPERA_PALABRAS_MS = 1500; // si en este tiempo no llegan palabras, era ruido: sigue hablando
    // Fin de turno según cómo termina la frase (idea de librarystack.ai/live): si acaba en un
    // conector ("y", "de", "que"…) el cliente va a seguir, y al que habla pausado se le espera más.
    var CONECTOR_FINAL = /(?:^|\s)(y|e|o|u|ni|de|del|al|a|que|sobre|para|con|en|por|sin|la|el|los|las|un|una|mi|su|pero|porque|como|cuando|si|es|son)[\s,.…]*$/i;
    var FACTOR_CONECTOR = 1.7;     // silencio extra si la frase quedó colgando en un conector
    var FACTOR_LENTO = 1.5;        // silencio extra para quien retoma tras pausas largas
    var PAUSA_RETOMA_MS = 700;     // retomar después de esta pausa marca al hablante como pausado
    // Transcripción por frases (Opera, Brave, Firefox: IA, URL externa o Whisper propio): una
    // frase que acaba en conector se retiene este tiempo (o el 80 % del silencio, si es más)
    // esperando su continuación; si el cliente sigue hablando, se une con lo que diga.
    var RETENER_CONECTOR_MS = 700;
    // Vigilante del reconocimiento: sin ningún evento en este tiempo mientras hay voz, se reinicia.
    var VIGILANTE_MS = 8000;
    var MAX_REINICIOS_MINUTO = 20; // Safari reinicia en cada pausa: el tope solo frena un bucle

    // Errores del reconocimiento de voz del navegador, explicados al cliente.
    var ERRORES_RECONOCIMIENTO = {
        'not-allowed': 'No tengo permiso para usar tu micrófono. Actívalo en el candado de la barra de direcciones o escríbeme.',
        'service-not-allowed': 'Tu navegador no permite el reconocimiento de voz en esta página. Prueba con Chrome o Edge, o escríbeme.',
        'audio-capture': 'No encuentro un micrófono en tu equipo. Revisa que esté conectado o escríbeme.',
        'network': 'Tu navegador no pudo conectarse a su servicio de reconocimiento de voz. En Brave u Opera no funciona: usa Chrome o Edge, o escríbeme.',
        'language-not-supported': 'Tu navegador no reconoce voz en español. Prueba con Chrome o Edge, o escríbeme.'
    };
    var MIN_FRASE = 18;              // no se manda a hablar un fragmento más corto
    // Primera frase de cada turno: se corta antes (coma, dos puntos o antes de "y",
    // "que", "pero"…) para que suene cuanto antes. La voz de Gemini tarda ~1,8 s
    // con 40 caracteres y ~2,9 s con 130 (medido 2026-09-27); las demás frases se
    // piden en paralelo mientras suena la primera.
    var MIN_PRIMERA_FRASE = 28;
    var CORTE_PRIMERA = /[,;:]\s+|\s+(?=(?:y|e|que|pero|para|porque|aunque|pues|o sea)\s)/gi;
    // En el teléfono el medidor le quita el micrófono al reconocimiento (Android y Safari de iPhone/iPad).
    var MOVIL = /Android|iPhone|iPad|iPod/i;
    // Detector de voz (Silero VAD) en static: distingue voz humana de ruido. Solo en computador.
    var VAD_BASE = '/static/ia/voz/vad/';
    var VAD_UMBRAL = 0.65;           // probabilidad de voz por cuadro (~100 ms); más bajo, la música cuenta como voz
    var VAD_TEXTO_MS = 2000;         // texto del navegador sin voz humana en este tiempo: vino del fondo (tele, música)
    var FACTOR_PISO = 3;             // el micrófono cuenta como voz solo por encima de 3 veces el ruido del lugar
    var cargaVad = null;             // los scripts se cargan una sola vez por página
    // Transcripción dentro del navegador (Whisper base, static/…/whisper/) para los navegadores
    // cuyo reconocimiento nativo no devuelve texto: Opera, Brave, Firefox. No usa ningún servicio.
    var WHISPER_BASE = '/static/ia/voz/whisper/';
    var whisper = null;              // un solo worker por página: el modelo se carga una vez
    // Frases que Whisper "oye" en el ruido o el silencio (vienen de subtítulos de videos).
    var PARCIAL_WHISPER_MS = 1200;   // cada cuánto se transcribe lo que va diciendo (subtítulo en vivo)
    var SILENCIO_WHISPER_MS = 250;   // callado este tiempo: se transcribe ya la frase completa
    var AVISO_TRANSCRIBIENDO_MS = 600; // callado este tiempo: se muestra "Transcribiendo…" (sin parpadeo entre palabras)
    var PREVIOS_WHISPER = 6;         // cuadros (~0,1 s c/u) guardados antes de que el detector marque voz
    var ALUCINACION = /^(¡?gracias( por (ver|su atención|mirar)[^.!]*)?[.!]*|.*amara\.org.*|¡?suscr[ií]bete.*|subt[ií]tulos.*|m[uú]sica[.!]*|[♪♫\s.]+|\.{2,}|[\[(][^\])]*[\])])$/i;
    var MAX_CHARS_BASE = 25;          // transcripción creíble: hasta 25 + 22 caracteres por segundo de voz
    var MAX_CHARS_POR_SEGUNDO = 22;
    var REPETICION_PALABRA = 5;       // la misma palabra 5 veces seguidas: bucle de Whisper, no el cliente
    var PALABRAS_CORTE = 3;          // palabras nuevas (no eco) para cortar al asistente: una frase, no un ruido
    var ECO_COLA_MS = 1500;          // tras callarse, el reconocimiento aún entrega su propia voz
    // Ruidos y muletillas que el reconocimiento entrega solos: no son preguntas.
    var MULETILLA = /^(m+h*m+|h+m+|e+h*|a+h+|aj[aá]|este|pues|emm*|o sea|bueno|para|a ver|oye)$/i;
    var EMOJI = /[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\u{1F000}-\u{1F2FF}\u{FE0F}]/gu;

    /* Lo que el chat escribe, dicho en voz alta: sin markdown, emojis ni enlaces. */
    function hablable(texto) {
        return (texto || '')
            .replace(/https?:\/\/\S+/g, '')
            .replace(/\*\*|__|`/g, '')
            .replace(/^\s*[-*•]\s+/gm, '')
            .replace(/^\s*-{3,}\s*$/gm, '')
            .replace(/[—–]/g, ', ')
            .replace(/[#>|]/g, ' ')
            .replace(EMOJI, '')
            .replace(/[ \t]+/g, ' ')
            .trim();
    }

    /* Separa las frases completas del texto que va llegando; devuelve [frases, resto].
       `primera`: aún no salió ninguna frase del turno; se permite un corte temprano. */
    function cortarFrases(buffer, final, primera) {
        var frases = [];
        // Fin de frase: signo seguido de espacio ("52.40" o una frase a medio llegar no cortan).
        var re = /[\s\S]*?(?:[!?…\n]|[.:](?!\d))+[)"'»]*\s+/g;
        var m, ultimo = 0, acumulado = '';
        while ((m = re.exec(buffer)) !== null) {
            if (!m[0]) { re.lastIndex++; continue; }
            acumulado += m[0];
            ultimo = re.lastIndex;
            if (hablable(acumulado).length >= MIN_FRASE) { frases.push(acumulado); acumulado = ''; }
        }
        var resto = acumulado + buffer.slice(ultimo);
        if (primera) {
            // La primera oración larga (o, si aún no termina ninguna, lo que va
            // llegando) se parte en su primer corte natural.
            var partida = frases.length ? cortePrimera(frases[0]) : cortePrimera(resto);
            if (partida && frases.length) {
                frases.splice(0, 1, partida[0], partida[1]);
            } else if (partida) {
                var siguientes = cortarFrases(partida[1], final, false);
                return [[partida[0]].concat(siguientes[0]), siguientes[1]];
            }
        }
        if (final && hablable(resto)) { frases.push(resto); resto = ''; }
        return [frases, resto];
    }

    /* [inicio, resto] cortando en el primer corte natural tras MIN_PRIMERA_FRASE
       caracteres hablables, o null si no hay corte o no quedaría nada después. */
    function cortePrimera(texto) {
        var c;
        CORTE_PRIMERA.lastIndex = 0;
        while ((c = CORTE_PRIMERA.exec(texto)) !== null) {
            if (!c[0]) { CORTE_PRIMERA.lastIndex++; continue; }
            var hasta = c.index + c[0].length;
            if (hablable(texto.slice(0, hasta)).length >= MIN_PRIMERA_FRASE) {
                return hablable(texto.slice(hasta)) ? [texto.slice(0, hasta), texto.slice(hasta)] : null;
            }
        }
        return null;
    }

    function palabras(texto) {
        return (texto || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '')
            .split(/[^a-zñ0-9]+/).filter(function (p) { return p.length > 2; });
    }

    /* El reconocimiento no transcribe su eco igual a como lo dijo ("único" →
       "únicos", "10.000" → "100-0023"): se compara por raíz (5 letras) y los
       números no cuentan como palabras del cliente. */
    function raiz(p) { return p.slice(0, 5); }

    function normalizarTramo(texto) {
        return String(texto || '').toLowerCase().replace(/[^a-záéíóúñü0-9]+/g, ' ').trim();
    }

    /* La voz preferida (configurada en el laboratorio) si este equipo la tiene;
       si no, la mejor en español. */
    function vozDelNavegador(preferida) {
        var voces = (window.speechSynthesis && window.speechSynthesis.getVoices()) || [];
        var exacta = preferida && voces.filter(function (v) { return v.name === preferida; })[0];
        if (exacta) return exacta;
        var espanol = voces.filter(function (v) { return /^es([-_]|$)/i.test(v.lang); });
        function puntaje(v) {
            var p = 0;
            if (/(EC|419|MX|US|CO)$/i.test(v.lang)) p += 2;
            if (/natural|google|online|neural/i.test(v.name)) p += 3;
            return p;
        }
        espanol.sort(function (a, b) { return puntaje(b) - puntaje(a); });
        return espanol[0] || null;
    }
    window.VidaSanaVozNavegador = vozDelNavegador;

    function pcmABuffer(ctx, base64, tasa) {
        var bin = atob(base64);
        var n = bin.length >> 1;
        var buffer = ctx.createBuffer(1, n, tasa);
        var canal = buffer.getChannelData(0);
        for (var i = 0; i < n; i++) {
            var v = bin.charCodeAt(2 * i) | (bin.charCodeAt(2 * i + 1) << 8);
            canal[i] = (v >= 0x8000 ? v - 0x10000 : v) / 32768;
        }
        return Promise.resolve(buffer);
    }

    function audioABuffer(ctx, datos) {
        var mime = datos.mime || '';
        var tasa = /rate=(\d+)/.exec(mime);
        if (/L16|pcm/i.test(mime)) return pcmABuffer(ctx, datos.audio, tasa ? Number(tasa[1]) : 24000);
        var bin = atob(datos.audio), bytes = new Uint8Array(bin.length);
        for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
        return ctx.decodeAudioData(bytes.buffer);
    }

    /* Computador: ni Android ni iPhone/iPad (el iPad se presenta como Mac con pantalla táctil). */
    function esComputador() {
        var ipad = /Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1;
        return !MOVIL.test(navigator.userAgent) && !ipad;
    }

    /* ¿El reconocimiento de voz del navegador devuelve texto? Opera y Brave lo
       exponen pero no transcriben; Firefox no lo tiene. */
    function reconocimientoNativo() {
        var hay = window.SpeechRecognition || window.webkitSpeechRecognition;
        return !!hay && !/OPR\/|Opera/.test(navigator.userAgent) && !navigator.brave;
    }

    function puedeWhisper() {
        return !!(window.Worker && window.WebAssembly && window.AudioWorkletNode &&
                  navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
    }

    function whisperWorker() {
        if (whisper) return whisper;
        var w = new Worker(WHISPER_BASE + 'whisper-worker.js?v=1', {type: 'module'});
        whisper = {worker: w, pendientes: {}, siguiente: 1, listo: false, porcentaje: 0, error: '', oyente: null};
        function avisar(evento, dato) { if (whisper.oyente) whisper.oyente(evento, dato); }
        w.onmessage = function (ev) {
            var d = ev.data || {};
            if (d.tipo === 'progreso') { whisper.porcentaje = d.porcentaje; avisar('progreso', d.porcentaje); return; }
            if (d.tipo === 'listo') { whisper.listo = true; avisar('listo', d.ms); return; }
            var pendiente = whisper.pendientes[d.id];
            if (!pendiente) {
                if (d.tipo === 'error') { whisper.error = d.mensaje; avisar('error', d.mensaje); }
                return;
            }
            delete whisper.pendientes[d.id];
            if (d.tipo === 'texto') pendiente.listo(d);
            else pendiente.falla(new Error(d.mensaje));
        };
        w.onerror = function (e) {
            whisper.error = e.message || 'no cargó';
            // Las frases en espera no van a llegar: se rechazan para que la llamada no quede colgada.
            Object.keys(whisper.pendientes).forEach(function (id) {
                whisper.pendientes[id].falla(new Error('Whisper: ' + whisper.error));
                delete whisper.pendientes[id];
            });
            avisar('error', whisper.error);
        };
        w.postMessage({tipo: 'cargar'});
        return whisper;
    }

    function transcribir(audio) {
        var w = whisperWorker(), id = w.siguiente++;
        return new Promise(function (listo, falla) {
            w.pendientes[id] = {listo: listo, falla: falla};
            w.worker.postMessage({tipo: 'transcribir', id: id, audio: audio}, [audio.buffer]);
        });
    }

    /* Float32 mono 16 kHz (lo que entrega el detector de voz) → WAV de 16 bits. */
    function wavDe(audio) {
        var n = audio.length, buf = new ArrayBuffer(44 + n * 2), v = new DataView(buf), i;
        function txt(o, t) { for (var k = 0; k < t.length; k++) v.setUint8(o + k, t.charCodeAt(k)); }
        txt(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); txt(8, 'WAVE'); txt(12, 'fmt ');
        v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
        v.setUint32(24, 16000, true); v.setUint32(28, 32000, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
        txt(36, 'data'); v.setUint32(40, n * 2, true);
        for (i = 0; i < n; i++) {
            var x = Math.max(-1, Math.min(1, audio[i]));
            v.setInt16(44 + i * 2, x < 0 ? x * 0x8000 : x * 0x7FFF, true);
        }
        return new Blob([buf], {type: 'audio/wav'});
    }

    /* Señales de que la transcripción es inventada (Whisper ante ruido o
       silencio entra en bucle): más texto del que cabe en lo que duró la frase,
       una palabra repetida muchas veces seguidas, o una misma frase corta que
       ocupa la mitad del texto. Devuelve el motivo, o '' si parece real. */
    function alucinado(texto, segundos) {
        var palabras = (texto || '').toLowerCase().replace(/[¿?¡!.,;:]/g, ' ').split(/\s+/).filter(Boolean);
        if (!palabras.length) return '';
        if (segundos && texto.length > MAX_CHARS_BASE + MAX_CHARS_POR_SEGUNDO * segundos) {
            return 'demasiado texto para ' + segundos.toFixed(1) + ' s de voz';
        }
        var seguidas = 1, i;
        for (i = 1; i < palabras.length; i++) {
            seguidas = palabras[i] === palabras[i - 1] ? seguidas + 1 : 1;
            if (seguidas >= REPETICION_PALABRA) return 'repite "' + palabras[i] + '"';
        }
        for (var n = 2; n <= 6; n++) {
            var cuenta = {};
            for (i = 0; i + n <= palabras.length; i++) {
                var g = palabras.slice(i, i + n).join(' ');
                cuenta[g] = (cuenta[g] || 0) + 1;
                if (cuenta[g] >= 3 && cuenta[g] * n >= palabras.length / 2) return 'repite "' + g + '"';
            }
        }
        return '';
    }

    function cargarScript(src) {
        return new Promise(function (listo, falla) {
            var n = document.createElement('script');
            n.src = src;
            n.onload = listo;
            n.onerror = function () { falla(new Error('no cargó ' + src)); };
            document.head.appendChild(n);
        });
    }

    function cargarVad() {
        if (!cargaVad) {
            cargaVad = cargarScript(VAD_BASE + 'ort.wasm.min.js')
                .then(function () { return cargarScript(VAD_BASE + 'vad.bundle.min.js'); })
                .catch(function (e) { cargaVad = null; throw e; });
        }
        return cargaVad;
    }

    window.IAVozChatbot = window.VidaSanaChatbotVoz = function (op) {
        var nada = function () {};
        ['alEstado', 'alSubtitulo', 'alTarjeta', 'alTurno', 'alSugerencias', 'alLog', 'alFin', 'alAviso',
         'alError', 'alConectado'].forEach(function (k) { op[k] = op[k] || nada; });
        var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
        var S = null;

        function log(texto) {
            var t = S ? ((performance.now() - S.inicio) / 1000).toFixed(1) + 's' : '--';
            op.alLog('[' + t + '] ' + texto);
        }

        function nuevoTurno(entrada) {
            return {humano: '', ia: '', entrada: entrada || 'voz', motor: 'chatbot', modelo: S ? S.modelo : '',
                    herramientas: [], audioS: 0, interrumpido: false, tEnvio: null, tPrimerAudio: null,
                    primerAudioMs: null, uso: {entrada: 0, salida: 0, pensamiento: 0}, mensajeId: null,
                    streamListo: false, pendientes: 0,
                    // Cómo sonó (se reporta al servidor al cerrar el turno: traza de Conversaciones).
                    voz: {frases: 0, sonaron: 0, fallaron: 0, respaldo: 0, errores: []}};
        }

        /* Frase dicha por el sintetizador del navegador. Los errores "interrupted"/"canceled"
           son del propio corte (el cliente habló encima), no fallas de la voz. */
        function frasePorNavegador(turno, texto, voz, alTerminar) {
            var u = new SpeechSynthesisUtterance(texto);
            if (voz) { u.voice = voz; u.lang = voz.lang; } else { u.lang = 'es-EC'; }
            u.rate = 1.03;
            u.onstart = function () { marcarPrimerAudio(turno); };
            u.onend = function () { turno.voz.sonaron += 1; alTerminar(); };
            u.onerror = function (e) {
                var motivo = (e && e.error) || 'error';
                if (motivo !== 'interrupted' && motivo !== 'canceled') {
                    turno.voz.fallaron += 1;
                    turno.voz.errores.push('voz del navegador: ' + motivo);
                }
                alTerminar();
            };
            window.speechSynthesis.speak(u);
        }

        /* ── Estado visual ────────────────────────────────────────────── */
        function hablandoAhora() {
            if (!S) return false;
            // Con voz de servidor, una frase de respaldo la dice el navegador: también cuenta.
            if (S.fuentes.length) return true;
            return S.pendientesNavegador > 0 && !!window.speechSynthesis && window.speechSynthesis.speaking;
        }

        /* Hay frases por decir y no suena nada: antes de la primera, o más de
           ESPERA_VOZ_MS entre una y otra (la pausa normal entre frases no parpadea). */
        function esperandoVoz(ahora) {
            var t = S.turno;
            if (!t || t.cerrado || !t.ia || t.pendientes <= 0 || hablandoAhora()) return false;
            return !t.tPrimerAudio || ahora - (S.finAudio || 0) > ESPERA_VOZ_MS;
        }

        function nivelSalida() {
            if (S.pausado) return 0;
            if (S.analizador) {
                var datos = new Uint8Array(S.analizador.fftSize);
                S.analizador.getByteTimeDomainData(datos);
                var suma = 0;
                for (var i = 0; i < datos.length; i++) { var x = (datos[i] - 128) / 128; suma += x * x; }
                return Math.min(1, Math.sqrt(suma / datos.length) * 5);
            }
            return 0.35 + 0.3 * Math.abs(Math.sin(performance.now() / 90));
        }

        function calcularEstado() {
            if (!S || !S.activa) return {estado: 'apagado'};
            var ahora = performance.now();
            if (hablandoAhora()) return {estado: 'hablando', nivel: nivelSalida()};
            if (!S.listo) return {estado: 'procesando', detalle: 'Conectando…'};
            // La llamada la abre el asistente: mientras llega el audio del saludo se ve
            // la animación de carga, nunca "te escucho" (todavía no escucha).
            if (S.saludando) return {estado: 'procesando', detalle: 'Un momento…'};
            if (S.whisper && S.grabacion && S.grabacion.grabando && !S.grabacion.enviado &&
                ahora - S.ultimaVozVad >= AVISO_TRANSCRIBIENDO_MS) {
                // Ya calló: se ve que está transcribiendo antes de enviar.
                return {estado: 'procesando', detalle: whisper && !whisper.listo
                    ? 'Preparando el reconocimiento de voz (solo la primera vez)… ' + whisper.porcentaje + ' %'
                    : 'Transcribiendo lo que dijiste…'};
            }
            if (S.transcribiendo) return {estado: 'procesando', detalle: whisper && !whisper.listo
                ? 'Preparando el reconocimiento de voz (solo la primera vez)… ' + whisper.porcentaje + ' %'
                : 'Entendiendo…'};
            // Se escucha siempre: "pensando" gana a "te escucho" salvo mientras el cliente habla.
            var clienteHabla = !sinCortar() && (ahora - S.ultimaPalabra < 400 || (S.vad && ahora - S.ultimaVozVad < 400));
            if (!clienteHabla && !S.borrador) {
                if (ahora < S.entendidoHasta) return {estado: 'entendido'};
                if (S.turno && !S.turno.streamListo) return {estado: 'procesando', detalle: S.detalle || 'Pensando…'};
                // Respuesta lista pero su voz tarda (primera frase, o una siguiente que se
                // demora): se ve cargando, no callado ni "te escucho".
                if (esperandoVoz(ahora)) return {estado: 'procesando', detalle: 'Un momento…'};
            }
            if (S.oyendo && ahora - S.ultimaPalabra < 250) return {estado: 'escuchando', nivel: 0.55};
            if (S.oyendo && S.medidor) return {estado: 'escuchando', nivel: Math.min(1, nivelMic() * 8)};
            if (S.borrador) {
                var pausa = ahora - S.ultimaPalabra;
                return {estado: 'cerrando', cierre: Math.min(1, pausa / S.ajustes.silencio_ms)};
            }
            if (ahora < S.entendidoHasta) return {estado: 'entendido'};
            if (S.turno && !S.turno.streamListo) return {estado: 'procesando', detalle: S.detalle || 'Pensando…'};
            if (S.oyendo) return {estado: 'escuchando', nivel: 0.2};
            return {estado: 'reposo'};
        }

        function cuadro() {
            if (!S) return;
            var info = calcularEstado();
            op.alEstado(info.estado, info);
            if (!S.activa) return;
            var ahora = performance.now();
            if (S.medidor) {
                var nivel = nivelMic();
                // Piso de ruido: promedio lento de lo que capta el micrófono sin voz humana ni asistente.
                var sinVoz = S.vad ? ahora - (S.ultimaVozVad || 0) > 600 : nivel < umbralVoz();
                if (sinVoz && !hablandoAhora()) S.pisoRuido = (S.pisoRuido || nivel) * 0.97 + nivel * 0.03;
                if (nivel > umbralVoz()) S.ultimaVozMic = ahora;
            }
            if (S.borrador && listaParaEnviar(ahora)) cerrarPregunta();
            vigilarSinTexto(ahora);
            vigilarInterrupcion(ahora);
            vigilarReconocimiento(ahora);
            // Se escucha siempre (el estado casi nunca es "reposo"): la inactividad se mide aparte.
            var quieta = !S.borrador && !S.turno && !hablandoAhora();
            if (quieta && ahora - S.ultimaActividad > S.ajustes.inactividad_min * 60000) {
                terminar('La llamada se cerró porque no hubo actividad. Toca Hablar para seguir.');
                return;
            }
            requestAnimationFrame(cuadro);
        }

        /* ── Escuchar (reconocimiento del navegador) ──────────────────── */
        /* Se escucha siempre, también mientras el asistente piensa o habla: el
           cliente tiene que poder interrumpirlo. El eco de su propia voz se
           descarta comparando palabras (ver onresult).
           Excepción: el SALUDO. La llamada la abre el asistente y recién al
           terminar de saludar empieza a escuchar; si no, en el celular su propio
           altavoz o el ruido del lugar cortaban el saludo antes de oírse. */
        function puedeEscuchar() {
            return !!(S && S.activa && S.listo && !S.mudo && !S.saludando && !sinCortar());
        }

        /* Con `op.sinInterrupcion` la voz del cliente nunca corta al asistente: mientras
           piensa o habla no se escucha, y lo que el cliente diga encima se descarta. Vuelve
           a escuchar al cerrar el turno. Lo escrito (enviarTexto) sí puede cortarlo. */
        function sinCortar() {
            return !!(op.sinInterrupcion && S && S.turno && !S.turno.cerrado);
        }

        function terminaSaludo() {
            if (!S || !S.saludando) return;
            S.saludando = false;
            clearTimeout(S.plazoSaludo);
            if (S.grabacion) { S.grabacion.grabando = false; S.grabacion.frames = []; S.grabacion.previos = []; }
            log('Terminó el saludo: escuchando');
        }

        /* Antes del primer audio también se permite corregir la pregunta. */
        function pensando() {
            return !!(S && S.turno && !S.turno.tPrimerAudio && !S.turno.cerrado && !hablandoAhora());
        }

        /* Micrófono por encima del ruido del lugar (piso medido sin voz humana). */
        function umbralVoz() {
            return Math.max(S.ajustes.umbral_mic || 0.02, (S.pisoRuido || 0) * FACTOR_PISO);
        }

        function escuchar() {
            // Con Whisper escucha el detector de voz: "oyendo" solo refleja si puede escuchar.
            if (S && S.whisper) { S.oyendo = puedeEscuchar(); return; }
            if (!S || !S.reco || !puedeEscuchar() || S.oyendo || performance.now() < (S.esperaRed || 0)) return;
            var ahora = performance.now();
            S.reinicios = (S.reinicios || []).filter(function (t) { return ahora - t < 60000; });
            if (S.reinicios.length >= MAX_REINICIOS_MINUTO) {
                // Algo lo cierra en bucle: se espera un poco en vez de reiniciarlo sin parar.
                S.esperaRed = ahora + 3000;
                log('Reconocimiento reiniciado ' + S.reinicios.length + ' veces en un minuto: espera 3 s');
                S.reinicios = [];
                return;
            }
            try {
                S.reco.start(); S.oyendo = true; S.baseResultados = 0;
                S.reinicios.push(ahora); S.ultimoEventoReco = ahora;
            } catch (e) { /* ya estaba escuchando */ }
        }

        function dejarDeEscuchar() {
            if (S && S.whisper) { S.oyendo = false; return; }
            if (!S || !S.reco) return;
            try { S.reco.abort(); } catch (e) { /* no escuchaba */ }
            S.oyendo = false;
        }

        /* Con el asistente hablando, entre una frase y otra o recién callado, solo
           cuenta lo que NO es su propio eco, y tiene que ser más de la mitad de lo
           escuchado. Hablando encima hacen falta 2 palabras; si ya se pausó por
           volumen o ya calló, basta una ("sí, claro"). */
        function evaluarEco(texto) {
            var hablando = !!(hablandoAhora() || S.pausaPorVoz);
            var entreFrases = S.turno && !S.turno.streamListo;
            if (!hablando && !entreFrases && performance.now() >= S.ecoHasta) return {esEco: false, hablando: false, ajenas: -1};
            var orden = String(texto || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '')
                .replace(/[^a-z\s]/g, '').trim();
            var vozReciente = performance.now() - (S.vad ? S.ultimaVozVad : S.ultimaVozMic) < VAD_TEXTO_MS;
            if (/^(no|para|espera|alto|detente|un momento|para por favor)$/.test(orden) && vozReciente) {
                return {esEco: false, hablando: !!S.turno, ajenas: 1};
            }
            if (pensando()) return {esEco: false, hablando: true, ajenas: 1};
            var todas = palabras(texto);
            var ajenas = todas.filter(function (p) {
                return !/\d/.test(p) && S.ecoPalabras.indexOf(raiz(p)) < 0;
            }).length;
            var minimo = (hablando || entreFrases) && !S.pausaPorVoz ? PALABRAS_CORTE : 1;
            return {esEco: ajenas < minimo || ajenas * 2 <= todas.length, hablando: hablando, ajenas: ajenas};
        }

        /* ── Whisper (Opera, Brave, Firefox) ───────────────────────────
           Se graba lo que el detector marca como voz. Mientras el cliente habla
           se transcribe lo que lleva (subtítulo en vivo) y, apenas calla, la
           frase completa: cuando se cumple el silencio configurado se envía esa
           transcripción, sin esperar otra. Si vuelve a hablar, se descarta. */
        function nuevaGrabacion() {
            return {grabando: false, frames: [], previos: [], segmento: 0, enCurso: null,
                    ultimoParcial: 0, completa: null, enviado: false};
        }

        function juntarAudio(frames) {
            var total = 0, i, k = 0;
            for (i = 0; i < frames.length; i++) total += frames[i].length;
            var audio = new Float32Array(total);
            for (i = 0; i < frames.length; i++) { audio.set(frames[i], k); k += frames[i].length; }
            return audio;
        }

        function textoWhisper(r) {
            var texto = ((r && r.texto) || '').trim();
            if (ALUCINACION.test(texto)) return '';
            var motivo = alucinado(texto, r && r.segundos);
            if (motivo) {
                log('Se descarta la transcripción (' + motivo + '): "' + texto.slice(0, 80) + '"');
                S.noEntendido = true;
                return '';
            }
            return texto;
        }

        /* Frase grabada → texto. En Opera, Brave y Firefox lo hace el servidor
           (Gemini, ~1 s); si falla, Whisper dentro del navegador para el resto
           de la llamada. */
        function transcribirFrase(audio) {
            var segundos = audio.length / 16000;
            function local() {
                if (!S.whisperPreparado) { S.whisperPreparado = true; prepararWhisper(); }
                return transcribir(audio).then(function (r) { r.segundos = segundos; return r; });
            }
            if (!S.sttServidor) return local();
            var inicio = performance.now();
            return Promise.resolve(op.transcribir(wavDe(audio))).then(function (r) {
                if (!r || r.error) throw new Error((r && r.message) || 'sin respuesta');
                return {texto: r.texto || '', ms: Math.round(performance.now() - inicio), segundos: segundos};
            }).catch(function (e) {
                if (!S || !S.activa) throw e;
                S.sttServidor = false;
                log('Transcripción en el servidor falló (' + e.message + '): sigue con Whisper del navegador');
                op.alError('Transcripción en el servidor: ' + e.message + ' · ' + navigator.userAgent);
                return local();
            });
        }

        /* Transcribe lo grabado hasta ahora. `hasta` = último momento con voz incluido. */
        function transcribirGrabado() {
            var g = S.grabacion, segmento = g.segmento, hasta = S.ultimaVozVad;
            g.ultimoParcial = performance.now();
            var tarea = transcribirFrase(juntarAudio(g.frames)).then(function (r) {
                return {texto: textoWhisper(r), hasta: hasta, ms: r.ms, segmento: segmento};
            }).catch(function (e) {
                log('Whisper: ' + e.message);
                op.alError('Whisper: ' + e.message + ' · ' + navigator.userAgent);
                return null;
            });
            g.enCurso = tarea;
            tarea.then(function (res) {
                if (!S || S.grabacion !== g || g.segmento !== segmento) return;
                if (g.enCurso === tarea) g.enCurso = null;
                if (!res) return;
                if (res.hasta >= S.ultimaVozVad) g.completa = res;   // no habló después: ya es la frase entera
                else if (g.grabando && res.texto && !hablandoAhora()) op.alSubtitulo('cliente', res.texto + '…');
                intentarEnviarWhisper();
            });
        }

        /* Cada cuadro del detector (~0,1 s): graba y decide si transcribir. */
        function cuadroWhisper(p, frame) {
            var g = S.grabacion, ahora = performance.now();
            var copia = new Float32Array(frame);
            if (g.grabando) {
                g.frames.push(copia);
            } else {
                g.previos.push(copia);
                if (g.previos.length > PREVIOS_WHISPER) g.previos.shift();
                return;
            }
            if (g.enCurso || g.enviado || !S.listo || S.mudo || S.pausado) return;
            var callado = ahora - S.ultimaVozVad >= SILENCIO_WHISPER_MS;
            if (callado && !(g.completa && g.completa.hasta >= S.ultimaVozVad)) {
                transcribirGrabado();                       // calló: la frase completa, ya
            } else if (!S.sttServidor && !callado && !hablandoAhora() && ahora - g.ultimoParcial >= PARCIAL_WHISPER_MS &&
                       g.frames.length * frame.length >= 16000) {
                transcribirGrabado();                       // sigue hablando: lo que lleva
            }
            intentarEnviarWhisper();
        }

        /* Se envía cuando hay transcripción de la frase entera y ya pasó el silencio configurado. */
        function intentarEnviarWhisper() {
            var g = S.grabacion;
            if (!g.grabando || g.enviado || !g.completa || g.completa.hasta < S.ultimaVozVad) return;
            if (performance.now() - S.ultimaVozVad < silencioPara(g.completa.texto)) return;
            g.enviado = true;
            usarTextoWhisper(g.completa);
        }

        function empiezaVozWhisper() {
            var g = S.grabacion;
            if (S.saludando || pensando() || sinCortar()) return;
            if (g.grabando && !g.enviado) return;
            if (S.retenido) {
                // Siguió hablando tras la pausa: lo nuevo se une a lo retenido.
                clearTimeout(S.plazoRetenido);
                if (!S.lento) { S.lento = true; log('Hablante pausado: se espera más para cerrar sus frases'); }
            }
            g.grabando = true;
            g.enviado = false;
            g.completa = null;
            g.segmento += 1;
            g.frames = g.previos.splice(0);
            g.ultimoParcial = performance.now();
            S.ultimaActividad = performance.now();
            // Reacción inmediata: el texto llega cuando Whisper transcribe lo que lleva.
            if (!hablandoAhora()) op.alSubtitulo('cliente', 'Escuchando…');
        }

        /* El detector cerró la frase: si no se envió ya, se usa la transcripción
           completa (o se transcribe el audio que entrega el detector). */
        function terminaVozWhisper(audio) {
            var g = S.grabacion;
            var enviado = g.enviado, completa = g.completa, enCurso = g.enCurso, segmento = g.segmento;
            g.grabando = false;
            g.frames = [];
            if (enviado || !S.listo || S.mudo || S.pausado || S.saludando || sinCortar()) return;
            g.enviado = true;
            if (completa && completa.hasta >= S.ultimaVozVad) { usarTextoWhisper(completa); return; }
            S.transcribiendo += 1;
            var tarea = enCurso ? enCurso.then(function (res) {
                return res && res.segmento === segmento && res.hasta >= S.ultimaVozVad ? res : null;
            }) : Promise.resolve(null);
            tarea.then(function (res) {
                return res || transcribirFrase(audio).then(function (r) {
                    return {texto: textoWhisper(r), ms: r.ms};
                });
            }).then(usarTextoWhisper).catch(function (e) {
                log('Whisper: ' + e.message);
                op.alError('Whisper: ' + e.message + ' · ' + navigator.userAgent);
            }).then(function () {
                if (S) S.transcribiendo = Math.max(0, S.transcribiendo - 1);
            });
        }

        /* Envía la frase retenida (venció su espera o lo siguiente no trajo texto). */
        function soltarRetenido() {
            if (!S) return;
            clearTimeout(S.plazoRetenido);
            if (!S.activa || !S.retenido) return;
            S.borrador = S.retenido;
            S.retenido = '';
            op.alSubtitulo('cliente', S.borrador);
            cerrarPregunta();
        }

        function usarTextoWhisper(res) {
            if (!S || !S.activa || !res) return;
            var nuevo = res.texto;
            log('Whisper (' + res.ms + ' ms): "' + nuevo + '"');
            if (!nuevo) {
                if (S.retenido) { soltarRetenido(); return; }
                op.alSubtitulo('cliente', S.noEntendido ? 'No te entendí bien, ¿me repites?' : '');
                S.noEntendido = false;
                return;
            }
            if (sinCortar()) { log('El asistente no terminó: se ignora "' + nuevo + '"'); return; }
            var eco = evaluarEco(nuevo);
            if (eco.esEco) { log('Se descarta su propio eco'); if (S.retenido) soltarRetenido(); return; }
            if (eco.hablando && !turnoBloqueado()) { log('El cliente habló encima: se corta'); interrumpir(); }
            var texto = (S.retenido ? S.retenido + ' ' : '') + nuevo;
            clearTimeout(S.plazoRetenido);
            S.retenido = '';
            if (CONECTOR_FINAL.test(texto.trim())) {
                // "quiero cotizar el carro de…": va a seguir; se espera su continuación.
                S.retenido = texto;
                S.ultimaActividad = performance.now();
                op.alSubtitulo('cliente', texto + '…');
                var espera = Math.max(RETENER_CONECTOR_MS, S.ajustes.silencio_ms * 0.8) * (S.lento ? FACTOR_LENTO : 1);
                S.plazoRetenido = setTimeout(soltarRetenido, espera);
                log('Frase colgando en un conector: se espera ' + Math.round(espera) + ' ms su continuación');
                return;
            }
            S.borrador = texto;
            // Sin tocar `ultimaPalabra`: ya calló, y el estado debe pasar directo a "entendido".
            S.ultimaActividad = performance.now();
            op.alSubtitulo('cliente', texto);
            cerrarPregunta();
        }

        function prepararReconocimiento() {
            var r = new SR();
            r.lang = 'es-EC';
            r.continuous = true;
            r.interimResults = true;
            r.onresult = function (ev) {
                var finales = '', parcial = '', anterior = '';
                S.ultimoEventoReco = performance.now();
                // Lo anterior a `baseResultados` era su propio eco: no se suma a lo que diga el cliente.
                for (var i = Math.min(S.baseResultados || 0, ev.results.length); i < ev.results.length; i++) {
                    var tramo = ev.results[i][0].transcript;
                    if (ev.results[i].isFinal) {
                        // Chrome a veces entrega dos veces el mismo tramo final: va una sola vez.
                        if (normalizarTramo(tramo) !== anterior) finales += tramo + ' ';
                        anterior = normalizarTramo(tramo);
                    } else {
                        parcial += tramo;
                    }
                }
                // Tras reiniciarse la sesión, el navegador puede repetir lo que ya estaba en `previo`.
                var previoLimpio = (S.previo || '').trim().toLowerCase();
                if (previoLimpio && finales.trim().toLowerCase().indexOf(previoLimpio) === 0) {
                    finales = finales.trim().slice(previoLimpio.length) + ' ';
                }
                // `previo`: lo que el cliente ya dijo antes de que el navegador cerrara la sesión.
                var texto = ((S.previo ? S.previo + ' ' : '') + finales + parcial).replace(/\s+/g, ' ').trim();
                // Frase confirmada y nada pendiente: se puede enviar ya (Chrome tarda
                // ~1 s en confirmarla; no se suma además todo el silencio configurado).
                S.finalListo = (finales && !parcial.trim()) ? performance.now() : 0;
                if (!texto || texto === S.oido) return;
                // Con el detector de voz: si hace rato que no oye a una persona, el texto vino del
                // fondo (tele, música, otra conversación) o del propio asistente.
                if (S.vad && performance.now() - (S.ultimaVozVad || 0) > VAD_TEXTO_MS) {
                    S.oido = texto;
                    log('Se ignora "' + texto + '": no hay voz humana (ruido o música)');
                    return;
                }
                S.oido = texto;
                S.reintentosRed = 0;
                if (sinCortar()) {
                    // No se suma a lo que diga el cliente cuando el asistente termine.
                    if (!parcial.trim()) S.baseResultados = ev.results.length;
                    return;
                }
                var eco = evaluarEco(texto);
                if (eco.esEco) {
                    // Solo eco: no vuelve a sumarse a lo que diga el cliente.
                    if (!parcial.trim() && !eco.ajenas) S.baseResultados = ev.results.length;
                    return;
                }
                if (eco.hablando && !turnoBloqueado()) {
                    log('El cliente habló encima: se corta');
                    interrumpir();
                }
                // Retomó la frase después de una pausa larga: habla pausado, se le espera más.
                if (S.borrador && !S.lento && performance.now() - S.ultimaPalabra >= PAUSA_RETOMA_MS) {
                    S.lento = true;
                    log('Hablante pausado: se espera más para cerrar sus frases');
                }
                S.borrador = texto;
                S.ultimaPalabra = performance.now();
                S.ultimaActividad = S.ultimaPalabra;
                op.alSubtitulo('cliente', texto);
            };
            r.onend = function () {
                S.oyendo = false;
                S.ultimoEventoReco = performance.now();
                S.oido = '';
                // Safari cierra la sesión en cada pausa y Chrome cada ~60 s: lo dicho se
                // conserva y el fin de la pregunta lo sigue decidiendo listaParaEnviar.
                if (S.borrador) S.previo = S.borrador;
                if (S.activa) setTimeout(escuchar, Math.max(150, (S.esperaRed || 0) - performance.now()));
            };
            r.onaudiostart = function () {
                S.audioReco = true;
                S.ultimoEventoReco = performance.now();
                // El medidor se abre cuando el reconocimiento ya tiene el micrófono:
                // abrirlos a la vez en la primera llamada (permiso recién pedido)
                // dejaba al reconocimiento sin micrófono hasta recargar la página.
                if (!S.medidorPedido) { S.medidorPedido = true; abrirMedidor(); }
            };
            r.onerror = function (e) {
                if (e.error === 'no-speech' || e.error === 'aborted') return;
                log('Reconocimiento: ' + e.error);
                if (e.error === 'audio-capture' && S.micStream) {
                    // El medidor le ganó el micrófono (Safari en iPhone): se suelta y se reintenta.
                    cerrarMedidor();
                    return;
                }
                if (e.error === 'network' && ++S.reintentosRed <= REINTENTOS_RED) {
                    // Sin red o navegador sin servicio: se reintenta con espera creciente.
                    S.esperaRed = performance.now() + Math.min(30000, 1000 * Math.pow(2, S.reintentosRed));
                    return;
                }
                var mensaje = ERRORES_RECONOCIMIENTO[e.error];
                if (mensaje) S.mudo = true;
                if (!mensaje || S.avisado[e.error]) return;
                S.avisado[e.error] = true;
                op.alAviso(mensaje);
                op.alError('Reconocimiento de voz: ' + e.error + ' · ' + navigator.userAgent);
            };
            return r;
        }

        /* Medidor del micrófono: muestra si el equipo capta la voz y detecta el
           caso "hay voz pero el navegador no devuelve texto" (p. ej. Brave). En
           el teléfono no se abre: compite con el reconocimiento por el micrófono. */
        function abrirMedidor() {
            if ((!esComputador() && !S.whisper) || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return;
            navigator.mediaDevices.getUserMedia({audio: {echoCancellation: true, noiseSuppression: true, autoGainControl: false, channelCount: 1}}).then(function (stream) {
                if (!S || !S.activa) { stream.getTracks().forEach(function (t) { t.stop(); }); return; }
                S.micStream = stream;
                var fuente = S.ctx.createMediaStreamSource(stream);
                S.medidor = S.ctx.createAnalyser();
                S.medidor.fftSize = 512;
                fuente.connect(S.medidor);
                abrirVad();
            }).catch(function (e) {
                if (!S || !S.activa) return;
                log('Micrófono: ' + e.name);
                // Con Whisper no hay otra forma de oír: queda en modo escrito, sin "Escuchando…".
                if (S.whisper) { S.mudo = true; dejarDeEscuchar(); }
                if (!S.avisado['not-allowed']) {
                    S.avisado['not-allowed'] = true;
                    op.alAviso(e.name === 'NotFoundError' ? ERRORES_RECONOCIMIENTO['audio-capture'] : ERRORES_RECONOCIMIENTO['not-allowed']);
                    op.alError('Micrófono: ' + e.name + ' · ' + navigator.userAgent);
                }
            });
        }

        /* Detector de voz: marca `ultimaVozVad` en cada cuadro con voz humana.
           Usa una copia del micrófono del medidor (no abre otro). Si no carga,
           la llamada sigue con el medidor de volumen, como antes. */
        function abrirVad() {
            if ((S.ajustes.vad === false && !S.whisper) || !window.WebAssembly || !window.AudioWorkletNode) return;
            var copia = null;
            cargarVad().then(function () {
                if (!S || !S.activa || !S.micStream) return;
                copia = new MediaStream(S.micStream.getAudioTracks().map(function (t) { return t.clone(); }));
                return window.vad.MicVAD.new({
                    model: 'legacy', baseAssetPath: VAD_BASE, onnxWASMBasePath: VAD_BASE,
                    audioContext: S.ctxVad || undefined,
                    ortConfig: function (ort) {
                        ort.env.logLevel = 'error';
                        ort.env.wasm.numThreads = 1;
                        ort.env.wasm.wasmPaths = {mjs: VAD_BASE + 'ort-wasm-simd-threaded.js',
                                                  wasm: VAD_BASE + 'ort-wasm-simd-threaded.wasm'};
                    },
                    getStream: function () { return Promise.resolve(copia); },
                    pauseStream: function () { return Promise.resolve(); },
                    resumeStream: function () { return Promise.resolve(copia); },
                    onFrameProcessed: function (p, frame) {
                        if (!S) return;
                        if (p && p.isSpeech >= VAD_UMBRAL) S.ultimaVozVad = performance.now();
                        if (S.whisper && frame) cuadroWhisper(p, frame);
                    },
                    // Más estricto que el de fábrica (0,5): la música y el ruido de fondo no abren una frase,
                    // y una frase dura al menos ~0,4 s (un golpe o una palabra suelta de la tele no cuenta).
                    positiveSpeechThreshold: VAD_UMBRAL, negativeSpeechThreshold: VAD_UMBRAL - 0.2,
                    minSpeechFrames: 4, minSpeechMs: 400,
                    // Con Whisper el detector cierra la frase tras el silencio configurado.
                    redemptionMs: S.ajustes.silencio_ms,
                    onSpeechStart: function () { if (S && S.whisper) empiezaVozWhisper(); },
                    onVADMisfire: function () {
                        if (!S || !S.whisper) return;
                        S.grabacion.grabando = false;
                        S.grabacion.frames = [];
                        // Era un ruido, no la continuación: la frase retenida sale ya.
                        if (S.retenido) S.plazoRetenido = setTimeout(soltarRetenido, 300);
                    },
                    onSpeechEnd: function (audio) { if (S && S.whisper) terminaVozWhisper(audio); },
                    startOnLoad: true
                }).then(function (detector) {
                    if (!S || !S.activa) { detector.destroy(); copia.getTracks().forEach(function (t) { t.stop(); }); return; }
                    S.vad = detector;
                    S.vadCopia = copia;
                    log('Detector de voz activo');
                });
            }).catch(function (e) {
                if (copia) copia.getTracks().forEach(function (t) { t.stop(); });
                log('Detector de voz no disponible (' + e.message + '): se usa el volumen');
                if (S && S.whisper) avisarSinTranscripcion(e.message);
            });
        }

        function cerrarVad() {
            if (S.vad) { try { S.vad.destroy(); } catch (e) { /* ya cerrado */ } }
            if (S.vadCopia) S.vadCopia.getTracks().forEach(function (t) { t.stop(); });
            if (S.ctxVad) S.ctxVad.close().catch(function () {});
            S.vad = null;
            S.vadCopia = null;
            S.ctxVad = null;
        }

        function cerrarMedidor() {
            cerrarVad();
            if (S.micStream) S.micStream.getTracks().forEach(function (t) { t.stop(); });
            S.micStream = null;
            S.medidor = null;
        }

        function nivelMic() {
            if (!S || !S.medidor) return 0;
            var datos = new Uint8Array(S.medidor.fftSize);
            S.medidor.getByteTimeDomainData(datos);
            var suma = 0;
            for (var i = 0; i < datos.length; i++) { var x = (datos[i] - 128) / 128; suma += x * x; }
            return Math.sqrt(suma / datos.length);
        }

        /* Interrumpir por volumen: con voz fuerte y sostenida encima del
           asistente se pausa su voz al instante (antes de que el reconocimiento
           entregue palabras). Si llegan palabras, onresult corta la respuesta;
           si no, era ruido y retoma. */
        function vigilarInterrupcion(ahora) {
            // La voz del navegador no pasa por el cancelador de eco del micrófono: su
            // propio sonido lo pausaría. Con ella se corta solo por palabras.
            if (!S.medidor || S.mudo || S.pausado || S.saludando || S.voz.tipo === 'navegador' || op.sinInterrupcion) return;
            if (S.pausaPorVoz) {
                if (ahora - S.pausaPorVoz > ESPERA_PALABRAS_MS) {
                    S.pausaPorVoz = 0;
                    salida(false);
                    log('Era ruido: sigue hablando');
                }
                return;
            }
            if (!hablandoAhora()) { S.vozEncimaDesde = 0; return; }
            var esVoz = !S.vad || ahora - (S.ultimaVozVad || 0) < 250;
            if (esVoz && nivelMic() > umbralVoz() * FACTOR_CORTE) {
                if (!S.vozEncimaDesde) S.vozEncimaDesde = ahora;
                if (ahora - S.vozEncimaDesde > VOZ_CORTE_MS) {
                    S.pausaPorVoz = ahora;
                    S.vozEncimaDesde = 0;
                    salida(true);
                    log('Voz encima del asistente: pausa y escucha');
                }
            } else {
                S.vozEncimaDesde = 0;
            }
        }

        /* El reconocimiento del navegador a veces queda abierto pero mudo (no entrega nada ni se
           cierra) o se cierra sin volver a abrirse: el cliente habla y nadie lo oye. Si hay voz
           en el micrófono y el reconocimiento lleva VIGILANTE_MS sin ningún evento, se reinicia;
           si debía escuchar y no está abierto, se abre. */
        function vigilarReconocimiento(ahora) {
            if (S.whisper || !S.reco || !puedeEscuchar() || ahora < (S.esperaRed || 0)) return;
            if (!S.oyendo) {
                if (ahora - (S.ultimoEventoReco || 0) > VIGILANTE_MS / 4) escuchar();
                return;
            }
            var hayVoz = S.vad ? ahora - (S.ultimaVozVad || 0) < 1000 : (S.medidor && ahora - (S.ultimaVozMic || 0) < 1000);
            if (hayVoz && ahora - (S.ultimoEventoReco || ahora) > VIGILANTE_MS) {
                log('Reconocimiento sin eventos ' + VIGILANTE_MS / 1000 + ' s con voz en el micrófono: se reinicia');
                S.ultimoEventoReco = ahora;
                try { S.reco.abort(); } catch (e) { /* ya cerrado */ }   // onend lo vuelve a abrir
            }
        }

        /* Pausa o retoma la voz del asistente (servidor o navegador). */
        function salida(pausar) {
            if (S.voz.tipo !== 'navegador') {
                (pausar ? S.ctx.suspend() : S.ctx.resume()).catch(function () {});
            } else if (window.speechSynthesis) {
                if (pausar) window.speechSynthesis.pause(); else window.speechSynthesis.resume();
            }
        }

        /* Voz sostenida en el medidor sin que llegue texto: el reconocimiento
           del navegador no está funcionando. Se avisa una vez. */
        function vigilarSinTexto(ahora) {
            // Con Whisper el texto llega recién al final de la frase: no aplica.
            if (S.whisper || !S.medidor || S.mudo || S.pausado || S.pausaPorVoz || hablandoAhora() || !S.oyendo) return;
            if (nivelMic() > umbralVoz() * 1.5) {
                if (!S.vozDesde) S.vozDesde = ahora;
                if (ahora - S.vozDesde > SIN_TEXTO_MS && ahora - S.ultimaPalabra > SIN_TEXTO_MS && !S.avisado.sinTexto) {
                    S.avisado.sinTexto = true;
                    op.alAviso('Te oigo, pero tu navegador no está convirtiendo tu voz en texto. Usa Chrome o Edge, o escríbeme.');
                    op.alError('Voz detectada sin texto del reconocimiento · ' + navigator.userAgent);
                }
            } else if (ahora - (S.vozDesde || 0) > 1500) {
                S.vozDesde = 0;
            }
        }

        /* Opera y Brave se presentan como Chrome y exponen el reconocimiento de
           voz, pero no convierten la voz en texto (ni siempre dan error). Se
           avisa al empezar para que el cliente use Chrome/Edge o escriba. */
        function nombreNavegador() {
            var ua = navigator.userAgent;
            return /OPR\/|Opera/.test(ua) ? 'Opera' : (navigator.brave ? 'Brave' : (/Firefox\//.test(ua) ? 'Firefox' : 'este navegador'));
        }

        /* Sin transcripción posible (ni nativa ni Whisper): se avisa una vez. */
        function avisarSinTranscripcion(detalle) {
            if (S.avisado.navegador) return;
            S.avisado.navegador = true;
            op.alAviso('En ' + nombreNavegador() + ' no puedo convertir tu voz en texto, así que no podré escucharte. ' +
                       'Abre esta página en Chrome o Edge para hablar, o escríbeme aquí.');
            op.alError('Sin transcripción: ' + nombreNavegador() + (detalle ? ' (' + detalle + ')' : '') + ' · ' + navigator.userAgent);
        }

        /* Opera, Brave y Firefox: se transcribe con Whisper dentro del navegador. */
        function prepararWhisper() {
            var w = whisperWorker();
            log('Transcripción con Whisper en el navegador (' + nombreNavegador() + ')' +
                (w.listo ? '' : ': la primera vez descarga el modelo (~100 MB)'));
            op.alError('Whisper en el navegador: ' + nombreNavegador() + ' · ' + navigator.userAgent);
            w.oyente = function (evento, dato) {
                if (!S || !S.activa) return;
                if (evento === 'listo') log('Whisper listo en ' + dato + ' ms');
                if (evento === 'error') { log('Whisper no cargó: ' + dato); avisarSinTranscripcion(dato); }
            };
            if (w.error) avisarSinTranscripcion(w.error);
        }

        /* ¿Terminó de hablar? Lo primero que ocurra:
           - el navegador confirmó la frase y pasaron CIERRE_FINAL_MS,
           - el micrófono lleva `silencio_ms` en silencio (medidor),
           - no llegan palabras nuevas en `silencio_ms` (sin medidor).
           Con el detector de voz (computador) manda él: mientras detecte voz
           humana no se envía, aunque el navegador ya haya confirmado la frase. */
        /* Silencio que cierra la frase: el configurado, más largo si quedó colgando en un
           conector o si el cliente habla pausado. */
        function silencioPara(texto) {
            var silencio = S.ajustes.silencio_ms;
            if (S.lento) silencio *= FACTOR_LENTO;
            if (CONECTOR_FINAL.test((texto || '').trim())) silencio *= FACTOR_CONECTOR;
            return silencio;
        }

        function listaParaEnviar(ahora) {
            var desdePalabra = ahora - S.ultimaPalabra, silencio = silencioPara(S.borrador);
            var trasFinal = Math.max(CIERRE_FINAL_MS, silencio / 2);
            if (S.vad) {
                var calla = ahora - (S.ultimaVozVad || 0);
                if (desdePalabra >= silencio * 3) return true;   // red de seguridad si el detector se equivoca
                if (calla < trasFinal) return false;
                if (S.finalListo && ahora - S.finalListo >= trasFinal) return true;
                return calla >= silencio && desdePalabra >= trasFinal;
            }
            if (S.finalListo && ahora - S.finalListo >= trasFinal) return true;
            if (S.medidor && desdePalabra >= trasFinal && ahora - (S.ultimaVozMic || 0) >= silencio) return true;
            return desdePalabra >= silencio;
        }

        /* El cliente dejó de hablar: lo escuchado va al chat. */
        function cerrarPregunta() {
            var texto = (S.borrador || '').trim();
            clearTimeout(S.plazoRetenido);
            S.retenido = '';
            S.borrador = '';
            S.previo = '';
            S.oido = '';
            S.finalListo = 0;
            // Reiniciar el reconocimiento limpia lo acumulado para la próxima pregunta.
            dejarDeEscuchar();
            var limpio = texto.toLowerCase().replace(/[¿?¡!.,]/g, '').trim();
            var soloMuletillas = limpio.split(/\s+/).length <= 2 &&
                limpio.split(/\s+/).every(function (p) { return MULETILLA.test(p); });
            if (!limpio || limpio.replace(/\s/g, '').length < 2 || MULETILLA.test(limpio) || soloMuletillas) {
                log('Se ignora "' + texto + '" (muletilla o ruido)');
                op.alSubtitulo('cliente', '');
                escuchar();
                return;
            }
            S.entendidoHasta = performance.now() + ENTENDIDO_MS;
            log('Fin de habla: "' + texto + '"');
            preguntar(texto, 'voz');
        }

        // Turno marcado por el servidor como no interrumpible (p. ej. cotizando): lo que
        // diga el cliente mientras tanto no corta el turno ni se envía.
        function turnoBloqueado() {
            return !!(S && S.turno && S.turno.bloqueado && !S.turno.streamListo);
        }

        /* ── Preguntar al chatbot (SSE) ───────────────────────────────── */
        function preguntar(texto, entrada) {
            if ((turnoBloqueado() || (sinCortar() && entrada === 'voz')) && entrada !== 'saludo') {
                log('Turno no interrumpible: se ignora "' + texto + '"');
                op.alSubtitulo('cliente', '');
                S.borrador = '';
                setTimeout(escuchar, 50);
                return false;
            }
            terminaSaludo();
            interrumpir();
            var turno = nuevoTurno(entrada);
            turno.humano = texto;
            turno.tEnvio = performance.now();
            S.turno = turno;
            // La pregunta se puede pintar ya: no hace falta esperar a que termine la respuesta hablada.
            if (op.alPregunta) op.alPregunta(turno);
            S.detalle = 'Pensando…';
            S.ultimaActividad = performance.now();
            // Permitir correcciones incluso antes del primer audio.
            setTimeout(escuchar, 50);
            var buffer = '', recibido = '';
            S.control = window.AbortController ? new AbortController() : null;
            var control = S.control;
            // El servidor no contesta (reinicio, red del teléfono): no se queda "pensando" para
            // siempre. El plazo se renueva con cada evento que llega (etapas, tokens).
            var plazo = null;
            function rearmarPlazo() {
                clearTimeout(plazo);
                plazo = setTimeout(function () {
                    if (!S || !S.activa || S.turno !== turno || recibido || turno.cerrado) return;
                    log('Sin respuesta del servidor en ' + SIN_RESPUESTA_MS / 1000 + ' s');
                    op.alError('Sin respuesta del servidor en ' + SIN_RESPUESTA_MS / 1000 + ' s · ' + navigator.userAgent);
                    if (control) { try { control.abort(); } catch (e) { /* cerrado */ } }
                    turno.streamListo = true;
                    turno.ia = MENSAJE_SIN_RESPUESTA;
                    respuestaLista(turno);
                    op.alSubtitulo('asistente', turno.ia);
                    encolar(turno, turno.ia);
                    if (!turno.pendientes) cerrarTurno(turno);
                }, SIN_RESPUESTA_MS);
            }
            rearmarPlazo();

            function soltar(final) {
                var partes = cortarFrases(buffer, final, !turno.primeraSoltada);
                buffer = partes[1];
                if (partes[0].length) turno.primeraSoltada = true;
                partes[0].forEach(function (f) { encolar(turno, f); });
            }

            return Promise.resolve(op.preguntar(texto, S.control ? S.control.signal : undefined, entrada)).then(function (r) {
                if (S.turno !== turno) return;
                var tipo = (r.headers && r.headers.get('content-type')) || '';
                if (!r.ok || !r.body || tipo.indexOf('text/event-stream') === -1) {
                    // Un 502 de nginx trae HTML: su texto técnico no se lee al cliente.
                    return r.json().catch(function () { return {}; }).then(function (d) {
                        var error = new Error(d.message || MENSAJE_ERROR);
                        error.paraCliente = true;
                        throw error;
                    });
                }
                var lector = r.body.getReader(), decoder = new TextDecoder('utf-8'), crudo = '';
                function leer() {
                    return lector.read().then(function (paso) {
                        if (S.turno !== turno) { try { lector.cancel(); } catch (e) { /* cerrado */ } return; }
                        if (paso.done) return;
                        crudo += decoder.decode(paso.value, {stream: true});
                        var bloques = crudo.split('\n\n');
                        crudo = bloques.pop();
                        if (bloques.length) rearmarPlazo();
                        bloques.forEach(function (b) {
                            var linea = b.replace(/^data:\s?/, '').trim();
                            if (!linea) return;
                            var ev;
                            try { ev = JSON.parse(linea); } catch (e) { return; }
                            if (ev.tipo === 'etapa') {
                                S.detalle = ev.texto;
                                if (ev.bloquear && !turno.bloqueado) {
                                    turno.bloqueado = true;
                                    if (op.alAviso) op.alAviso((ev.texto || 'Estoy trabajando') + ' Dame un momento, no me cortes.');
                                }
                                return;
                            }
                            if (ev.tipo === 'token') {
                                recibido += ev.texto;
                                buffer += ev.texto;
                                op.alSubtitulo('asistente', hablable(recibido));
                                soltar(false);
                            } else if (ev.tipo === 'fin') {
                                turno.mensajeId = ev.mensaje_id;
                                // Respuestas que no vienen por tokens (fijas, cache, error): se dicen enteras.
                                if (!recibido && ev.respuesta) {
                                    recibido = ev.respuesta;
                                    buffer = ev.respuesta;
                                    op.alSubtitulo('asistente', hablable(recibido));
                                }
                            }
                        });
                        return leer();
                    });
                }
                return leer();
            }).then(function () {
                clearTimeout(plazo);
                if (turno.bloqueado && op.alAviso) op.alAviso('');
                if (!S || S.turno !== turno) return;
                soltar(true);
                turno.ia = hablable(recibido);
                turno.streamListo = true;
                respuestaLista(turno);
                S.detalle = '';
                if (!turno.pendientes) cerrarTurno(turno);
            }).catch(function (e) {
                clearTimeout(plazo);
                if (!S || !S.activa || S.turno !== turno || (e && e.name === 'AbortError')) return;
                log('Chat: ' + e.message);
                if (!e.paraCliente) op.alError('Chat de voz: ' + e.message + ' · ' + navigator.userAgent);
                turno.streamListo = true;
                turno.ia = e.paraCliente ? e.message : MENSAJE_ERROR;
                respuestaLista(turno);
                op.alSubtitulo('asistente', turno.ia);
                encolar(turno, turno.ia);
                if (!turno.pendientes) cerrarTurno(turno);
            });
        }

        /* La respuesta completa ya llegó (aunque todavía se esté diciendo): el widget puede
           pintarla en el chat sin esperar al final del audio. Una sola vez por turno. */
        function respuestaLista(turno) {
            if (turno.avisada || !op.alRespuesta) return;
            turno.avisada = true;
            op.alRespuesta(turno);
        }

        /* ── Hablar ───────────────────────────────────────────────────── */
        function encolar(turno, frase) {
            var texto = hablable(frase);
            if (!texto || !S || S.turno !== turno) return;
            S.ecoPalabras = S.ecoPalabras.concat(palabras(texto).map(raiz)).slice(-160);
            turno.pendientes += 1;
            vigilarTurno(turno);
            if (S.voz.tipo !== 'navegador') encolarServidor(turno, texto);
            else encolarNavegador(turno, texto);
        }

        function alTerminarFrase(turno) {
            turno.pendientes -= 1;
            if (turno.pendientes > 0) vigilarTurno(turno);
            else clearTimeout(turno.vigilante);
            if (turno.streamListo && turno.pendientes <= 0 && S.turno === turno) cerrarTurno(turno);
        }

        /* Se rearma con cada frase encolada o terminada. Si vence, el turno no avanzaba. */
        function vigilarTurno(turno) {
            clearTimeout(turno.vigilante);
            turno.vigilante = setTimeout(function () {
                if (!S || S.turno !== turno || turno.cerrado || turno.pendientes <= 0) return;
                if (S.pausado || hablandoAhora()) { vigilarTurno(turno); return; }
                log('Turno sin avanzar en ' + VIGILANTE_TURNO_MS / 1000 + ' s: se cierra (audio ' +
                    (S.ctx ? S.ctx.state : '-') + ')');
                turno.voz.errores.push('turno sin avanzar');
                (turno.controlesTts || []).forEach(function (control) { control.abort(); });
                (turno.colaTts || []).splice(0).forEach(function (tarea) {
                    tarea.rechazar(new DOMException('Turno cancelado', 'AbortError'));
                });
                callarse();
                turno.pendientes = 0;
                if (turno.streamListo) cerrarTurno(turno);
            }, VIGILANTE_TURNO_MS);
        }

        function marcarPrimerAudio(turno) {
            if (turno.tPrimerAudio) return;
            turno.tPrimerAudio = performance.now();
            if (turno.tEnvio) turno.primerAudioMs = Math.round(turno.tPrimerAudio - turno.tEnvio);
            // Ya habla: se vuelve a escuchar para que el cliente pueda cortarlo con una frase.
            setTimeout(escuchar, 300);
        }

        function encolarNavegador(turno, texto) {
            S.pendientesNavegador += 1;
            turno.voz.frases += 1;
            frasePorNavegador(turno, texto, vozDelNavegador(S.voz.nombre), function () {
                if (!S) return;
                S.pendientesNavegador = Math.max(0, S.pendientesNavegador - 1);
                S.finAudio = performance.now();
                S.ecoHasta = S.finAudio + ECO_COLA_MS;
                if (turno.tPrimerAudio) turno.audioS = (performance.now() - turno.tPrimerAudio) / 1000;
                alTerminarFrase(turno);
                if (!S.pendientesNavegador) escuchar();
            });
        }

        /* Dos síntesis simultáneas como máximo; reproducción en el orden original.
           Al interrumpir, se cancelan las peticiones y se vacía la cola pendiente. */
        function sintetizarEnCola(turno, texto) {
            turno.colaTts = turno.colaTts || [];
            turno.controlesTts = turno.controlesTts || [];
            turno.activosTts = turno.activosTts || 0;
            function avanzar() {
                while (S && S.turno === turno && !turno.cerrado && turno.activosTts < 2 && turno.colaTts.length) {
                    (function (tarea) {
                        var control = new AbortController();
                        turno.controlesTts.push(control);
                        turno.activosTts += 1;
                        var plazo;
                        var vencida = new Promise(function (listo, falla) {
                            plazo = setTimeout(function () {
                                control.abort();
                                falla(new Error('la voz no llegó en ' + PLAZO_FRASE_MS / 1000 + ' s'));
                            }, PLAZO_FRASE_MS);
                        });
                        Promise.race([Promise.resolve().then(function () { return op.decir(tarea.texto, control.signal); }),
                                      vencida])
                            .then(tarea.resolver, tarea.rechazar).then(function () {
                                clearTimeout(plazo);
                                turno.activosTts -= 1;
                                var indice = turno.controlesTts.indexOf(control);
                                if (indice >= 0) turno.controlesTts.splice(indice, 1);
                                avanzar();
                            });
                    }(turno.colaTts.shift()));
                }
            }
            return new Promise(function (resolver, rechazar) {
                turno.colaTts.push({texto: texto, resolver: resolver, rechazar: rechazar});
                avanzar();
            });
        }
        function encolarServidor(turno, texto) {
            turno.voz.frases += 1;
            var audio = sintetizarEnCola(turno, texto).then(function (d) {
                if (!S || S.turno !== turno) throw new DOMException('Turno cancelado', 'AbortError');
                if (d.error) throw new Error(d.message || 'La voz de IA no respondió.');
                return audioABuffer(S.ctx, d);
            });
            audio.catch(function () {}); // la cola de reproducción atenderá el rechazo
            S.cadena = S.cadena.then(function () { return audio; }).then(function (buffer) {
                if (!S || S.turno !== turno) return;
                return new Promise(function (listo) {
                    var fuente = S.ctx.createBufferSource();
                    fuente.buffer = buffer;
                    fuente.connect(S.ganancia);
                    S.fuentes.push(fuente);
                    fuente.onended = function () {
                        var k = S ? S.fuentes.indexOf(fuente) : -1;
                        if (k >= 0) S.fuentes.splice(k, 1);
                        if (S) { S.finAudio = performance.now(); S.ecoHasta = S.finAudio + ECO_COLA_MS; }
                        turno.voz.sonaron += 1;
                        listo();
                    };
                    // Suspendido (o 'interrupted' en iPhone al abrir el micrófono) el audio
                    // "arranca" sin sonar y el saludo quedaba mudo.
                    if (S.ctx.state !== 'running' && !S.pausado) {
                        log('Audio ' + S.ctx.state + ': se reanuda');
                        S.ctx.resume().catch(function () {});
                    }
                    marcarPrimerAudio(turno);
                    turno.audioS += buffer.duration;
                    fuente.start();
                });
            }).catch(function (e) {
                if (!S || S.turno !== turno || (e && e.name === 'AbortError')) return;
                log('Voz del servidor: ' + e.message + ' (esta frase la dice el navegador)');
                op.alError('TTS: ' + e.message);
                turno.voz.errores.push('voz del servidor: ' + e.message);
                if (!S || S.turno !== turno || !window.speechSynthesis) { turno.voz.fallaron += 1; return; }
                turno.voz.respaldo += 1;
                S.pendientesNavegador += 1;
                return new Promise(function (listo) {
                    frasePorNavegador(turno, texto, vozDelNavegador(''), function () {
                        if (S) {
                            S.pendientesNavegador = Math.max(0, S.pendientesNavegador - 1);
                            S.finAudio = performance.now();
                            S.ecoHasta = S.finAudio + ECO_COLA_MS;
                        }
                        listo();
                    });
                });
            }).then(function () {
                if (!S || S.turno !== turno) return;
                alTerminarFrase(turno);
                if (!S.fuentes.length && !S.pendientesNavegador) escuchar();
            });
        }

        function callarse() {
            if (!S) return;
            S.pausaPorVoz = 0;
            if (S.ctx && S.ctx.state === 'suspended' && !S.pausado) S.ctx.resume().catch(function () {});
            if (window.speechSynthesis) {
                // cancel() sobre un sintetizador en pausa lo deja en pausa: la siguiente llamada quedaba muda.
                window.speechSynthesis.resume();
                window.speechSynthesis.cancel();
            }
            S.pendientesNavegador = 0;
            S.fuentes.forEach(function (f) { try { f.stop(); } catch (e) { /* ya terminó */ } });
            S.fuentes = [];
            S.cadena = Promise.resolve();
        }

        /* Corta lo que está diciendo y la respuesta en curso (el cliente habló). */
        function interrumpir() {
            var t = S.turno;
            if (!t) { callarse(); return; }
            if (S.control) { try { S.control.abort(); } catch (e) { /* cerrado */ } }
            (t.controlesTts || []).forEach(function (control) { control.abort(); });
            (t.colaTts || []).splice(0).forEach(function (tarea) {
                tarea.rechazar(new DOMException('Turno cancelado', 'AbortError'));
            });
            callarse();
            if (!t.streamListo || t.pendientes > 0) {
                t.interrumpido = true;
                t.streamListo = true;
                cerrarTurno(t);
            }
        }

        function cerrarTurno(t) {
            if (t.cerrado) return;
            t.cerrado = true;
            if (t.entrada === 'saludo') terminaSaludo();
            if (S.turno === t) S.turno = null;
            // Su voz sigue llegando al reconocimiento un momento después de callarse.
            if (t.ia) S.ecoHasta = performance.now() + ECO_COLA_MS;
            S.ultimaActividad = performance.now();
            if (!t.humano && !t.ia) return;
            if (t.ia && t.voz.frases) reportarVoz(t);
            op.alTurno(t);
            Promise.resolve(op.guardarTurno(t)).catch(function (e) { log('No se pintó el turno: ' + e.message); });
            escuchar();
        }

        /* Cómo sonó la respuesta: el servidor lo guarda en su mensaje (traza de Conversaciones). */
        function reportarVoz(t) {
            if (!op.reportarVoz) return;
            Promise.resolve(op.reportarVoz({
                mensaje_id: t.mensajeId || '', texto: (t.ia || '').slice(0, 120), voz: S.voz.tipo,
                frases: t.voz.frases, sonaron: t.voz.sonaron, fallaron: t.voz.fallaron, respaldo: t.voz.respaldo,
                primer_audio_ms: t.primerAudioMs || '', interrumpido: t.interrumpido ? 'true' : 'false',
                // Cómo se escuchó la pregunta: va a la traza de la conversación (costos por turno).
                escucha: !S.whisper ? 'nativo' : (S.sttServidor ? (S.motorEscucha === 'whisper' ? 'whisper_servidor' : 'gemini')
                                                                : 'whisper_navegador'),
                errores: JSON.stringify(t.voz.errores.slice(0, 5))
            })).catch(function () { /* la traza no debe cortar la llamada */ });
        }

        /* ── API pública ──────────────────────────────────────────────── */
        function iniciar() {
            if (S && S.activa) return Promise.resolve();
            var conWhisper = !reconocimientoNativo() && puedeWhisper();
            if (!SR && !conWhisper) {
                op.alFin('Tu navegador no reconoce la voz. Usa Chrome, Edge o Safari, o sigue por el chat.');
                return Promise.reject(new Error('sin reconocimiento de voz'));
            }
            var Ctx = window.AudioContext || window.webkitAudioContext;
            S = {activa: true, listo: false, mudo: false, pausado: false, inicio: performance.now(),
                 turno: null, borrador: '', oido: '', oyendo: false, ultimaPalabra: 0, entendidoHasta: 0,
                 ultimaActividad: performance.now(), detalle: '', control: null, ecoPalabras: [], ecoHasta: 0, baseResultados: 0,
                 pendientesNavegador: 0, fuentes: [], cadena: Promise.resolve(), modelo: '',
                 voz: {tipo: 'navegador'}, ctx: null, ganancia: null, analizador: null,
                 medidor: null, medidorPedido: false, micStream: null, vozDesde: 0, avisado: {}, audioReco: false,
                 pausaPorVoz: 0, vozEncimaDesde: 0, finalListo: 0, ultimaVozMic: 0, vad: null, vadCopia: null, ultimaVozVad: 0, ctxVad: null,
                 previo: '', esperaRed: 0, reintentosRed: 0, lento: false, reinicios: [], ultimoEventoReco: 0, retenido: '', plazoRetenido: null, whisper: conWhisper, transcribiendo: 0, grabacion: null,
                 saludando: true, plazoSaludo: null, sttServidor: false, whisperPreparado: false, noEntendido: false,
                 ajustes: {silencio_ms: 900, umbral_mic: 0.02, corte_local: false, inactividad_min: 3}};
            // En el mismo toque del cliente: el navegador solo deja sonar audio tras un gesto.
            S.ctx = new Ctx();
            // Chrome/Opera pueden crearlo suspendido aun dentro del toque: se reanuda ya.
            S.ctx.resume().catch(function () {});
            S.ganancia = S.ctx.createGain();
            S.ganancia.connect(S.ctx.destination);
            // El detector de voz (solo computador) necesita su contexto creado en este mismo toque:
            // Safari deja suspendido el que se crea después.
            if (esComputador() || S.whisper) S.ctxVad = new Ctx();
            if (window.speechSynthesis) {
                window.speechSynthesis.resume();
                window.speechSynthesis.cancel();
                window.speechSynthesis.speak(new SpeechSynthesisUtterance(''));
            }
            if (S.whisper) {
                // Sin reconocimiento nativo que compita por el micrófono: se abre ya, en este toque.
                S.reco = null;
                S.grabacion = nuevaGrabacion();
                S.medidorPedido = true;
                abrirMedidor();
            } else {
                S.reco = prepararReconocimiento();
            }
            requestAnimationFrame(cuadro);
            return Promise.resolve(op.pedirSesion()).then(function (d) {
                if (!S || !S.activa) return;
                if (d.error) throw new Error(d.message || 'No se pudo abrir la llamada.');
                S.modelo = d.modelo || '';
                S.voz = d.voz || {tipo: 'navegador'};
                Object.keys(d.ajustes || {}).forEach(function (k) { S.ajustes[k] = d.ajustes[k]; });
                // Idioma de la escucha elegido en el laboratorio (el reconocimiento se creó antes de la sesión).
                if (S.reco && S.ajustes.idioma) S.reco.lang = S.ajustes.idioma;
                if (S.vad) S.vad.setOptions({redemptionMs: S.ajustes.silencio_ms});
                if (S.voz.tipo !== 'navegador') {
                    S.analizador = S.ctx.createAnalyser();
                    S.analizador.fftSize = 512;
                    S.ganancia.disconnect();
                    S.ganancia.connect(S.analizador);
                    S.analizador.connect(S.ctx.destination);
                }
                // Opera, Brave, Firefox: transcribe el servidor si lo ofrece (y el
                // widget sabe enviarle el audio); si no, Whisper dentro del navegador.
                S.sttServidor = !!(S.whisper && op.transcribir && d.transcripcion === 'servidor');
                S.motorEscucha = d.escucha || '';
                if (S.sttServidor) log('Transcripción en el servidor (' + nombreNavegador() + ')');
                else if (S.whisper) { S.whisperPreparado = true; prepararWhisper(); }
                S.listo = true;
                log('Chatbot ' + S.modelo + ' · voz ' + (S.voz.tipo !== 'navegador' ? S.voz.tipo + (S.voz.nombre ? ' (' + S.voz.nombre + ')' : '') : 'del navegador'));
                op.alSugerencias(d.sugerencias || []);
                op.alConectado();
                var saludo = nuevoTurno('saludo');
                saludo.ia = d.saludo || '';
                saludo.tEnvio = performance.now();
                saludo.mensajeId = d.saludo_id || null;
                saludo.streamListo = true;
                S.turno = saludo;
                // Si el audio del saludo no llega a sonar (bloqueado, red), no se
                // queda la llamada sorda: escucha igual pasado este plazo.
                S.plazoSaludo = setTimeout(function () { terminaSaludo(); escuchar(); }, PLAZO_SALUDO_MS);
                op.alSubtitulo('asistente', saludo.ia);
                respuestaLista(saludo);
                // Por frases, la primera corta: antes iba entero a la voz (5 s en sonar).
                cortarFrases(saludo.ia, true, true)[0].forEach(function (f) { encolar(saludo, f); });
                if (!saludo.pendientes) cerrarTurno(saludo);
                escuchar();
            }).catch(function (e) { terminar(e.message); throw e; });
        }

        // iPhone suspende el audio al pasar a otra app: al volver, se reanuda.
        if (typeof document !== 'undefined') {
            document.addEventListener('visibilitychange', function () {
                if (document.hidden || !S || !S.activa || S.pausado || !S.ctx) return;
                if (S.ctx.state !== 'running') S.ctx.resume().catch(function () {});
            });
        }

        function terminar(motivo) {
            if (!S || !S.activa) return;
            S.activa = false;
            // Cierra el turno en curso: queda pintado en el chat y sus plazos ya no actúan.
            interrumpir();
            dejarDeEscuchar();
            cerrarMedidor();
            if (S.ctx) S.ctx.close().catch(function () {});
            op.alEstado('apagado', {});
            log('Llamada terminada');
            op.alFin(motivo || '');
        }

        function enviarTexto(texto) {
            if (!S || !S.activa || !S.listo || !texto) return false;
            S.borrador = '';
            S.previo = '';
            preguntar(texto, 'texto');
            return true;
        }

        function silenciar(si) {
            if (!S) return;
            S.mudo = !!si;
            if (S.mudo) { S.borrador = ''; S.previo = ''; dejarDeEscuchar(); } else { escuchar(); }
        }

        function pausar(si) {
            if (!S) return;
            S.pausado = !!si;
            if (S.voz.tipo !== 'navegador') {
                (si ? S.ctx.suspend() : S.ctx.resume()).catch(function () {});
            } else if (window.speechSynthesis) {
                if (si) window.speechSynthesis.pause(); else window.speechSynthesis.resume();
            }
        }

        /* Botón "Enviar": manda ya lo escuchado, sin esperar el silencio.
           false si todavía no se escuchó nada. */
        function enviarAhora() {
            if (!S || !S.activa || !(S.borrador || '').trim()) return false;
            cerrarPregunta();
            return true;
        }

        return {
            iniciar: iniciar, terminar: terminar, enviarTexto: enviarTexto, silenciar: silenciar, pausar: pausar,
            enviarAhora: enviarAhora,
            nivelMicrofono: function () {
                if (S && S.medidor) return nivelMic();
                return S && S.oyendo && performance.now() - S.ultimaPalabra < 250 ? 0.5 : 0;
            },
            activa: function () { return !!(S && S.activa); }
        };
    };
})();
