/* Versiones de un agente de IA en su laboratorio (interfaz común).
   - Barra [data-versiones]: versión activa, cambios sin publicar, Publicar
     (con nota), Descartar borrador, Historial con "Activar".
   - Formularios [data-version-seccion]: guardan una sección en el borrador.
   Todo va por POST a la URL del laboratorio con action=version_*.
   Expone window.IAVersiones.refrescar() para que otros scripts actualicen el
   chip tras guardar, y emite el evento 'ia-versiones:cambio' en document. */
(function () {
    'use strict';

    var barra = document.querySelector('[data-versiones]');
    var formsSeccion = document.querySelectorAll('form[data-version-seccion]');
    if (!barra && !formsSeccion.length) return;

    function csrf() {
        var i = document.querySelector('input[name=csrfmiddlewaretoken]');
        if (i && i.value) return i.value;
        var m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
        return m ? decodeURIComponent(m[1]) : '';
    }

    function urlDe(nodo) {
        return (nodo && nodo.dataset.url) || (barra && barra.dataset.url) || window.location.pathname;
    }

    function post(url, datos) {
        var fd = new FormData();
        fd.append('csrfmiddlewaretoken', csrf());
        Object.keys(datos).forEach(function (k) { fd.append(k, datos[k]); });
        return fetch(url, {method: 'POST', body: fd, credentials: 'same-origin'})
            .then(function (r) {
                if (!r.ok) throw new Error('HTTP ' + r.status);
                return r.json();
            });
    }

    function el(tag, clase, texto) {
        var n = document.createElement(tag);
        if (clase) n.className = clase;
        if (texto !== undefined && texto !== null) n.textContent = texto;
        return n;
    }

    function avisar(nodo, texto, tipo) {
        if (!nodo) return;
        nodo.classList.remove('vsl-ver-ok', 'vsl-ver-mal');
        if (tipo) nodo.classList.add(tipo === 'ok' ? 'vsl-ver-ok' : 'vsl-ver-mal');
        nodo.textContent = texto || '';
    }

    function emitir(detalle) {
        var ev;
        try {
            ev = new CustomEvent('ia-versiones:cambio', {detail: detalle});
        } catch (e) {
            ev = document.createEvent('CustomEvent');
            ev.initCustomEvent('ia-versiones:cambio', false, false, detalle);
        }
        document.dispatchEvent(ev);
    }

    /* ── Barra de versiones ───────────────────────────────────────────── */
    var B = {};
    if (barra) {
        B = {
            activa: barra.querySelector('[data-ver-activa]'),
            chip: barra.querySelector('[data-ver-chip]'),
            chipTexto: barra.querySelector('[data-ver-cambios-texto]'),
            btnPublicar: barra.querySelector('[data-ver-abrir-publicar]'),
            btnDescartar: barra.querySelector('[data-ver-descartar]'),
            btnHistorial: barra.querySelector('[data-ver-abrir-historial]'),
            formPublicar: barra.querySelector('[data-ver-publicar]'),
            confirmar: barra.querySelector('[data-ver-confirmar]'),
            confirmarTexto: barra.querySelector('[data-ver-confirmar-texto]'),
            confirmarSi: barra.querySelector('[data-ver-confirmar-si]'),
            cajaCambios: barra.querySelector('[data-ver-lista-cambios]'),
            listaCambios: barra.querySelector('[data-ver-cambios]'),
            cajaHistorial: barra.querySelector('[data-ver-lista-historial]'),
            listaHistorial: barra.querySelector('[data-ver-historial]'),
            estado: barra.querySelector('[data-ver-estado]')
        };
    }

    // Abre una caja y cierra las demás; el botón que la abre refleja aria-expanded.
    var CAJAS = barra ? [
        [B.formPublicar, B.btnPublicar],
        [B.confirmar, null],
        [B.cajaCambios, B.chip],
        [B.cajaHistorial, B.btnHistorial]
    ] : [];
    var ultimoDisparador = null;

    function mostrarCaja(caja, abrir) {
        CAJAS.forEach(function (par) {
            var visible = par[0] === caja && abrir;
            if (par[0]) par[0].hidden = !visible;
            if (par[1]) par[1].setAttribute('aria-expanded', visible ? 'true' : 'false');
        });
    }

    function cerrarCajas(devolverFoco) {
        mostrarCaja(null, false);
        if (!devolverFoco) return;
        var destino = ultimoDisparador && ultimoDisparador.offsetParent ? ultimoDisparador : B.btnHistorial;
        if (destino && !destino.disabled) destino.focus();
    }

    function alternar(caja, boton) {
        var abrir = caja.hidden;
        ultimoDisparador = boton;
        mostrarCaja(caja, abrir);
        return abrir;
    }

    var accionPendiente = null;
    function pedirConfirmacion(texto, boton, fn) {
        ultimoDisparador = boton;
        accionPendiente = fn;
        B.confirmarTexto.textContent = texto;
        mostrarCaja(B.confirmar, true);
        B.confirmarSi.focus();
    }

    function plural(n) {
        return n + (n === 1 ? ' cambio sin publicar' : ' cambios sin publicar');
    }

    function pintarCambios(n, lista) {
        if (!barra) return;
        B.chip.hidden = !n;
        B.chipTexto.textContent = plural(n);
        B.btnPublicar.disabled = !n;
        B.btnDescartar.disabled = !n;
        if (!n) {
            if (!B.cajaCambios.hidden || !B.formPublicar.hidden) cerrarCajas(false);
        }
        if (!lista) return;
        B.listaCambios.textContent = '';
        if (!lista.length) {
            B.listaCambios.appendChild(el('li', 'vsl-ver-vacio', 'El borrador es igual a la versión activa.'));
            return;
        }
        lista.forEach(function (c) {
            var li = el('li', 'vsl-ver-cambio');
            var donde = el('span', 'vsl-ver-donde', (c.seccion_titulo || c.seccion) + (c.etiqueta ? ' · ' + c.etiqueta : ''));
            var dif = el('span', 'vsl-ver-dif');
            var antes = el('del', 'vsl-ver-antes', c.antes || '(vacío)');
            var ahora = el('ins', 'vsl-ver-ahora', c.ahora || '(vacío)');
            antes.title = c.antes || '';
            ahora.title = c.ahora || '';
            dif.appendChild(antes);
            dif.appendChild(el('span', 'vsl-ver-flecha', ' → '));
            dif.appendChild(ahora);
            li.appendChild(donde);
            li.appendChild(dif);
            B.listaCambios.appendChild(li);
        });
    }

    function pintarHistorial(lista) {
        if (!barra || !lista) return;
        B.listaHistorial.textContent = '';
        if (!lista.length) {
            B.listaHistorial.appendChild(el('li', 'vsl-ver-vacio', 'Todavía no hay versiones publicadas.'));
            return;
        }
        lista.forEach(function (v) {
            var li = el('li', 'vsl-ver-item' + (v.activa ? ' vsl-ver-item-activa' : ''));
            var info = el('div', 'vsl-ver-item-info');
            info.appendChild(el('b', '', 'v' + v.numero));
            if (v.activa) {
                info.appendChild(document.createTextNode(' '));
                info.appendChild(el('span', 'vsl-ver-etiqueta', 'Activa'));
            }
            info.appendChild(el('span', 'vsl-ver-meta', v.publicada_en + (v.por ? ' · ' + v.por : '')));
            if (v.nota) info.appendChild(el('span', 'vsl-ver-nota', v.nota));
            li.appendChild(info);
            if (!v.activa) {
                var b = el('button', 'btn btn-primary btn-sm', 'Activar');
                b.type = 'button';
                b.setAttribute('data-ver-activar', v.numero);
                li.appendChild(b);
            }
            B.listaHistorial.appendChild(li);
        });
    }

    function refrescar() {
        if (!barra) return Promise.resolve(null);
        return post(urlDe(barra), {action: 'version_estado'}).then(function (r) {
            if (r.error) {
                avisar(B.estado, r.message, 'mal');
                return r;
            }
            B.activa.textContent = r.activa ? 'v' + r.activa : '—';
            pintarCambios((r.cambios || []).length, r.cambios || []);
            pintarHistorial(r.historial);
            return r;
        }).catch(function () {
            avisar(B.estado, 'No se pudo leer el estado de las versiones.', 'mal');
            return null;
        });
    }

    // Activar o descartar cambian lo que muestran los formularios del laboratorio:
    // se recarga la página para no editar valores viejos.
    function recargar(mensaje) {
        avisar(B.estado, mensaje + ' Actualizando la página…', 'ok');
        setTimeout(function () { window.location.reload(); }, 900);
    }

    if (barra) {
        B.chip.addEventListener('click', function () { alternar(B.cajaCambios, B.chip); });
        B.btnHistorial.addEventListener('click', function () { alternar(B.cajaHistorial, B.btnHistorial); });
        B.btnPublicar.addEventListener('click', function () {
            if (alternar(B.formPublicar, B.btnPublicar)) B.formPublicar.querySelector('input[name=nota]').focus();
        });

        Array.prototype.forEach.call(barra.querySelectorAll('[data-ver-cancelar]'), function (b) {
            b.addEventListener('click', function () { accionPendiente = null; cerrarCajas(true); });
        });
        barra.addEventListener('keydown', function (e) {
            if (e.key === 'Escape' && (!B.formPublicar.hidden || !B.confirmar.hidden)) {
                accionPendiente = null;
                cerrarCajas(true);
            }
        });

        B.formPublicar.addEventListener('submit', function (e) {
            e.preventDefault();
            var btn = B.formPublicar.querySelector('[type=submit]');
            var nota = B.formPublicar.querySelector('input[name=nota]');
            btn.disabled = true;
            avisar(B.estado, 'Publicando…');
            post(urlDe(barra), {action: 'version_publicar', nota: nota.value}).then(function (r) {
                avisar(B.estado, r.message, r.error ? 'mal' : 'ok');
                if (!r.error) {
                    nota.value = '';
                    cerrarCajas(false);
                    B.btnPublicar.focus();
                    emitir({accion: 'publicar', numero: r.numero});
                    refrescar();
                }
            }).catch(function () {
                avisar(B.estado, 'No se pudo publicar. Revisa tu conexión.', 'mal');
            }).then(function () { btn.disabled = false; });
        });

        B.btnDescartar.addEventListener('click', function () {
            pedirConfirmacion('¿Descartar todos los cambios sin publicar? El laboratorio vuelve a la versión activa.',
                B.btnDescartar, function () {
                    avisar(B.estado, 'Descartando…');
                    return post(urlDe(barra), {action: 'version_descartar'}).then(function (r) {
                        if (r.error) return avisar(B.estado, r.message, 'mal');
                        emitir({accion: 'descartar'});
                        recargar(r.message);
                    });
                });
        });

        B.listaHistorial.addEventListener('click', function (e) {
            var b = e.target.closest('[data-ver-activar]');
            if (!b) return;
            var numero = b.getAttribute('data-ver-activar');
            pedirConfirmacion('¿Activar la versión ' + numero + '? Los clientes la verán de inmediato.', b, function () {
                avisar(B.estado, 'Activando v' + numero + '…');
                return post(urlDe(barra), {action: 'version_activar', numero: numero}).then(function (r) {
                    if (r.error) return avisar(B.estado, r.message, 'mal');
                    emitir({accion: 'activar', numero: r.numero});
                    recargar(r.message);
                });
            });
        });

        B.confirmarSi.addEventListener('click', function () {
            var fn = accionPendiente;
            accionPendiente = null;
            cerrarCajas(true);
            if (!fn) return;
            B.confirmarSi.disabled = true;
            Promise.resolve().then(fn).catch(function () {
                avisar(B.estado, 'No se pudo completar la acción. Revisa tu conexión.', 'mal');
            }).then(function () { B.confirmarSi.disabled = false; });
        });

        refrescar();
    }

    /* ── Formularios de secciones ─────────────────────────────────────── */
    function valoresDe(form) {
        var valores = {};
        Array.prototype.forEach.call(form.querySelectorAll('[name][data-tipo]'), function (c) {
            if (c.dataset.tipo === 'lista') {
                valores[c.name] = c.value.split(/\r?\n/).map(function (x) { return x.trim(); })
                    .filter(function (x) { return x; });
            } else {
                valores[c.name] = c.value;
            }
        });
        return valores;
    }

    Array.prototype.forEach.call(formsSeccion, function (form) {
        var estado = form.querySelector('[data-ver-estado-seccion]');
        form.addEventListener('input', function () { avisar(estado, 'Hay cambios sin guardar.'); });
        form.addEventListener('submit', function (e) {
            e.preventDefault();
            var btn = form.querySelector('[type=submit]');
            btn.disabled = true;
            avisar(estado, 'Guardando…');
            post(urlDe(form), {
                action: 'version_guardar_seccion',
                agente: form.dataset.agente || '',
                seccion: form.dataset.versionSeccion,
                valores: JSON.stringify(valoresDe(form))
            }).then(function (r) {
                avisar(estado, r.message, r.error ? 'mal' : 'ok');
                if (!r.error) {
                    emitir({accion: 'guardar', seccion: form.dataset.versionSeccion, cambios: r.cambios});
                    refrescar();
                }
            }).catch(function () {
                avisar(estado, 'No se pudo guardar. Revisa tu conexión.', 'mal');
            }).then(function () { btn.disabled = false; });
        });
    });

    window.IAVersiones = {refrescar: refrescar};
})();
