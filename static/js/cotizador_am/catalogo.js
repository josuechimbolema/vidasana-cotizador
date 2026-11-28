(function () {
    const raiz = document.getElementById('catalogo');
    if (!raiz) return;
    const CFG = {
        ruta: raiz.dataset.ruta || '/cotimedica/admin/catalogo/',
        recurso: raiz.dataset.recurso || 'aseguradoras',
        padre: raiz.dataset.padre || '',
        csrf: raiz.dataset.csrf || '',
    };
    const URL_CATALOGO = '/cotimedica/admin/catalogo/';
    const sinMovimiento = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const estilos = getComputedStyle(raiz);
    const COLOR_PELIGRO = estilos.getPropertyValue('--cat-alerta-texto').trim();
    const COLOR_NEUTRO = estilos.getPropertyValue('--cat-gris').trim();

    function cerrarEspera() {
        if (typeof cerrarPantallaEspera !== 'undefined') cerrarPantallaEspera();
        else if ($.unblockUI) $.unblockUI();
    }

    function avisar(texto) {
        if (typeof mensajeWarning === 'function') mensajeWarning(texto);
        else alert(texto);
    }

    function escapar(texto) {
        return String(texto == null ? '' : texto)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    function normalizar(texto) {
        return String(texto || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
    }

    function respuestaUnica(data) {
        return Array.isArray(data) ? (data[0] || {}) : (data || {});
    }

    window.formModal = function (id, text, action, extra) {
        pantallaespera();
        const datos = Object.assign({action: action, id: id, recurso: CFG.recurso, pk_padre: CFG.padre}, extra || {});
        $.ajax({
            type: 'GET',
            url: CFG.ruta,
            data: datos,
            dataType: 'json',
            success: function (data) {
                setTimeout($.unblockUI, 1);
                if (data.result !== true) {
                    avisar(data.message || data.mensaje || 'No se pudo abrir el formulario.');
                    return;
                }
                $('#modalNombre').text(text);
                $('.detalleProd').html(data.data);
                bootstrap.Modal.getOrCreateInstance(document.getElementById('modalDetalle'), {backdrop: 'static'}).show();
                if (CFG.recurso === 'planes') {
                    $('.plan-api-select').select2({
                        width: '100%', allowClear: true,
                        placeholder: 'Buscar plan de la API (código · nombre)...',
                        dropdownParent: $('#modalDetalle'),
                        ajax: {
                            url: CFG.ruta, dataType: 'json', delay: 200,
                            data: function (p) { return {action: 'plans', q: p.term || ''}; },
                            processResults: function (d) { return {results: d.results}; }
                        }
                    });
                }
            },
            error: function () {
                setTimeout($.unblockUI, 1);
                avisar('No hay conexión con el servidor. Probá de nuevo.');
            }
        });
    };

    $(document).on('shown.bs.modal', '#modalDetalle', function () {
        const $modal = $('#modalDetalle');
        if ($.fn.dropify) {
            $modal.find('.dropify:not(.dropify-initialized)').each(function () {
                $(this).dropify({
                    messages: {
                        default: 'Arrastre y suelte un archivo o haga clic aquí.',
                        replace: 'Arrastre y suelte un archivo o haga clic aquí.',
                        remove: 'Eliminar',
                    },
                    imgFileExtensions: ['jpg', 'jpeg', 'png', 'tiff', 'jfif', 'svg']
                }).addClass('dropify-initialized');
            });
        }
        if ($.fn.select2) {
            $modal.find('.select2-simple:not(.select2-hidden-accessible)')
                .not('.plan-api-select')
                .select2({width: '100%', dropdownParent: $modal});
        }
    });

    window.duplicarModal = function (id, nombre, vigencia, producto) {
        $('#dup_id').val(id);
        $('#dupOrigen').text(nombre);
        $('#dup_nombre').val(nombre + ' (COPIA)');
        $('#dup_producto').val(producto);
        $('#dup_vigencia').val(vigencia);
        bootstrap.Modal.getOrCreateInstance(document.getElementById('modalDuplicar'), {backdrop: 'static'}).show();
    };

    window.enviarDuplicar = function () {
        const nombre = ($('#dup_nombre').val() || '').trim();
        if (!nombre) return avisar('Escribí el nombre de la nueva aseguradora.');
        pantallaespera();
        $.ajax({
            type: 'POST',
            url: URL_CATALOGO + '?recurso=aseguradoras',
            data: {
                action: 'duplicar',
                id: $('#dup_id').val(),
                nuevo_nombre: nombre,
                nuevo_producto: $('#dup_producto').val(),
                nueva_vigencia: $('#dup_vigencia').val(),
                csrfmiddlewaretoken: CFG.csrf,
            },
            dataType: 'json',
            success: function (data) {
                setTimeout($.unblockUI, 1);
                const res = respuestaUnica(data);
                if (!res.error) location.reload();
                else avisar(res.message || 'No se pudo duplicar.');
            },
            error: function () {
                setTimeout($.unblockUI, 1);
                avisar('No hay conexión con el servidor. Probá de nuevo.');
            }
        });
    };

    window.verIntegracion = function (pk, nombre) {
        pantallaespera();
        $.ajax({
            type: 'GET', url: CFG.ruta, dataType: 'json',
            data: {action: 'integracion', id: pk, recurso: 'aseguradoras'},
            success: function (data) {
                setTimeout($.unblockUI, 1);
                if (data.result !== true) {
                    avisar(data.mensaje || 'No se pudo cargar la integración.');
                    return;
                }
                $('#modalNombre').text('Integración · ' + nombre);
                $('.detalleProd').html(data.data);
                bootstrap.Modal.getOrCreateInstance(document.getElementById('modalDetalle'), {backdrop: 'static'}).show();
            },
            error: function () {
                setTimeout($.unblockUI, 1);
                avisar('Error en el servidor.');
            }
        });
    };

    window.borrarConArbol = function (pk, nombre, recurso) {
        recurso = recurso || CFG.recurso;
        window._borradoPendiente = {pk: pk, nombre: nombre, recurso: recurso};
        pantallaespera();
        $.ajax({
            type: 'GET', url: CFG.ruta, dataType: 'json',
            data: {action: 'arbol_borrado', id: pk, recurso: recurso, pk_padre: CFG.padre},
            success: function (data) {
                setTimeout($.unblockUI, 1);
                if (data.result !== true) {
                    avisar(data.mensaje || 'No se pudo preparar la eliminación.');
                    return;
                }
                $('#modalNombre').text('Eliminar ' + nombre);
                $('.detalleProd').html(data.data);
                bootstrap.Modal.getOrCreateInstance(document.getElementById('modalDetalle'), {backdrop: 'static'}).show();
            },
            error: function () {
                setTimeout($.unblockUI, 1);
                avisar('Error en el servidor.');
            }
        });
    };

    window.confirmarBorrado = function (pk) {
        const pendiente = window._borradoPendiente || {};
        document.querySelectorAll('.modal.show').forEach(function (m) {
            const instancia = bootstrap.Modal.getInstance(m);
            if (instancia) instancia.hide();
        });
        window.eliminarajax(pk, pendiente.nombre || 'este registro', pendiente.recurso);
    };

    window.eliminarajax = function (pk, nombre, recurso) {
        recurso = recurso || CFG.recurso;
        Swal.fire({
            title: 'Vas a eliminar ' + nombre,
            text: 'Queda inactivo y fuera del cotizador.',
            type: 'warning',
            showCancelButton: true,
            allowOutsideClick: false,
            confirmButtonColor: COLOR_PELIGRO,
            cancelButtonColor: COLOR_NEUTRO,
            confirmButtonText: 'Sí, eliminar',
            cancelButtonText: 'Cancelar'
        }).then(function (result) {
            if (!result.value) return;
            pantallaespera();
            $.post(URL_CATALOGO + '?recurso=' + recurso,
                {action: 'delete', id: pk, csrfmiddlewaretoken: CFG.csrf},
                function (data) {
                    cerrarEspera();
                    const res = respuestaUnica(data);
                    if (res.error === false) {
                        location.reload();
                    } else if (typeof alertaDanger === 'function') {
                        alertaDanger(res.mensaje || res.message || 'No se pudo eliminar.');
                    } else {
                        avisar(res.mensaje || res.message || 'No se pudo eliminar.');
                    }
                }, 'json');
        });
    };

    window.borrarFilaRango = function (edadMin, edadMax, texto) {
        const fila = document.querySelector('tr[data-rango][data-edad-min="' + edadMin + '"][data-edad-max="' + edadMax + '"]');
        const pks = fila ? Array.from(fila.querySelectorAll('[data-tarifa]')).map(function (b) { return b.dataset.tarifa; }) : [];
        if (!pks.length) return avisar('Este rango no tiene tarifas visibles.');
        Swal.fire({
            title: 'Vas a eliminar ' + pks.length + ' tarifa' + (pks.length === 1 ? '' : 's') + ' de ' + texto,
            text: 'Solo las que se ven con los filtros actuales.',
            type: 'warning',
            showCancelButton: true,
            allowOutsideClick: false,
            confirmButtonColor: COLOR_PELIGRO,
            cancelButtonColor: COLOR_NEUTRO,
            confirmButtonText: 'Sí, eliminar',
            cancelButtonText: 'Cancelar'
        }).then(function (result) {
            if (!result.value) return;
            pantallaespera();
            const envios = pks.map(function (pk) {
                return $.ajax({
                    type: 'POST', url: URL_CATALOGO + '?recurso=tarifas', dataType: 'json',
                    data: {action: 'delete', id: pk, csrfmiddlewaretoken: CFG.csrf}
                });
            });
            $.when.apply($, envios).always(function () {
                cerrarEspera();
                location.reload();
            });
        });
    };

    document.querySelectorAll('select[data-navegar]').forEach(function (sel) {
        sel.addEventListener('change', function () { sel.form.submit(); });
    });

    function iniciarFiltros(barra) {
        const destino = document.querySelector(barra.dataset.filtros);
        if (!destino) return null;
        const items = Array.from(destino.querySelectorAll('[data-item]'));
        const texto = barra.querySelector('[data-filtro-texto]');
        const campos = Array.from(barra.querySelectorAll('[data-filtro-campo]'));
        const chips = Array.from(barra.querySelectorAll('[data-filtro-grupo]'));
        const destacadas = barra.querySelector('[data-filtro-destacadas]');
        const contador = document.querySelector('[data-contador]');
        const vacio = destino.querySelector('[data-sin-resultados]');

        function aplicar() {
            const terminos = normalizar(texto ? texto.value : '').split(/\s+/).filter(Boolean);
            const grupoActivo = chips.find(function (c) { return c.getAttribute('aria-pressed') === 'true'; });
            const grupo = grupoActivo ? grupoActivo.dataset.filtroGrupo : '';
            let visibles = 0;
            items.forEach(function (item) {
                const base = normalizar(item.dataset.texto || item.textContent);
                let ok = terminos.every(function (t) { return base.indexOf(t) !== -1; });
                campos.forEach(function (c) {
                    if (ok && c.value && item.dataset[c.dataset.filtroCampo] !== c.value) ok = false;
                });
                if (ok && grupo && item.dataset.grupo !== grupo) ok = false;
                if (ok && destacadas && destacadas.checked && item.dataset.destacada !== '1') ok = false;
                item.hidden = !ok;
                if (ok) visibles += 1;
            });
            destino.querySelectorAll('[data-bloque]').forEach(function (bloque) {
                bloque.hidden = !bloque.querySelector('[data-item]:not([hidden])');
            });
            if (contador) contador.textContent = visibles;
            if (vacio) vacio.hidden = visibles !== 0 || !items.length;
            recordarEnUrl(grupo);
        }

        function recordarEnUrl(grupo) {
            const url = new URL(window.location.href);
            const poner = function (clave, valor) {
                if (valor) url.searchParams.set(clave, valor);
                else url.searchParams.delete(clave);
            };
            url.searchParams.delete('criterio');
            if (texto) poner('q', texto.value.trim());
            campos.forEach(function (c) { poner(c.dataset.filtroCampo, c.value); });
            if (chips.length) poner('estado', grupo);
            if (destacadas) poner('destacadas', destacadas.checked ? '1' : '');
            window.history.replaceState(null, '', url);
        }

        function activarChip(chip) {
            chips.forEach(function (c) {
                const activo = c === chip;
                c.setAttribute('aria-pressed', activo ? 'true' : 'false');
                c.classList.toggle('btn-primary', activo);
                c.classList.toggle('btn-light', !activo);
            });
        }

        const params = new URLSearchParams(window.location.search);
        if (texto && !texto.value && params.get('q')) texto.value = params.get('q');
        campos.forEach(function (c) {
            const valor = params.get(c.dataset.filtroCampo);
            if (valor && Array.from(c.options).some(function (o) { return o.value === valor; })) c.value = valor;
        });
        const estado = params.get('estado');
        const chipInicial = chips.find(function (c) { return c.dataset.filtroGrupo === estado; });
        if (chipInicial) activarChip(chipInicial);
        if (destacadas && params.get('destacadas') === '1') destacadas.checked = true;

        if (texto) texto.addEventListener('input', aplicar);
        campos.forEach(function (c) { c.addEventListener('change', aplicar); });
        if (destacadas) destacadas.addEventListener('change', aplicar);
        chips.forEach(function (chip) {
            chip.addEventListener('click', function () {
                activarChip(chip);
                aplicar();
            });
        });
        aplicar();
        return {aplicar: aplicar, texto: texto};
    }

    const filtros = Array.from(document.querySelectorAll('[data-filtros]')).map(iniciarFiltros).filter(Boolean);

    document.addEventListener('keydown', function (e) {
        if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey) return;
        const activo = document.activeElement;
        if (activo && (activo.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(activo.tagName))) return;
        const primero = filtros.find(function (f) { return f.texto; });
        if (!primero) return;
        e.preventDefault();
        primero.texto.focus();
    });

    function formatoNumero(n, decimales) {
        const partes = Math.abs(n).toFixed(decimales).split('.');
        const miles = partes[0].replace(/\B(?=(\d{3})+(?!\d))/g, '.');
        return (n < 0 ? '-' : '') + miles + (partes[1] ? ',' + partes[1] : '');
    }

    function vistaPrevia(valor) {
        const limpio = String(valor || '').trim().replace(/\s+/g, ' ');
        if (!limpio) return '—';
        let candidato = limpio.replace(/ /g, '');
        const porcentaje = candidato.endsWith('%');
        if (porcentaje) candidato = candidato.slice(0, -1);
        if (/^[1-9]\d{0,2}(\.\d{3})+(,\d+)?$/.test(candidato)) candidato = candidato.replace(/\./g, '');
        if (!/^\d+([.,]\d+)?$/.test(candidato)) return limpio;
        let n = parseFloat(candidato.replace(',', '.'));
        if (porcentaje) n = n / 100;
        n = Math.round(n * 100) / 100;
        if (n > 0 && n <= 1) {
            const p = Math.round(n * 10000) / 100;
            return formatoNumero(p, p % 1 ? 1 : 0) + '%';
        }
        return '$' + formatoNumero(n, n % 1 ? 2 : 0);
    }

    const coberturas = document.querySelector('[data-coberturas]');
    if (coberturas) {
        const nota = document.querySelector('[data-nota-tarjeta]');
        const limite = (document.getElementById('cat-nota-tarjeta') || {dataset: {}}).dataset.limite || '5';

        function etiquetaTarjeta(li, enTarjeta, automatica) {
            const etiqueta = li.dataset.etiqueta || '';
            if (enTarjeta) {
                return '<span class="cat-etiqueta cat-etiqueta--destacada"><i class="fa fa-star" aria-hidden="true"></i>'
                    + (automatica ? 'En la tarjeta, elegida sola' : 'En la tarjeta')
                    + (etiqueta ? ': ' + escapar(etiqueta) : '') + '</span>';
            }
            if (li.dataset.destacada === '1') {
                return '<span class="cat-etiqueta cat-etiqueta--aviso"><i class="fa fa-circle-info" aria-hidden="true"></i>Destacada, pero no entra en la tarjeta</span>';
            }
            if (etiqueta) {
                return '<span class="cat-etiqueta cat-etiqueta--neutra">Etiqueta corta: ' + escapar(etiqueta) + '</span>';
            }
            return '';
        }

        function refrescarTarjeta(res) {
            const enTarjeta = (res.en_tarjeta || []).map(String);
            coberturas.querySelectorAll('[data-item]').forEach(function (li) {
                const zona = li.querySelector('[data-tarjeta]');
                if (zona) zona.innerHTML = etiquetaTarjeta(li, enTarjeta.indexOf(li.dataset.id) !== -1, res.tarjeta_automatica);
            });
            coberturas.querySelectorAll('[data-bloque]').forEach(function (bloque) {
                const filas = bloque.querySelectorAll('[data-item]');
                const nDest = bloque.querySelectorAll('[data-item][data-destacada="1"]').length;
                const meta = bloque.querySelector('.cat-grupo-meta');
                if (meta) {
                    meta.textContent = filas.length + ' cobertura' + (filas.length === 1 ? '' : 's')
                        + (nDest ? ' · ' + nDest + ' destacada' + (nDest === 1 ? '' : 's') : '');
                }
            });
            if (nota) {
                const n = res.n_destacadas || 0;
                nota.textContent = res.tarjeta_automatica
                    ? 'Ninguna cobertura está destacada: la tarjeta del plan toma sola la primera con valor de cada categoría. Marcá con la estrella las que querés mostrar.'
                    : n + ' destacada' + (n === 1 ? '' : 's') + '. La tarjeta del plan muestra hasta ' + limite + ', en el orden de esta lista, con su etiqueta corta.';
            }
        }

        function aplicarGuardado(li, res) {
            li.dataset.destacada = res.destacada ? '1' : '0';
            li.dataset.etiqueta = res.etiqueta_corta || '';
            li.classList.toggle('is-destacada', !!res.destacada);
            const valor = li.querySelector('[data-valor]');
            valor.textContent = res.valor || '—';
            valor.classList.toggle('is-no-aplica', !!res.no_aplica);
            const estrella = li.querySelector('[data-accion="destacar"]');
            estrella.setAttribute('aria-pressed', res.destacada ? 'true' : 'false');
            estrella.title = res.destacada ? 'Quitar de destacadas' : 'Destacar en la tarjeta';
            li.dataset.valorEditable = res.valor_editable || '';
            li.dataset.valorVista = res.valor || '';
            const casilla = li.querySelector('[data-rapida] [name="destacada"]');
            if (casilla) casilla.checked = !!res.destacada;
            li.dataset.texto = [li.dataset.nombre, res.valor, res.valor_editable, res.etiqueta_corta].join(' ');
            refrescarTarjeta(res);
            filtros.forEach(function (f) { f.aplicar(); });
            li.classList.add('is-guardada');
            setTimeout(function () { li.classList.remove('is-guardada'); }, 1200);
        }

        function guardar(li, datos, alTerminar) {
            const envio = Object.assign({
                action: 'edicion_rapida', recurso: 'coberturas', id: li.dataset.id,
                pk_padre: CFG.padre, csrfmiddlewaretoken: CFG.csrf,
            }, datos);
            $.ajax({
                type: 'POST', url: URL_CATALOGO + '?recurso=coberturas&pk_padre=' + CFG.padre,
                data: envio, dataType: 'json',
                success: function (data) {
                    const res = respuestaUnica(data);
                    if (res.error) {
                        avisar(res.message || 'No se pudo guardar.');
                        if (alTerminar) alTerminar(false);
                        return;
                    }
                    aplicarGuardado(li, res);
                    if (res.aviso) avisar(res.aviso);
                    else if (typeof alertaSuccess === 'function') alertaSuccess('Cobertura guardada');
                    if (alTerminar) alTerminar(true);
                },
                error: function () {
                    avisar('No hay conexión con el servidor. El cambio no se guardó.');
                    if (alTerminar) alTerminar(false);
                }
            });
        }

        const plantilla = document.getElementById('cat-rapida-plantilla');

        function cerrarRapida(li, enfocar) {
            const form = li.querySelector('[data-rapida]');
            const boton = li.querySelector('[data-accion="editar-rapido"]');
            if (form) form.remove();
            boton.setAttribute('aria-expanded', 'false');
            boton.removeAttribute('aria-controls');
            if (enfocar) boton.focus();
        }

        function abrirRapida(li) {
            if (!plantilla) return;
            coberturas.querySelectorAll('[data-rapida]').forEach(function (f) {
                cerrarRapida(f.closest('[data-item]'), false);
            });
            const form = plantilla.content.firstElementChild.cloneNode(true);
            const sufijo = '-' + li.dataset.id;
            form.id = 'rapida' + sufijo;
            form.querySelectorAll('[data-para]').forEach(function (l) { l.htmlFor = l.dataset.para + sufijo; });
            form.querySelectorAll('[data-campo]').forEach(function (c) { c.id = c.dataset.campo + sufijo; });
            form.querySelectorAll('[data-ident]').forEach(function (t) { t.id = t.dataset.ident + sufijo; });
            form.querySelectorAll('[data-describe]').forEach(function (c) {
                c.setAttribute('aria-describedby', c.dataset.describe + sufijo);
            });
            const valor = form.querySelector('[name="valor"]');
            valor.value = li.dataset.valorEditable || '';
            form.querySelector('[name="etiqueta_corta"]').value = li.dataset.etiqueta || '';
            form.querySelector('[name="destacada"]').checked = li.dataset.destacada === '1';
            form.querySelector('[data-vista]').textContent = li.dataset.valorVista || '—';
            form.querySelector('[data-cuenta]').textContent = (li.dataset.etiqueta || '').length;
            li.appendChild(form);
            const boton = li.querySelector('[data-accion="editar-rapido"]');
            boton.setAttribute('aria-expanded', 'true');
            boton.setAttribute('aria-controls', form.id);
            valor.focus();
            valor.select();
        }

        coberturas.addEventListener('click', function (e) {
            const boton = e.target.closest('[data-accion]');
            if (!boton) return;
            const li = boton.closest('[data-item]');
            if (!li) return;
            const accion = boton.dataset.accion;
            if (accion === 'editar-rapido') {
                if (li.querySelector('[data-rapida]')) cerrarRapida(li, true);
                else abrirRapida(li);
            } else if (accion === 'cancelar-rapido') {
                cerrarRapida(li, true);
            } else if (accion === 'destacar') {
                boton.disabled = true;
                const nuevo = li.dataset.destacada !== '1';
                guardar(li, {destacada: nuevo ? '1' : '0'}, function () { boton.disabled = false; });
            }
        });

        coberturas.addEventListener('input', function (e) {
            const form = e.target.closest('[data-rapida]');
            if (!form) return;
            if (e.target.name === 'valor') form.querySelector('[data-vista]').textContent = vistaPrevia(e.target.value);
            if (e.target.name === 'etiqueta_corta') form.querySelector('[data-cuenta]').textContent = e.target.value.length;
        });

        coberturas.addEventListener('keydown', function (e) {
            if (e.key !== 'Escape') return;
            const form = e.target.closest('[data-rapida]');
            if (form) cerrarRapida(form.closest('[data-item]'), true);
        });

        coberturas.addEventListener('submit', function (e) {
            const form = e.target.closest('[data-rapida]');
            if (!form) return;
            e.preventDefault();
            const li = form.closest('[data-item]');
            const valor = form.querySelector('[name="valor"]');
            if (!valor.value.trim()) {
                valor.classList.add('is-invalid');
                avisar('Escribí el valor. Si el plan no la cubre, poné «No aplica».');
                valor.focus();
                return;
            }
            valor.classList.remove('is-invalid');
            const enviar = form.querySelector('[type="submit"]');
            const textoBoton = enviar.innerHTML;
            enviar.disabled = true;
            enviar.textContent = 'Guardando…';
            guardar(li, {
                valor: valor.value,
                etiqueta_corta: form.querySelector('[name="etiqueta_corta"]').value,
                destacada: form.querySelector('[name="destacada"]').checked ? '1' : '0',
            }, function (ok) {
                enviar.disabled = false;
                enviar.innerHTML = textoBoton;
                if (ok) cerrarRapida(li, true);
            });
        });
    }

    const edad = document.querySelector('[data-resaltar-edad]');
    if (edad) {
        const ayuda = document.querySelector('[data-edad-ayuda]');
        const textoAyuda = ayuda ? ayuda.textContent : '';
        function resaltar(desplazar) {
            const filas = document.querySelectorAll('tr[data-rango]');
            filas.forEach(function (tr) { tr.classList.remove('is-resaltada'); });
            const valor = edad.value.trim();
            if (valor === '') {
                if (ayuda) ayuda.textContent = textoAyuda;
                return;
            }
            const n = parseInt(valor, 10);
            const fila = Array.from(filas).find(function (tr) {
                return n >= parseInt(tr.dataset.edadMin, 10) && n < parseInt(tr.dataset.edadMax, 10);
            });
            if (fila) {
                fila.classList.add('is-resaltada');
                if (ayuda) ayuda.textContent = n + ' años se cobra en la fila ' + fila.querySelector('th').textContent.trim() + '.';
                if (desplazar) fila.scrollIntoView({block: 'nearest', behavior: sinMovimiento ? 'auto' : 'smooth'});
            } else if (ayuda) {
                ayuda.textContent = 'No hay tarifa para ' + n + ' años: nadie de esa edad puede cotizar este plan.';
            }
        }
        edad.addEventListener('input', function () { resaltar(true); });
        resaltar(true);
    }

    const simulador = document.querySelector('[data-simulador]');
    if (simulador) {
        const resultado = document.querySelector('[data-resultado]');
        const lista = document.getElementById('cat-reglas');

        function limpiarCamino() {
            if (!lista) return;
            lista.querySelectorAll('[data-regla]').forEach(function (li) {
                li.classList.remove('is-disparada', 'is-saltada');
            });
        }

        function marcarCamino(reglaId, esDefault) {
            limpiarCamino();
            if (!lista) return null;
            const items = Array.from(lista.querySelectorAll('[data-regla]'));
            const ganadora = items.find(function (li) { return li.dataset.regla === String(reglaId); });
            if (!ganadora) return null;
            let antes = true;
            items.forEach(function (li) {
                if (li === ganadora) {
                    li.classList.add('is-disparada');
                    antes = false;
                    return;
                }
                if (li.dataset.default === '1') return;
                if (antes || esDefault) li.classList.add('is-saltada');
            });
            return ganadora;
        }

        simulador.addEventListener('submit', function (e) {
            e.preventDefault();
            const edades = simulador.querySelector('[name="edades"]');
            if (!/\d/.test(edades.value)) {
                edades.classList.add('is-invalid');
                avisar('Escribí al menos una edad, ej.: 45, 42, 12.');
                edades.focus();
                return;
            }
            edades.classList.remove('is-invalid');
            const boton = simulador.querySelector('[type="submit"]');
            const textoBoton = boton.innerHTML;
            const liberar = function () { boton.disabled = false; boton.innerHTML = textoBoton; };
            boton.disabled = true;
            boton.textContent = 'Probando…';
            $.ajax({
                type: 'GET', url: CFG.ruta, dataType: 'json',
                data: {
                    action: 'simular', recurso: 'reglas', pk_padre: CFG.padre,
                    edades: edades.value,
                    presupuesto: simulador.querySelector('[name="presupuesto"]').value,
                    red: simulador.querySelector('[name="red"]').value,
                    maxima: simulador.querySelector('[name="maxima"]').checked ? '1' : '0',
                },
                success: function (res) {
                    liberar();
                    if (res.result !== true) {
                        avisar(res.mensaje || 'No se pudo probar el motor.');
                        return;
                    }
                    resultado.hidden = false;
                    const lectura = resultado.querySelector('[data-r-lectura]');
                    lectura.innerHTML = (res.lectura || []).map(function (t) {
                        return '<li class="cat-etiqueta cat-etiqueta--neutra">' + escapar(t) + '</li>';
                    }).join('');
                    if (!res.regla_id) {
                        limpiarCamino();
                        resultado.querySelector('[data-r-plan]').textContent = 'Ningún plan';
                        resultado.querySelector('[data-r-regla]').textContent = res.mensaje || '';
                        resultado.querySelector('[data-r-razon]').textContent = '';
                        return;
                    }
                    resultado.querySelector('[data-r-plan]').textContent = res.plan;
                    resultado.querySelector('[data-r-regla]').innerHTML = '<strong>' + escapar(res.frase) + '</strong>'
                        + ' · prioridad ' + escapar(res.prioridad)
                        + (res.otra_aseguradora ? '<br>Es una regla de ' + escapar(res.aseguradora) + ': no está en esta lista.' : '');
                    resultado.querySelector('[data-r-razon]').textContent = '«' + res.razon + '»';
                    const ganadora = marcarCamino(res.regla_id, res.es_default);
                    if (ganadora && !ganadora.hidden) {
                        ganadora.scrollIntoView({block: 'nearest', behavior: sinMovimiento ? 'auto' : 'smooth'});
                    }
                },
                error: function () {
                    liberar();
                    avisar('No hay conexión con el servidor. Probá de nuevo.');
                }
            });
        });
    }
})();
