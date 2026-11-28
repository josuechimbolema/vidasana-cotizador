/* Motor de voz común (Gemini Live), compartido por todos los agentes: laboratorio y
   el chat público. No toca el DOM: avisa por callbacks y cada pantalla dibuja.

   var motor = VidaSanaMotor({
       urlWorklet,                          // captura-worklet.js
       pedirSesion(handle) -> Promise<datos> // ws_url, modelo, saludo, sugerencias, ajustes
                                            // (handle = reanudar la sesión de Google)
       ejecutarTool(nombre, args) -> Promise<{texto, tarjeta}>
       guardarTurno(turno) -> Promise       // turno cerrado (humano, ia, métricas, uso)
       saludar: true,                       // el asistente habla primero
       alEstado(estado, info), alSubtitulo(quien, texto), alTarjeta(t),
       alTurno(turno), alSugerencias(lista), alLog(texto), alFin(motivo), alAviso(texto),
       alError(detalle),                    // falla técnica para registrar en el servidor
       alConectado()                        // Google confirmó la sesión: ya se puede hablar
   });
   motor.iniciar(); motor.enviarTexto('...'); motor.silenciar(true);
   motor.pausar(true); motor.terminar();

   Estados: apagado · reposo · escuchando · cerrando (pausa del cliente, se va
   cumpliendo el silencio que cierra el turno) · entendido · procesando · hablando.
   Métrica principal: ms entre que el cliente deja de hablar (o envía el texto)
   y suena el primer audio del asistente. */
(function () {
    'use strict';

    var TASA_SALIDA = 24000;
    var VOZ_MINIMA_MS = 150;       // voz sostenida para considerar que el cliente habla
    var PAUSA_MINIMA_MS = 180;     // desde aquí se empieza a llenar el anillo de cierre
    var ENTENDIDO_MS = 700;
    var ESPERA_LOCAL_MS = 8000;    // si Google no responde, se deja de mostrar "procesando"
    var FACTOR_UMBRAL_HABLANDO = 2.5; // con el asistente hablando, hace falta más voz para interrumpir
    var COMPUERTA_COLA_MS = 400;   // la compuerta sigue abierta tras la última voz (fin de palabras)
    var ESPERA_CONEXION_MS = 7000; // sin confirmación de Google: se reintenta una vez
    var MAX_RECONEXIONES = 3;
    var ESPERA_SALUDO_MS = 7000;   // sin saludo en este tiempo (y sin voz del cliente) se reenvía      // cortes seguidos que se reanudan solos
    var BLOQUES_PREVIOS = 5;       // ~200 ms guardados para no cortar el inicio de la palabra

    var DETALLE_HERRAMIENTA = {
        resumen_cotizacion: 'Revisando tu cotización…',
        precio_plan: 'Revisando el precio…',
        coberturas_plan: 'Revisando las coberturas…',
        buscar_conocimiento: 'Buscando en la información de la aseguradora…',
        mostrar_contacto_asesor: 'Buscando a tu asesor…'
    };

    function aBase64(buffer) {
        var bytes = new Uint8Array(buffer), bin = '';
        for (var i = 0; i < bytes.length; i += 0x8000) {
            bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
        }
        return btoa(bin);
    }

    function nuevoTurno() {
        return {
            turnoId: window.crypto.randomUUID ? window.crypto.randomUUID() : Date.now().toString(36) + '-' + Array.from(window.crypto.getRandomValues(new Uint32Array(4))).join('-'),
            humano: '', ia: '', inicio: performance.now(), entrada: 'voz', pendiente: false,
            tEnvio: null, tFinHabla: null, tPrimerAudio: null, herramientas: [], audioS: 0,
            interrumpido: false, uso: {entrada: 0, salida: 0, pensamiento: 0, detalle: {}}
        };
    }

    window.IAVozMotor = window.VidaSanaMotor = function (op) {
        var nada = function () {};
        ['alEstado', 'alSubtitulo', 'alTarjeta', 'alTurno', 'alSugerencias', 'alLog', 'alFin', 'alAviso', 'alError', 'alConectado']
            .forEach(function (k) { op[k] = op[k] || nada; });

        var S = null;

        function log(texto) {
            var t = S && S.inicio ? ((performance.now() - S.inicio) / 1000).toFixed(1) + 's' : '--';
            op.alLog('[' + t + '] ' + texto);
        }

        /* ── Audio de salida (PCM 24 kHz) ─────────────────────────────── */
        function prepararSalida() {
            var Ctx = window.AudioContext || window.webkitAudioContext;
            S.ctxSalida = new Ctx();
            S.ganancia = S.ctxSalida.createGain();
            S.analizador = S.ctxSalida.createAnalyser();
            S.analizador.fftSize = 512;
            S.ganancia.connect(S.analizador);
            S.analizador.connect(S.ctxSalida.destination);
        }

        function reproducir(base64) {
            var bin = atob(base64);
            var n = bin.length >> 1;
            var buffer = S.ctxSalida.createBuffer(1, n, TASA_SALIDA);
            var canal = buffer.getChannelData(0);
            for (var i = 0; i < n; i++) {
                var v = bin.charCodeAt(2 * i) | (bin.charCodeAt(2 * i + 1) << 8);
                canal[i] = (v >= 0x8000 ? v - 0x10000 : v) / 32768;
            }
            var fuente = S.ctxSalida.createBufferSource();
            fuente.buffer = buffer;
            fuente.connect(S.ganancia);
            var inicio = Math.max(S.cabeza, S.ctxSalida.currentTime + 0.03);
            fuente.start(inicio);
            S.cabeza = inicio + buffer.duration;
            S.turno.audioS += buffer.duration;
            S.fuentes.push(fuente);
            fuente.onended = function () {
                var k = S ? S.fuentes.indexOf(fuente) : -1;
                if (k >= 0) S.fuentes.splice(k, 1);
            };
        }

        function cortarAudio() {
            S.fuentes.forEach(function (f) { try { f.stop(); } catch (e) { /* ya terminó */ } });
            S.fuentes = [];
            S.cabeza = 0;
        }

        function hablando() {
            return !!S.ctxSalida && S.fuentes.length > 0 && S.cabeza > S.ctxSalida.currentTime && !S.pausado;
        }

        function nivelSalida() {
            var datos = new Uint8Array(S.analizador.fftSize);
            S.analizador.getByteTimeDomainData(datos);
            var suma = 0;
            for (var i = 0; i < datos.length; i++) { var x = (datos[i] - 128) / 128; suma += x * x; }
            return Math.min(1, Math.sqrt(suma / datos.length) * 5);
        }

        /* ── Micrófono (PCM 16 kHz vía AudioWorklet) + detección local ── */
        function abrirMicrofono() {
            if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
                return Promise.reject(new Error('Tu navegador no permite usar el micrófono en esta página.'));
            }
            return navigator.mediaDevices.getUserMedia({
                audio: {echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1}
            }).then(function (stream) {
                if (!S.activa) {   // colgó mientras el navegador pedía el permiso
                    stream.getTracks().forEach(function (t) { t.stop(); });
                    throw new Error('llamada terminada');
                }
                S.micStream = stream;
                var Ctx = window.AudioContext || window.webkitAudioContext;
                S.ctxEntrada = new Ctx();
                return S.ctxEntrada.audioWorklet.addModule(op.urlWorklet).then(function () {
                    if (!S.activa) return;
                    var fuente = S.ctxEntrada.createMediaStreamSource(stream);
                    var nodo = new AudioWorkletNode(S.ctxEntrada, 'captura-pcm16');
                    var mudo = S.ctxEntrada.createGain();
                    mudo.gain.value = 0;
                    fuente.connect(nodo);
                    nodo.connect(mudo);
                    mudo.connect(S.ctxEntrada.destination);
                    nodo.port.onmessage = function (e) { alBloqueMic(e.data); };
                });
            });
        }

        /* Compuerta de ruido: por debajo del umbral se envía SILENCIO en vez del
           audio real, así el detector de voz de Google no confunde ruido de fondo
           con el cliente ni corta al asistente. Mientras el asistente habla el
           umbral sube (FACTOR_UMBRAL_HABLANDO) para no abrir por eco. Se guardan
           los últimos bloques para no comerse el inicio de la palabra. */
        function alBloqueMic(dato) {
            if (!S || !S.activa) return;
            S.nivelMic = S.mudo ? 0 : dato.rms;
            if (!S.listo) return;
            var ahora = performance.now();
            var asistenteHabla = hablando();
            var umbral = S.ajustes.umbral_mic * (asistenteHabla ? FACTOR_UMBRAL_HABLANDO : 1);
            if (S.nivelMic > umbral) {
                if (!S.vozDesde) S.vozDesde = ahora;
                S.ultimaVoz = ahora;
                S.ultimaActividad = ahora;
                // Voz sostenida = el cliente habla (un golpe o un ruido corto no cuenta).
                // Abre la compuerta siempre, también para interrumpir al asistente.
                if (ahora - S.vozDesde > VOZ_MINIMA_MS) {
                    S.compuertaHasta = ahora + COMPUERTA_COLA_MS;
                    if (!asistenteHabla || S.ajustes.corte_local) S.clienteHablo = true;
                }
            } else {
                S.vozDesde = 0;
            }
            if (S.mudo) return;
            if (ahora < S.compuertaHasta) {
                S.previos.forEach(enviarPcm);
                S.previos = [];
                enviarPcm(dato.pcm);
            } else {
                S.previos.push(dato.pcm);
                if (S.previos.length > BLOQUES_PREVIOS) S.previos.shift();
                enviarPcm(silencio(dato.pcm.byteLength));
            }
        }

        function enviarPcm(pcm) {
            enviar({realtimeInput: {audio: {data: aBase64(pcm), mimeType: 'audio/pcm;rate=16000'}}});
        }

        var silencios = {};
        function silencio(bytes) {
            if (!silencios[bytes]) silencios[bytes] = new ArrayBuffer(bytes);
            return silencios[bytes];
        }

        function cerrarMicrofono() {
            if (S.micStream) S.micStream.getTracks().forEach(function (t) { t.stop(); });
            if (S.ctxEntrada) S.ctxEntrada.close().catch(function () {});
        }

        /* ── Turnos ───────────────────────────────────────────────────── */
        function cerrarTurno() {
            var t = S.turno;
            S.turno = nuevoTurno();
            S.esperaLocalHasta = 0;
            if (S.reconectarAlTerminarTurno) setTimeout(function () { reconectar('aviso de Google'); }, 0);
            if (!t.humano && !t.ia && !t.audioS) return;
            var ref = t.tEnvio || t.tFinHabla;
            t.primerAudioMs = (t.tPrimerAudio && ref && t.tPrimerAudio > ref) ? Math.round(t.tPrimerAudio - ref) : null;
            t.motor = 'live';
            t.modelo = S.modelo;
            op.alTurno(t);
            function guardar(intento) {
                Promise.resolve().then(function () { return op.guardarTurno(t); }).catch(function (e) {
                    if (intento < 2) setTimeout(function () { guardar(intento + 1); }, 500 * Math.pow(3, intento));
                    else log('No se guardó el turno: ' + e.message);
                });
            }
            guardar(0);
        }

        function sumarUso(u) {
            var uso = S.turno.uso;
            uso.entrada += u.promptTokenCount || 0;
            uso.salida += u.responseTokenCount || 0;
            uso.pensamiento += u.thoughtsTokenCount || 0;
            (u.promptTokensDetails || []).forEach(function (d) {
                uso.detalle['entrada_' + d.modality] = (uso.detalle['entrada_' + d.modality] || 0) + (d.tokenCount || 0);
            });
            (u.responseTokensDetails || []).forEach(function (d) {
                uso.detalle['salida_' + d.modality] = (uso.detalle['salida_' + d.modality] || 0) + (d.tokenCount || 0);
            });
        }

        /* ── Conexión con Gemini Live ─────────────────────────────────── */
        function enviar(obj) {
            if (S && S.ws && S.ws.readyState === WebSocket.OPEN) S.ws.send(JSON.stringify(obj));
        }

        function alMensaje(m) {
            if (m.usageMetadata) sumarUso(m.usageMetadata);
            if (m.setupComplete) return alSesionLista();
            if (m.toolCall) return atenderHerramientas(m.toolCall.functionCalls || []);
            if (m.sessionResumptionUpdate) {
                var u = m.sessionResumptionUpdate;
                if (u.newHandle && u.resumable !== false) S.handle = u.newHandle;
                return;
            }
            if (m.goAway) return alAvisoDeCierre(m.goAway.timeLeft);
            var sc = m.serverContent;
            if (!sc) return;
            S.ultimoContenido = performance.now();

            if (sc.interrupted) {
                cortarAudio();
                S.turno.interrumpido = true;
                log('El cliente interrumpió');
                cerrarTurno();
            }
            if (sc.inputTranscription && sc.inputTranscription.text) {
                S.turno.humano += sc.inputTranscription.text;
                S.turno.pendiente = true;
                op.alSubtitulo('cliente', S.turno.humano);
            }
            (sc.modelTurn && sc.modelTurn.parts || []).forEach(function (p) {
                if (p.thought || !p.inlineData || !/^audio\/pcm/.test(p.inlineData.mimeType || '')) return;
                if (!S.turno.tPrimerAudio) {
                    S.turno.tPrimerAudio = performance.now();
                    S.turno.tFinHabla = S.ultimaVoz > S.turno.inicio ? S.ultimaVoz : null;
                }
                reproducir(p.inlineData.data);
                S.ultimaActividad = performance.now();
            });
            if (sc.outputTranscription && sc.outputTranscription.text) {
                S.turno.ia += sc.outputTranscription.text;
                op.alSubtitulo('asistente', S.turno.ia);
            }
            // Tras una herramienta llega un turnComplete sin audio: el turno sigue.
            if (sc.turnComplete && (S.turno.audioS > 0 || S.turno.ia)) cerrarTurno();
        }

        function alSesionLista() {
            S.listo = true;
            S.detalle = '';
            log('Sesión lista con ' + S.modelo);
            op.alConectado();
            vigilarSaludo();
        }

        /* Si el saludo no suena en ESPERA_SALUDO_MS y el cliente no habló (su voz
           lo habría interrumpido a propósito), se reenvía una vez. */
        function vigilarSaludo() {
            if (S.turno.entrada !== 'saludo' || !S.saludo || S.saludoReenviado) return;
            var turno = S.turno;
            setTimeout(function () {
                // Solo si Google no mandó NADA desde el saludo (una respuesta lenta
                // no es un saludo perdido: reenviarlo lo duplicaba).
                if (!S || !S.activa || S.turno !== turno || turno.tPrimerAudio || S.clienteHablo ||
                    S.ultimoContenido > turno.tEnvio) return;
                S.saludoReenviado = true;
                log('El saludo no llegó en ' + ESPERA_SALUDO_MS + ' ms: se reenvía');
                op.alError('Saludo sin respuesta en ' + ESPERA_SALUDO_MS + ' ms · ' + navigator.userAgent);
                enviar({realtimeInput: {text: S.saludo}});
            }, ESPERA_SALUDO_MS);
        }

        /* El saludo viaja pegado al setup: Google lo encola y responde apenas la
           sesión está lista, sin esperar el micrófono ni la confirmación. */
        function saludar() {
            if (op.saludar === false || !S.saludo) { S.turno.pendiente = false; return; }
            S.turno.entrada = 'saludo';
            S.turno.tEnvio = performance.now();
            S.turno.pendiente = true;
            enviar({realtimeInput: {text: S.saludo}});
        }

        function atenderHerramientas(llamadas) {
            S.turno.pendiente = true;
            var respuestas = [];
            var cadena = Promise.resolve();
            llamadas.forEach(function (fc) {
                cadena = cadena.then(function () {
                    var t0 = performance.now();
                    S.detalle = (op.detallesHerramienta || {})[fc.name] || DETALLE_HERRAMIENTA[fc.name] ||
                        op.detalleGenerico || 'Revisando tu plan…';
                    S.herramienta = fc.name;
                    log('Herramienta ' + fc.name + ' ' + JSON.stringify(fc.args || {}));
                    return Promise.resolve(op.ejecutarTool(fc.name, fc.args || {})).then(function (r) {
                        S.turno.herramientas.push({n: fc.name, args: fc.args || {}, ms: Math.round(performance.now() - t0)});
                        if (r.tarjeta) op.alTarjeta(r.tarjeta);
                        respuestas.push({id: fc.id, name: fc.name, response: {result: r.texto || ''}});
                    }).catch(function (e) {
                        respuestas.push({id: fc.id, name: fc.name, response: {result: 'Error al consultar: ' + e.message}});
                    });
                });
            });
            cadena.then(function () {
                S.detalle = '';
                S.herramienta = '';
                enviar({toolResponse: {functionResponses: respuestas}});
            });
        }

        /* ── Estado visual (se calcula en cada cuadro) ────────────────── */
        function calcularEstado() {
            if (!S || !S.activa) return {estado: 'apagado'};
            var ahora = performance.now();
            if (hablando()) return {estado: 'hablando', nivel: nivelSalida()};
            if (!S.listo) return {estado: 'procesando', detalle: S.detalle || 'Conectando…'};
            var desdeVoz = ahora - S.ultimaVoz;
            if (!S.mudo && desdeVoz < PAUSA_MINIMA_MS) {
                return {estado: 'escuchando', nivel: Math.min(1, S.nivelMic * 8)};
            }
            // Detección de fin de habla: la pausa se va llenando hasta el silencio
            // configurado (el mismo que usa Google para cerrar el turno).
            if (S.clienteHablo && !S.mudo) {
                var silencio = S.ajustes.silencio_ms;
                if (desdeVoz < silencio) {
                    return {estado: 'cerrando', cierre: (desdeVoz - PAUSA_MINIMA_MS) / (silencio - PAUSA_MINIMA_MS)};
                }
                S.clienteHablo = false;
                S.entendidoHasta = ahora + ENTENDIDO_MS;
                S.esperaLocalHasta = ahora + ESPERA_LOCAL_MS;
                log('Fin de habla detectado');
            }
            if (ahora < S.entendidoHasta) return {estado: 'entendido'};
            if (S.turno.pendiente || ahora < S.esperaLocalHasta) {
                return {estado: 'procesando', detalle: S.detalle, herramienta: S.herramienta};
            }
            return {estado: 'reposo'};
        }

        function cuadro() {
            if (!S) return;
            var info = calcularEstado();
            op.alEstado(info.estado, info);
            if (S.activa) {
                var ahora = performance.now();
                if (S.ajustes.corte_local && info.estado === 'hablando' && S.vozDesde &&
                    ahora - S.vozDesde > VOZ_MINIMA_MS && S.nivelMic > S.ajustes.umbral_mic * FACTOR_UMBRAL_HABLANDO) {
                    cortarAudio();
                    S.turno.interrumpido = true;
                    log('Corte local: el cliente habló encima');
                }
                // Sin límite de duración: solo cuelga si nadie habla en N minutos.
                if (info.estado === 'reposo' && ahora - S.ultimaActividad > S.ajustes.inactividad_min * 60000) {
                    terminar('La llamada se cerró porque no hubo actividad. Toca Hablar para seguir.');
                }
                requestAnimationFrame(cuadro);
            }
        }

        /* ── API pública ──────────────────────────────────────────────── */
        function iniciar() {
            if (S && S.activa) return Promise.resolve();
            S = {
                activa: true, listo: false, mudo: false, pausado: false, ws: null, modelo: '', saludo: '',
                inicio: performance.now(), turno: nuevoTurno(), ultimaVoz: 0, ultimaActividad: performance.now(),
                vozDesde: 0, nivelMic: 0, clienteHablo: false, entendidoHasta: 0, esperaLocalHasta: 0,
                compuertaHasta: 0, previos: [], ultimoContenido: 0, handle: '', reconexiones: 0, reconectarAlTerminarTurno: false,
                detalle: '', herramienta: '', micStream: null, ctxEntrada: null, ctxSalida: null, ganancia: null,
                analizador: null, cabeza: 0, fuentes: [],
                ajustes: {silencio_ms: 700, umbral_mic: 0.02, corte_local: false, inactividad_min: 3}
            };
            S.turno.pendiente = true;
            S.detalle = 'Conectando…';
            requestAnimationFrame(cuadro);
            // Todo en el mismo toque: el navegador exige un gesto del usuario para
            // el audio, y así el permiso del micrófono no retrasa el saludo.
            prepararSalida();
            abrirMicrofono().then(function () {
                log('Micrófono abierto');
            }).catch(function (e) {
                if (!S.activa) return;
                log('Micrófono: ' + e.message);
                S.mudo = true;
                op.alAviso('No pude usar tu micrófono. Puedes escribirme con el teclado.');
            });
            return conectar(1);
        }

        /* Pide la sesión y abre el WebSocket. Si Google no confirma la sesión en
           ESPERA_CONEXION_MS, reintenta una vez con un token nuevo; si vuelve a
           fallar, avisa al cliente y reporta el error al servidor. */
        function conectar(intento) {
            var reanudando = !!S.handle;
            return Promise.resolve(op.pedirSesion(S.handle || '')).then(function (d) {
                if (!S || !S.activa) return;
                if (d.error) throw new Error(d.message || 'No se pudo abrir la llamada.');
                S.modelo = d.modelo;
                S.saludo = d.saludo;   // vacío al reanudar: no se vuelve a saludar
                Object.keys(d.ajustes || {}).forEach(function (k) { S.ajustes[k] = d.ajustes[k]; });
                if (!reanudando) op.alSugerencias(d.sugerencias || []);
                log('Token emitido · prompt ' + d.chars_prompt + ' caracteres · intento ' + intento);
                abrirSocket(d.ws_url, intento);
            }).catch(function (e) {
                terminar(e.message);
                throw e;
            });
        }

        function abrirSocket(url, intento) {
            var t0 = performance.now();
            var ws = new WebSocket(url);
            S.ws = ws;
            S.sesionConfirmada = false;
            var vigilante = setTimeout(function () {
                if (!S || !S.activa || S.ws !== ws || S.sesionConfirmada) return;
                var detalle = 'Google no confirmó la sesión en ' + ESPERA_CONEXION_MS + ' ms (intento ' + intento +
                    ', estado del socket ' + ws.readyState + ')';
                log(detalle);
                ws.onclose = null;
                try { ws.close(); } catch (e) { /* ya cerrado */ }
                if (intento < 2) {
                    S.detalle = 'Reconectando…';
                    conectar(intento + 1).catch(function () { /* terminar ya avisó */ });
                } else {
                    op.alError(detalle + ' · ' + navigator.userAgent);
                    terminar('No pude conectar con el servicio de voz. Si tu navegador tiene un bloqueador ' +
                             'o una VPN activa, desactívalo para esta página, o sigue por el chat.');
                }
            }, ESPERA_CONEXION_MS);
            S.listo = false;
            ws.onopen = function () {
                log('Conectado en ' + Math.round(performance.now() - t0) + ' ms');
                enviar({setup: {model: 'models/' + S.modelo}});
                saludar();
            };
            ws.onmessage = function (ev) {
                var leer = typeof ev.data === 'string' ? Promise.resolve(ev.data) : ev.data.text();
                leer.then(function (txt) {
                    if (!S || S.ws !== ws) return;
                    var m = JSON.parse(txt);
                    if (m.setupComplete) { S.sesionConfirmada = true; S.reconexiones = 0; clearTimeout(vigilante); }
                    alMensaje(m);
                }).catch(function (e) { log('Mensaje ilegible: ' + e.message); });
            };
            ws.onclose = function (ev) {
                clearTimeout(vigilante);
                log('Google cerró la sesión (' + ev.code + (ev.reason ? ': ' + ev.reason : '') + ')');
                // Nosotros solo cerramos desde terminar() o reconectar(), que antes
                // desactivan este aviso: cualquier otro cierre es un corte.
                if (S && S.activa && S.ws === ws) {
                    if (ev.code !== 1000) op.alError('Cierre ' + ev.code + ' ' + (ev.reason || '') + ' · ' + navigator.userAgent);
                    reconectar('corte ' + ev.code);
                }
            };
        }

        /* Conexión estable: con el identificador de reanudación que manda Google
           se abre un socket nuevo que retoma la MISMA sesión (lo conversado se
           conserva). Hasta MAX_RECONEXIONES seguidas; después se avisa. */
        function reconectar(motivo) {
            if (!S || !S.activa) return;
            if (!S.handle || S.reconexiones >= MAX_RECONEXIONES) {
                terminar('Se cortó la conexión de voz. Puedes volver a intentarlo o seguir por el chat.');
                return;
            }
            S.reconexiones += 1;
            S.reconectarAlTerminarTurno = false;
            log('Reconectando (' + motivo + '), intento ' + S.reconexiones);
            if (S.turno.humano || S.turno.ia) cerrarTurno();
            cortarAudio();
            if (S.ws) { S.ws.onclose = null; try { S.ws.close(); } catch (e) { /* cerrado */ } }
            S.listo = false;
            S.detalle = 'Reconectando…';
            conectar(1).catch(function () { /* terminar ya avisó */ });
        }

        /* Google avisa (goAway) antes de cerrar una sesión larga: se reconecta
           apenas termine el turno en curso, o ya si no hay nada en curso. */
        function alAvisoDeCierre(tiempo) {
            log('Google cerrará la sesión en ' + (tiempo || '?'));
            if (hablando() || S.turno.pendiente) {
                S.reconectarAlTerminarTurno = true;
                var ms = Math.max(500, (parseFloat(tiempo) || 5) * 1000 - 1000);
                setTimeout(function () { if (S && S.reconectarAlTerminarTurno) reconectar('aviso de Google'); }, ms);
            } else {
                reconectar('aviso de Google');
            }
        }

        function terminar(motivo) {
            if (!S || !S.activa) return;
            S.activa = false;
            if (S.turno.humano || S.turno.ia) cerrarTurno();
            if (S.ws) { try { S.ws.close(1000); } catch (e) { /* ya cerrado */ } }
            cortarAudio();
            cerrarMicrofono();
            if (S.ctxSalida) S.ctxSalida.close().catch(function () {});
            op.alEstado('apagado', {});
            log('Llamada terminada');
            op.alFin(motivo || '');
        }

        function enviarTexto(texto) {
            if (!S || !S.activa || !S.listo || !texto) return false;
            if (S.turno.humano || S.turno.ia) cerrarTurno();
            S.turno.humano = texto;
            S.turno.entrada = 'texto';
            S.turno.tEnvio = performance.now();
            S.turno.pendiente = true;
            S.ultimaActividad = performance.now();
            enviar({realtimeInput: {text: texto}});
            return true;
        }

        function silenciar(si) {
            if (!S) return;
            S.mudo = !!si;
            if (S.mudo) { S.nivelMic = 0; S.clienteHablo = false; enviar({realtimeInput: {audioStreamEnd: true}}); }
        }

        function pausar(si) {
            if (!S || !S.ctxSalida) return;
            S.pausado = !!si;
            (S.pausado ? S.ctxSalida.suspend() : S.ctxSalida.resume()).catch(function () {});
        }

        function nivelMicrofono() { return S ? S.nivelMic : 0; }
        function activa() { return !!(S && S.activa); }

        return {iniciar: iniciar, terminar: terminar, enviarTexto: enviarTexto, silenciar: silenciar,
                pausar: pausar, nivelMicrofono: nivelMicrofono, activa: activa};
    };
})();
