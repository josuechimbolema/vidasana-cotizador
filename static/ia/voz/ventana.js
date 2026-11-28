/* Ventana de llamada de Vida Sana Live: asistente animada, subtítulos,
   sugerencias de qué preguntar, tarjetas con datos y controles.
   La usan el laboratorio y el chat público; el motor lo decide quien la crea.

   var ventana = VidaSanaVentana(contenedor, {
       nombreBot: 'Asistente', estiloAvatar: 'asistente' | 'esfera', rotulo: 'VIDA SANA · EN VIVO',
       crearMotor: function (callbacks) { return VidaSanaMotor(Object.assign({...}, callbacks)); },
       alTurno(turno), alLog(texto), alIniciar(), alFin(motivo)      // opcionales
   }); */
(function () {
    'use strict';

    function el(tag, clase, texto) {
        var n = document.createElement(tag);
        if (clase) n.className = clase;
        if (texto !== undefined && texto !== null) n.textContent = texto;
        return n;
    }

    function dinero(v) {
        var n = Number(v || 0);
        try { return n.toLocaleString('es-EC', {style: 'currency', currency: 'USD'}); }
        catch (e) { return '$' + n.toFixed(2); }
    }

    /* Botón de dos estados: clase visual y aria-pressed juntos (el lector de pantalla
       dice si está activo). */
    function marcar(b, si) {
        b.classList.toggle('vsv-activo', !!si);
        b.setAttribute('aria-pressed', si ? 'true' : 'false');
    }

    function boton(clase, icono, titulo) {
        var b = el('button', 'vsv-ctl ' + clase);
        b.type = 'button';
        b.title = titulo;
        b.setAttribute('aria-label', titulo);
        b.innerHTML = icono;
        return b;
    }

    /* ── Tarjetas con los datos que devolvió una herramienta ─────────── */
    function dato(valor, etiqueta, destacado, monto) {
        var d = el('div', 'vsv-dato' + (destacado ? ' vsv-dato-destacado' : ''));
        var b = d.appendChild(el('b', '', valor));
        if (monto) contar(b, monto);
        d.appendChild(el('span', '', etiqueta));
        return d;
    }

    /* El monto sube contando hasta la cifra real (parte de la detección de dinero). */
    function contar(nodo, valor) {
        var inicio = performance.now(), duracion = 900;
        nodo.classList.add('vsv-contando');
        (function paso() {
            var t = Math.min(1, (performance.now() - inicio) / duracion);
            nodo.textContent = dinero(valor * (1 - Math.pow(1 - t, 3)));
            if (t < 1) requestAnimationFrame(paso); else nodo.classList.remove('vsv-contando');
        })();
    }

    function crearTarjeta(t) {
        var c = el('div', 'vsv-tarjeta');
        if (t.tipo === 'plan') {
            c.appendChild(el('div', 'vsv-t-titulo', t.plan));
            c.appendChild(el('div', 'vsv-t-sub', t.aseguradora + ' · ' + t.miembro));
            var datos = el('div', 'vsv-datos');
            datos.appendChild(dato(dinero(t.prima_mensual), 'al mes', false, t.prima_mensual));
            datos.appendChild(dato(t.deducible ? dinero(t.deducible) : 'Sin deducible',
                t.deducible ? 'deducible al año' : 'desde el primer día', true, t.deducible));
            datos.appendChild(dato(t.suma_asegurada ? dinero(t.suma_asegurada) : '—', 'cobertura anual'));
            c.appendChild(datos);
            if (t.dental) c.appendChild(el('div', 'vsv-t-sub', 'Dental: ' + t.dental));
            if ((t.coberturas || []).length) {
                var mas = el('details', 'vsv-t-mas');
                mas.appendChild(el('summary', '', 'Ver coberturas'));
                t.coberturas.forEach(function (cat) {
                    mas.appendChild(el('div', 'vsv-t-cat', cat.categoria));
                    var ul = el('ul', 'vsv-t-lista');
                    cat.items.forEach(function (i) { ul.appendChild(el('li', '', i)); });
                    mas.appendChild(ul);
                });
                c.appendChild(mas);
            }
        } else if (t.tipo === 'resumen') {
            c.appendChild(el('div', 'vsv-t-titulo', 'Tus planes'));
            t.planes.forEach(function (p) {
                var f = el('div', 'vsv-t-fila');
                f.appendChild(el('span', '', p.plan + ' · ' + p.aseguradora));
                f.appendChild(el('b', '', dinero(p.prima_mensual) + '/mes'));
                c.appendChild(f);
            });
        } else if (t.tipo === 'conocimiento') {
            c.appendChild(el('div', 'vsv-t-titulo', t.tema ? 'Sobre ' + t.tema : 'Lo que encontré'));
            if (t.aseguradora) c.appendChild(el('div', 'vsv-t-sub', t.aseguradora));
            var vacia = true;
            (t.prestadores || []).forEach(function (p) {
                vacia = false;
                var f = el('div', 'vsv-prestador');
                var cab = f.appendChild(el('div', 'vsv-prestador-cab'));
                cab.appendChild(el('b', '', p.nombre));
                cab.appendChild(el('span', 'vsv-insignia', p.atencion));
                var datos = [p.ciudad, p.telefono].filter(Boolean).join(' · ');
                if (datos) f.appendChild(el('div', 'vsv-prestador-dato', datos));
                if (p.direccion) f.appendChild(el('div', 'vsv-t-sub', p.direccion));
                c.appendChild(f);
            });
            if (t.mas_prestadores) c.appendChild(el('div', 'vsv-t-sub', 'y ' + t.mas_prestadores + ' prestadores más en la red.'));
            if ((t.farmacias || []).length) {
                vacia = false;
                var chips = el('div', 'vsv-farmacias');
                t.farmacias.forEach(function (f) { chips.appendChild(el('span', 'vsv-insignia', f.nombre + ' · ' + f.alcance.toLowerCase())); });
                c.appendChild(chips);
            }
            (t.preguntas || []).forEach(function (q) {
                vacia = false;
                var f = el('div', 'vsv-faq');
                f.appendChild(el('b', '', q.pregunta));
                f.appendChild(el('div', '', q.respuesta));
                c.appendChild(f);
            });
            (t.notas || []).forEach(function (n) { vacia = false; c.appendChild(el('div', 'vsv-nota', n)); });
            if (vacia) c.appendChild(el('div', 'vsv-t-sub', 'No encontré información cargada sobre este tema.'));
        } else if (t.tipo === 'contacto') {
            c.appendChild(el('div', 'vsv-t-titulo', 'Tu asesor en ' + t.empresa));
            [t.asesor, t.telefono, t.correo].forEach(function (v) { if (v) c.appendChild(el('div', 'vsv-t-contacto', v)); });
            if (!t.asesor && !t.telefono && !t.correo) {
                c.appendChild(el('div', 'vsv-t-sub', 'Un asesor te contactará a los datos que registraste.'));
            }
        } else {
            return null;
        }
        // Precio y coberturas del mismo plan comparten tarjeta: la nueva reemplaza.
        c.dataset.clave = t.tipo + ':' + (t.plan || t.tema || '');
        return c;
    }

    window.VidaSanaVentana = function (contenedor, op) {
        op = op || {};
        var nada = function () {};
        contenedor.classList.add('vsv');
        contenedor.innerHTML = '';

        var top = el('div', 'vsv-top');
        var enVivo = el('span', 'vsv-en-vivo');
        enVivo.appendChild(el('span', 'vsv-punto'));
        var rotulo = enVivo.appendChild(el('span', '', op.rotulo || 'EN VIVO'));
        var crono = el('span', 'vsv-crono', '00:00');
        top.appendChild(enVivo);
        top.appendChild(crono);

        var zonaAvatar = el('div', 'vsv-avatar');
        var avatar = window.VidaSanaAvatar(zonaAvatar, {estilo: op.estiloAvatar});

        var subs = el('div', 'vsv-subs');
        var burbujaBot = el('div', 'vsv-burbuja vsv-burbuja-bot');
        burbujaBot.appendChild(el('b', '', op.nombreBot || 'Asistente'));
        var textoBot = burbujaBot.appendChild(el('span'));
        // Mientras prepara la respuesta (pensando, transcribiendo): puntos animados y qué está haciendo.
        var cargando = burbujaBot.appendChild(el('div', 'vsv-cargando'));
        cargando.innerHTML = '<i></i><i></i><i></i>';
        var textoCargando = cargando.appendChild(el('span'));
        cargando.hidden = true;
        var burbujaCliente = el('div', 'vsv-burbuja vsv-burbuja-cliente');
        burbujaCliente.appendChild(el('b', '', 'Tú'));
        var textoCliente = burbujaCliente.appendChild(el('span'));
        // Qué pasa con lo que dijiste: enviando (espera el silencio), transcribiendo (Whisper) o entendido.
        var marcaCliente = burbujaCliente.appendChild(el('div', 'vsv-marca'));
        marcaCliente.hidden = true;
        burbujaBot.hidden = burbujaCliente.hidden = true;
        // En orden de conversación: lo que dijiste arriba, la respuesta debajo.
        subs.appendChild(burbujaCliente);
        subs.appendChild(burbujaBot);

        var sugerencias = el('div', 'vsv-sugerencias');
        sugerencias.appendChild(el('div', 'vsv-sug-titulo', 'Puedes preguntarme'));
        var chips = sugerencias.appendChild(el('div', 'vsv-chips'));
        sugerencias.hidden = true;

        var alerta = el('div', 'vsv-alerta');
        alerta.setAttribute('role', 'alert');
        alerta.hidden = true;

        var tarjetas = el('div', 'vsv-tarjetas');

        var formTexto = el('form', 'vsv-texto');
        var input = formTexto.appendChild(el('input'));
        input.type = 'text';
        input.maxLength = 500;
        input.placeholder = 'Escribe tu pregunta';
        input.setAttribute('aria-label', 'Escribe tu pregunta');
        var enviarBtn = formTexto.appendChild(el('button', 'btn btn-success btn-sm', 'Enviar'));
        enviarBtn.type = 'submit';
        formTexto.hidden = true;

        var controles = el('div', 'vsv-controles');
        var btnHablar = el('button', 'vsv-hablar');
        btnHablar.type = 'button';
        btnHablar.innerHTML = '<i class="fas fa-microphone"></i><span>Hablar</span>';
        var btnPausa = boton('', '<i class="fas fa-pause"></i>', 'Pausar la voz del asistente');
        var btnMic = boton('', '<i class="fas fa-microphone"></i>', 'Silenciar mi micrófono');
        var btnTexto = boton('vsv-ctl-texto', '<i class="fas fa-keyboard"></i>', 'Escribir en vez de hablar');
        var btnEnviar = el('button', 'vsv-enviar');
        btnEnviar.type = 'button';
        btnEnviar.title = 'Enviar ya lo que dije, sin esperar';
        btnEnviar.setAttribute('aria-label', btnEnviar.title);
        btnEnviar.innerHTML = '<i class="fas fa-paper-plane"></i><span>Enviar</span>';
        var btnColgar = boton('vsv-ctl-colgar', '<i class="fas fa-phone-slash"></i>', 'Terminar la llamada');
        [btnPausa, btnMic, btnTexto].forEach(function (b) { marcar(b, false); });
        [btnHablar, btnPausa, btnMic, btnTexto, btnEnviar, btnColgar].forEach(function (b) { controles.appendChild(b); });

        var aviso = el('div', 'vsv-aviso', 'Asistente con inteligencia artificial. Verifica condiciones con tu asesor.');

        var cuerpo = el('div', 'vsv-cuerpo');
        [subs, alerta, sugerencias, tarjetas, formTexto].forEach(function (n) { cuerpo.appendChild(n); });
        [top, zonaAvatar, cuerpo, controles, aviso].forEach(function (n) { contenedor.appendChild(n); });

        var motor = null;
        var conectado = false;
        var inicio = 0;
        var pausado = false;
        var mudo = false;
        var yaPregunto = false;

        function modoLlamada(si) {
            contenedor.classList.toggle('vsv-en-llamada', si);
            btnHablar.hidden = si;
            [btnPausa, btnMic, btnTexto, btnColgar].forEach(function (b) { b.hidden = !si; });
            // "Enviar" solo existe en el motor del chatbot (Live decide solo cuándo terminaste).
            btnEnviar.hidden = !(si && motor && motor.enviarAhora);
            if (!si) {
                habilitarConversacion(false);
                formTexto.hidden = true;
                pausado = mudo = false;
                marcar(btnPausa, false);
                marcar(btnMic, false);
                btnPausa.innerHTML = '<i class="fas fa-pause"></i>';
                btnMic.innerHTML = '<i class="fas fa-microphone"></i>';
            }
        }

        function habilitarConversacion(si) {
            conectado = si;
            [btnPausa, btnMic, btnTexto, btnEnviar].forEach(function (b) { b.disabled = !si; });
            chips.classList.toggle('vsv-chips-espera', !si);
            Array.prototype.forEach.call(chips.children, function (c) { c.disabled = !si; });
            input.disabled = enviarBtn.disabled = !si;
        }

        function mostrarSugerencias(lista) {
            chips.innerHTML = '';
            lista.forEach(function (texto) {
                var c = el('button', 'vsv-chip', texto);
                c.type = 'button';
                c.addEventListener('click', function () { preguntar(texto); });
                c.disabled = !conectado;
                chips.appendChild(c);
            });
            sugerencias.hidden = !lista.length || yaPregunto;
        }

        function preguntar(texto) {
            if (!conectado || !motor || !motor.activa()) return false;
            if (pausado) btnPausa.click();   // si estaba en pausa, que se escuche la respuesta
            if (motor.enviarTexto(texto) === false) return false;
            yaPregunto = true;
            sugerencias.hidden = true;
            burbujaCliente.hidden = false;
            textoCliente.textContent = texto;
            return true;
        }

        /* Pregunta antes de llamar (p. ej. continuar o empezar de cero). Cada
           opción es {texto, principal, accion}; el toque en la opción es el gesto
           que habilita el audio, así que accion puede iniciar la llamada. */
        var eleccion = null;
        function elegir(titulo, texto, opciones) {
            if (eleccion) eleccion.remove();
            eleccion = el('div', 'vsv-eleccion');
            eleccion.appendChild(el('div', 'vsv-t-titulo', titulo));
            eleccion.appendChild(el('div', 'vsv-t-sub', texto));
            var botones = eleccion.appendChild(el('div', 'vsv-eleccion-botones'));
            opciones.forEach(function (o) {
                var b = el('button', 'btn btn-sm ' + (o.principal ? 'btn-success' : 'btn-light'), o.texto);
                b.type = 'button';
                b.addEventListener('click', function () {
                    eleccion.remove();
                    eleccion = null;
                    btnHablar.hidden = false;
                    o.accion();
                });
                botones.appendChild(b);
            });
            btnHablar.hidden = true;
            cuerpo.insertBefore(eleccion, cuerpo.firstChild);
        }

        var ultimoEstado = '';

        /* Marca bajo tu frase. "entendido" se queda mientras el asistente piensa. */
        function marcarCliente(tipo, texto) {
            if (!tipo) { marcaCliente.hidden = true; marcaCliente.className = 'vsv-marca'; return; }
            if (burbujaCliente.hidden) return;
            marcaCliente.className = 'vsv-marca vsv-marca-' + tipo;
            marcaCliente.innerHTML = tipo === 'entendido' ? '<i class="fas fa-check"></i>' :
                (tipo === 'transcribiendo' ? '<i></i><i></i><i></i>' : '<b></b>');
            marcaCliente.appendChild(el('span', '', texto));
            marcaCliente.hidden = false;
        }

        function mostrarCarga(detalle) {
            cargando.hidden = !detalle;
            if (!detalle) {
                if (!textoBot.textContent) burbujaBot.hidden = true;
                return;
            }
            textoCargando.textContent = detalle;
            burbujaBot.hidden = false;
            // Mientras carga, el texto de la respuesta anterior no se muestra.
            if (textoCliente.dataset.cerrada !== '1') textoBot.textContent = '';
        }

        function reloj() {
            if (!motor || !motor.activa()) { crono.textContent = '00:00'; return; }
            var s = Math.floor((performance.now() - inicio) / 1000);
            crono.textContent = String(Math.floor(s / 60)).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0');
            setTimeout(reloj, 500);
        }

        var callbacks = {
            alEstado: function (estado, info) {
                avatar.pintar(estado, info);
                // Se llama en cada cuadro: lo demás solo cuando cambia el estado.
                var clave = estado + '|' + ((info && info.detalle) || '') + '|' + conectado + '|' + mudo;
                if (clave === ultimoEstado) return;
                ultimoEstado = clave;
                contenedor.dataset.estado = estado;
                var detalle = (info && info.detalle) || '';
                var transcribe = estado === 'procesando' && /^(Transcrib|Preparando el reconocimiento|Entendiendo)/.test(detalle);
                if (transcribe) marcarCliente('transcribiendo', detalle);
                else if (estado === 'cerrando') marcarCliente('cerrando', 'Enviando…');
                else if (estado === 'entendido') marcarCliente('entendido', 'Entendido');
                else if (estado !== 'procesando') marcarCliente('');
                mostrarCarga(estado === 'entendido' || (estado === 'procesando' && !transcribe && conectado)
                    ? (estado === 'entendido' ? 'Pensando…' : detalle || 'Pensando…') : '');
                // Mientras habla el asistente el micrófono queda "en espera": te escucha de nuevo al
                // terminar, o antes si le hablas encima (la voz, no el ruido, lo interrumpe).
                btnMic.classList.toggle('vsv-mic-espera', estado === 'hablando' && !mudo);
                if (!mudo) btnMic.title = estado === 'hablando'
                    ? 'Te escucho cuando termine (o háblale encima para interrumpir)' : 'Silenciar mi micrófono';
                // Se resalta mientras hay algo tuyo por enviar.
                btnEnviar.classList.toggle('vsv-enviar-listo', estado === 'escuchando' || estado === 'cerrando');
            },
            alSubtitulo: function (quien, texto) {
                if (quien === 'cliente') {
                    if (!texto) return;
                    if (!yaPregunto) { yaPregunto = true; sugerencias.hidden = true; }
                    // Una pregunta nueva: la respuesta anterior se retira para no quedar encima de ella.
                    if (!burbujaCliente.hidden && textoCliente.dataset.cerrada === '1' || burbujaCliente.hidden) {
                        burbujaBot.hidden = true;
                        textoBot.textContent = '';
                    }
                    textoCliente.dataset.cerrada = '';
                    burbujaCliente.hidden = false;
                    textoCliente.textContent = texto;
                    if (!/^(vsv-marca-entendido)$/.test(marcaCliente.className.split(' ').pop())) return;
                    marcarCliente('');
                } else {
                    textoCliente.dataset.cerrada = '1';
                    if (texto) mostrarCarga('');
                    // Detección de dinero también cuando lo dice sin tarjeta nueva.
                    if (/d[oó]lar/i.test(texto) && !/d[oó]lar/i.test(textoBot.textContent)) avatar.efectoDinero();
                    burbujaBot.hidden = false;
                    textoBot.textContent = texto;
                    textoBot.scrollTop = textoBot.scrollHeight;
                }
            },
            alTarjeta: function (t) {
                var c = crearTarjeta(t);
                if (!c) return;
                if (t.tipo === 'plan' || t.tipo === 'resumen') avatar.efectoDinero();
                Array.prototype.forEach.call(tarjetas.children, function (vieja) {
                    if (vieja.dataset.clave === c.dataset.clave) vieja.remove();
                });
                tarjetas.insertBefore(c, tarjetas.firstChild);
                while (tarjetas.children.length > 2) tarjetas.lastChild.remove();
            },
            alSugerencias: mostrarSugerencias,
            alConectado: function () {
                habilitarConversacion(true);
                if (textoBot.textContent === 'Conectando…') textoBot.textContent = 'Te escucho…';
            },
            alAviso: function (texto) {
                alerta.textContent = texto;
                // Sin texto es "ya pasó" (la herramienta terminó): se oculta.
                alerta.hidden = !texto;
                if (!texto) return;
                formTexto.hidden = false;
                marcar(btnTexto, true);
            },
            alTurno: function (t) { (op.alTurno || nada)(t); },
            alLog: function (t) { (op.alLog || nada)(t); },
            alFin: function (motivo) {
                modoLlamada(false);
                if (motivo) { burbujaBot.hidden = false; textoBot.textContent = motivo; }
                (op.alFin || nada)(motivo);
            }
        };

        function iniciar() {
            if (motor && motor.activa()) return;
            yaPregunto = false;
            habilitarConversacion(false);
            alerta.hidden = true;
            tarjetas.innerHTML = '';
            burbujaCliente.hidden = true;
            burbujaBot.hidden = false;
            textoBot.textContent = 'Conectando…';
            modoLlamada(true);
            motor = op.crearMotor(callbacks);
            btnEnviar.hidden = !motor.enviarAhora;
            inicio = performance.now();
            (op.alIniciar || nada)();
            motor.iniciar().catch(function () { /* alFin ya mostró el motivo */ });
            reloj();
        }

        function terminar() { if (motor) motor.terminar(); }

        btnHablar.addEventListener('click', iniciar);
        btnEnviar.addEventListener('click', function () {
            if (!conectado || !motor || !motor.enviarAhora) return;
            if (!motor.enviarAhora()) {
                alerta.textContent = 'Todavía no te escuché. Habla o escribe tu pregunta.';
                alerta.hidden = false;
                setTimeout(function () { alerta.hidden = true; }, 3000);
            }
        });
        btnColgar.addEventListener('click', terminar);
        btnPausa.addEventListener('click', function () {
            if (!conectado) return;
            pausado = !pausado;
            motor.pausar(pausado);
            marcar(btnPausa, pausado);
            btnPausa.innerHTML = pausado ? '<i class="fas fa-play"></i>' : '<i class="fas fa-pause"></i>';
        });
        btnMic.addEventListener('click', function () {
            if (!conectado) return;
            mudo = !mudo;
            motor.silenciar(mudo);
            marcar(btnMic, mudo);
            btnMic.innerHTML = mudo ? '<i class="fas fa-microphone-slash"></i>' : '<i class="fas fa-microphone"></i>';
            btnMic.title = mudo ? 'Activar mi micrófono' : 'Silenciar mi micrófono';
        });
        btnTexto.addEventListener('click', function () {
            formTexto.hidden = !formTexto.hidden;
            marcar(btnTexto, !formTexto.hidden);
            if (!formTexto.hidden) input.focus();
        });
        formTexto.addEventListener('submit', function (e) {
            e.preventDefault();
            var texto = input.value.trim();
            if (!texto) return;
            input.value = '';
            preguntar(texto);
        });

        modoLlamada(false);
        return {
            iniciar: iniciar,
            terminar: terminar,
            activa: function () { return !!(motor && motor.activa()); },
            silenciar: function () { btnMic.click(); },
            cambiarEstilo: function (estilo) { avatar.cambiarEstilo(estilo); },
            cambiarRotulo: function (texto) { rotulo.textContent = texto || 'EN VIVO'; },
            preguntar: preguntar,
            elegir: elegir,
            nivelMicrofono: function () { return motor ? motor.nivelMicrofono() : 0; }
        };
    };
})();
