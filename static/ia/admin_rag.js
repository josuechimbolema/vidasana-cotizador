/* Administración de RAGs por aseguradora — módulo IA Cotizaciones. */

function formModal(id, text, action) {
    pantallaespera();
    $.ajax({
        type: "GET",
        url: window.location.pathname,
        data: {'action': action, 'id': id},
        success: function (data) {
            setTimeout($.unblockUI, 1);
            if (data.result === true) {
                $('#modalNombre').html(text);
                $('.detalleProd').html(data.data);
                new bootstrap.Modal(document.getElementById('modalDetalle'), {backdrop: 'static'}).show();
            } else {
                mensajeWarning(data.message);
            }
        },
        error: function () {
            setTimeout($.unblockUI, 1);
            mensajeWarning("Error de conexión.");
        },
        dataType: "json"
    });
}

/* Ver detalle: qué información tiene indexada el RAG (fragmento por fragmento) */
function verContenidoRag(id, nombre) {
    pantallaespera();
    $.getJSON(window.location.pathname, {'action': 'ver_contenido', 'id': id}, function (data) {
        setTimeout($.unblockUI, 1);
        if (!data.result) {
            mensajeWarning(data.message || 'No se pudo cargar el contenido.');
            return;
        }
        $('#modalContenidoRagTitulo').text('Contenido indexado — ' + nombre);
        $('#modalContenidoRagCuerpo').html(data.data);
        new bootstrap.Modal(document.getElementById('modalContenidoRag'), {backdrop: 'static'}).show();
    }).fail(function () {
        setTimeout($.unblockUI, 1);
        mensajeWarning('Error de conexión.');
    });
}

/* Crear General + uno por aseguradora — sin pedir nada (índice gratis; la
   semántica se hereda sola si hay key disponible). */
function crearTodos() {
    Swal.fire({
        title: '¿Crear los RAGs de todas las aseguradoras?',
        text: 'Se crea el RAG General de aprendizaje + un repositorio por cada aseguradora ' +
            'que no tenga. No pide credenciales ni tiene costo. Luego use "Construir TODOS".',
        type: 'question',
        showCancelButton: true,
        confirmButtonText: 'Sí, crear',
        cancelButtonText: 'Cancelar',
    }).then(function (result) {
        if (!result.value) return;
        pantallaespera();
        $.post(window.location.pathname, {
            'action': 'crear_todos',
            'csrfmiddlewaretoken': $('input[name=csrfmiddlewaretoken]').val()
        }, function (data) {
            setTimeout($.unblockUI, 1);
            var res = Array.isArray(data) ? data[0] : data;
            if (res.error) {
                mensajeWarning(res.message);
            } else {
                location.reload();
            }
        }, "json").fail(function () {
            setTimeout($.unblockUI, 1);
            mensajeWarning("Error de conexión.");
        });
    });
}

function crearGeneral() {
    $.post(window.location.pathname, {
        'action': 'crear_general',
        'csrfmiddlewaretoken': $('input[name=csrfmiddlewaretoken]').val()
    }, function (data) {
        var res = Array.isArray(data) ? data[0] : data;
        if (res.error) {
            mensajeWarning(res.message);
        } else {
            location.reload();
        }
    }, "json");
}

/* ── Construir: modal con el ANTES (fuentes a procesar) y el DESPUÉS (resultado) ── */
var _ragConstruirId = null;

function construirRag(id, nombre) {
    _ragConstruirId = id;
    pantallaespera();
    $.getJSON(window.location.pathname, {'action': 'info_construir', 'id': id}, function (data) {
        setTimeout($.unblockUI, 1);
        if (!data.result) {
            mensajeWarning(data.message || 'No se pudo cargar la información.');
            return;
        }
        $('#modalConstruirTitulo').text('Construir — ' + nombre);
        $('#modalConstruirCuerpo').html(data.data);
        $('#btnConstruirAhora').show().prop('disabled', false)
            .html('<i class="fas fa-cogs"></i> Construir ahora');
        new bootstrap.Modal(document.getElementById('modalConstruir'), {backdrop: 'static'}).show();
    }).fail(function () {
        setTimeout($.unblockUI, 1);
        mensajeWarning("Error de conexión.");
    });
}

$(document).on('click', '#btnConstruirAhora', function () {
    var btn = $(this);
    btn.prop('disabled', true).html('<i class="fa fa-spinner fa-spin"></i> Construyendo…');
    $.ajax({
        type: 'POST', url: window.location.pathname, timeout: 600000,
        data: {
            'action': 'construir', 'id': _ragConstruirId,
            'csrfmiddlewaretoken': $('input[name=csrfmiddlewaretoken]').val()
        },
        dataType: 'json',
        success: function (data) {
            var res = Array.isArray(data) ? data[0] : data;
            if (res.error) {
                btn.prop('disabled', false).html('<i class="fas fa-cogs"></i> Construir ahora');
                $('#modalConstruirCuerpo').prepend(
                    '<div class="alert alert-danger py-2" style="font-size:.82rem;">' + res.message + '</div>');
                return;
            }
            // DESPUÉS: resultado del procesamiento
            var tipo = res.con_semantica
                ? '<span class="badge badge-success">Texto + Semántica</span>'
                : '<span class="badge badge-info">Texto (gratis)</span>';
            $('#modalConstruirCuerpo').html(
                '<div class="text-center py-3">' +
                '<i class="fas fa-check-circle text-success" style="font-size:2.4rem;"></i>' +
                '<h5 class="mt-2 mb-3">RAG construido</h5>' +
                '<table class="table table-sm table-bordered" style="font-size:.82rem;max-width:460px;margin:0 auto;">' +
                '<tr><th class="text-left">Fragmentos indexados</th><td><b>' + res.antes + '</b> → <b class="text-success">' + res.despues + '</b></td></tr>' +
                '<tr><th class="text-left">Documentos procesados</th><td>' + res.documentos + '</td></tr>' +
                '<tr><th class="text-left">Tipo de índice</th><td>' + tipo + '</td></tr>' +
                '<tr><th class="text-left">Actualizado</th><td>' + (res.actualizado || '—') + '</td></tr>' +
                '</table>' +
                '<p class="text-muted mt-3 mb-0" style="font-size:.8rem;">El chat ya está usando este conocimiento.</p>' +
                '</div>');
            btn.hide();
            $('#modalConstruir .btn-danger')
                .html('<i class="fas fa-sync-alt"></i> Cerrar y actualizar')
                .removeClass('btn-danger').addClass('btn-success')
                .off('click').on('click', function () { location.reload(); });
        },
        error: function () {
            btn.prop('disabled', false).html('<i class="fas fa-cogs"></i> Construir ahora');
            $('#modalConstruirCuerpo').prepend(
                '<div class="alert alert-danger py-2" style="font-size:.82rem;">Error de conexión.</div>');
        }
    });
});

function construirTodos() {
    Swal.fire({
        title: '¿Construir TODOS los RAGs pendientes?',
        text: 'Se procesa cada aseguradora: catálogo de coberturas/deducibles + comparativa ' +
            '+ PDFs subidos. Índice de texto gratis (semántica si hay key heredable). Puede tardar minutos.',
        type: 'question',
        showCancelButton: true,
        confirmButtonText: 'Sí, construir todos',
        cancelButtonText: 'Cancelar',
    }).then(function (result) {
        if (!result.value) return;
        var btn = $('#btnConstruirTodos');
        btn.html('<i class="fa fa-spinner fa-spin mr-2"></i> Construyendo…');
        $.ajax({
            type: 'POST', url: window.location.pathname, timeout: 600000,
            data: {
                'action': 'construir_todos',
                'csrfmiddlewaretoken': $('input[name=csrfmiddlewaretoken]').val()
            },
            dataType: 'json',
            success: function (data) {
                var res = Array.isArray(data) ? data[0] : data;
                if (res.reload) {
                    location.reload();
                } else {
                    btn.html('<i class="fas fa-cogs mr-2"></i> Construir TODOS los pendientes');
                    mensajeWarning(res.message);
                }
            },
            error: function () {
                btn.html('<i class="fas fa-cogs mr-2"></i> Construir TODOS los pendientes');
                mensajeWarning('Error de conexión construyendo los RAGs.');
            }
        });
    });
}

function checkTika() {
    var btn = $('#btnCheckTika');
    btn.html('<i class="fa fa-spinner fa-spin mr-2"></i> Consultando…');
    $.getJSON(window.location.pathname, {'action': 'check_tika'}, function (data) {
        if (data.result) {
            btn.removeClass('btn-info btn-danger').addClass('btn-success')
                .html('<i class="fas fa-check-circle mr-2"></i> Tika ACTIVO');
            alertaSuccess ? alertaSuccess(data.mensaje) : mensajeWarning(data.mensaje);
        } else {
            btn.removeClass('btn-info btn-success').addClass('btn-danger')
                .html('<i class="fas fa-times-circle mr-2"></i> Tika CAÍDO');
            mensajeWarning(data.mensaje);
        }
    }).fail(function () {
        btn.removeClass('btn-info btn-success').addClass('btn-danger')
            .html('<i class="fas fa-times-circle mr-2"></i> Tika CAÍDO');
        mensajeWarning('Error consultando el estado de Tika.');
    });
}

var _ragDocumentosId = null;

function documentosModal(id, nombre) {
    _ragDocumentosId = id;
    pantallaespera();
    $.ajax({
        type: "GET",
        url: window.location.pathname,
        data: {'action': 'documentos', 'id': id},
        success: function (data) {
            setTimeout($.unblockUI, 1);
            if (data.result === true) {
                $('#modalDocsNombre').html('Documentos — ' + nombre);
                $('.cuerpoDocumentos').html(data.data);
                new bootstrap.Modal(document.getElementById('modalDocumentos'), {backdrop: 'static'}).show();
                bindFormDocumento();
            } else {
                mensajeWarning(data.message);
            }
        },
        error: function () {
            setTimeout($.unblockUI, 1);
            mensajeWarning("Error de conexión.");
        },
        dataType: "json"
    });
}

function bindFormDocumento() {
    $('#formDocumentoRag').off('submit').on('submit', function (e) {
        e.preventDefault();
        var formData = new FormData(this);
        pantallaespera();
        $.ajax({
            type: "POST",
            url: window.location.pathname,
            data: formData,
            processData: false,
            contentType: false,
            success: function (data) {
                setTimeout($.unblockUI, 1);
                var res = Array.isArray(data) ? data[0] : data;
                if (res.error) {
                    mensajeWarning(res.message || 'Revise los datos del documento.');
                } else {
                    documentosModal(_ragDocumentosId, $('#modalDocsNombre').text().replace('Documentos — ', ''));
                }
            },
            error: function () {
                setTimeout($.unblockUI, 1);
                mensajeWarning("Error de conexión.");
            },
            dataType: "json"
        });
    });
}

function eliminarDocumento(id) {
    if (!confirm('¿Eliminar este documento? Recuerde reconstruir el RAG después.')) return;
    $.post(window.location.pathname, {
        'action': 'delete_documento',
        'id': id,
        'csrfmiddlewaretoken': $('input[name=csrfmiddlewaretoken]').val()
    }, function () {
        documentosModal(_ragDocumentosId, $('#modalDocsNombre').text().replace('Documentos — ', ''));
    }, "json");
}


var _ragProbarId = null;

function probarRag(id, nombre) {
    _ragProbarId = id;
    pantallaespera();
    $.getJSON(window.location.pathname, {'action': 'probar', 'id': id}, function (data) {
        setTimeout($.unblockUI, 1);
        if (!data.result) {
            mensajeWarning(data.message || 'No se pudo abrir la prueba.');
            return;
        }
        $('#modalProbarRagTitulo').text('Probar conocimiento — ' + nombre);
        $('#modalProbarRagCuerpo').html(data.data);
        new bootstrap.Modal(document.getElementById('modalProbarRag'), {backdrop: 'static'}).show();
    }).fail(function () {
        setTimeout($.unblockUI, 1);
        mensajeWarning('Error de conexión.');
    });
}

function _escaparRag(texto) {
    return $('<div>').text(texto === null || texto === undefined ? '' : texto).html();
}

function _numeroRag(valor) {
    return new Intl.NumberFormat('es-EC').format(valor || 0);
}

function _pintarPruebaRag(res) {
    if (res.error) {
        return '<div class="alert alert-danger py-2" style="font-size:.82rem;">' +
            _escaparRag(res.message) + '</div>';
    }
    if (res.sin_fragmentos) {
        return '<div class="alert alert-warning py-2" style="font-size:.82rem;">' +
            _escaparRag(res.message) + '</div>';
    }
    var chips =
        '<span class="badge bg-secondary">' + _escaparRag(res.proveedor + ' · ' + res.modelo) + '</span> ' +
        '<span class="badge bg-dark">entrada ' + _numeroRag(res.tokens_entrada) + ' · salida ' +
        _numeroRag(res.tokens_salida) + ' · total ' + _numeroRag(res.tokens_total) + '</span> ' +
        '<span class="badge bg-success">$' + _escaparRag(res.costo) + '</span> ' +
        '<span class="badge bg-info text-dark">' + _numeroRag(res.latencia_ms) + ' ms (RAG ' +
        _numeroRag(res.latencia_rag_ms) + ' ms)</span> ' +
        '<span class="badge bg-light text-dark border">' + _escaparRag(res.motor_rag) + '</span> ' +
        '<span class="badge bg-light text-dark border">' + res.fragmentos.length + ' fragmento(s)</span> ' +
        '<span class="badge bg-light text-dark border">key: ' + _escaparRag(res.credencial) + '</span>';
    if (res.tokens_cacheados) {
        chips += ' <span class="badge bg-light text-dark border">cacheados ' + _numeroRag(res.tokens_cacheados) + '</span>';
    }
    if (res.tokens_estimados) {
        chips += ' <span class="badge bg-warning text-dark">tokens estimados</span>';
    }
    var aviso = res.truncada
        ? '<div class="alert alert-warning py-2 mb-2" style="font-size:.78rem;">El modelo cortó la ' +
          'respuesta al llegar al tope de salida. Suba <b>Máx tokens de respuesta</b> en la ' +
          'configuración de IA del bróker si esto se repite.</div>'
        : '';
    var frags = '';
    for (var i = 0; i < res.fragmentos.length; i++) {
        frags += '<div style="background:#fff;border:1px solid #eef2f7;border-radius:4px;padding:8px;margin-bottom:6px;">' +
            '<pre style="font-family:var(--bs-font-sans-serif);font-size:.74rem;line-height:1.45;white-space:pre-wrap;margin:0;">' +
            _escaparRag(res.fragmentos[i]) + '</pre></div>';
    }
    var prompt = res.prompt_sistema
        ? '<details class="mt-2"><summary style="cursor:pointer;color:#0d6efd;font-size:.74rem;">' +
          'Prompt de sistema que se ejecutó (' + _numeroRag(res.prompt_sistema.length) + ' caracteres)</summary>' +
          '<pre style="font-family:var(--bs-font-sans-serif);font-size:.72rem;line-height:1.45;' +
          'white-space:pre-wrap;margin:.3rem 0 0;max-height:260px;overflow:auto;background:#fff;' +
          'border:1px solid #e2e8f0;border-radius:4px;padding:.4rem;" tabindex="0">' +
          _escaparRag(res.prompt_sistema) + '</pre></details>'
        : '';
    return '' +
        '<div class="mb-2" style="display:flex;flex-wrap:wrap;gap:6px;font-size:.72rem;">' + chips + '</div>' +
        aviso +
        '<div class="card mb-3"><div class="card-body py-2">' +
        '<div class="text-muted mb-1" style="font-size:.72rem;">RESPUESTA DEL ASISTENTE</div>' +
        '<pre style="font-family:var(--bs-font-sans-serif);font-size:.84rem;line-height:1.5;white-space:pre-wrap;margin:0;">' +
        _escaparRag(res.respuesta) + '</pre>' +
        '</div></div>' +
        '<div class="text-muted mb-1" style="font-size:.72rem;" id="tituloFragmentosRag">FRAGMENTOS QUE VIAJARON AL MODELO</div>' +
        '<div tabindex="0" aria-labelledby="tituloFragmentosRag" style="max-height:320px;overflow:auto;border:1px solid #e2e8f0;border-radius:6px;padding:8px;background:#f8f9fa;">' +
        frags + '</div>' +
        prompt +
        '<p class="text-muted mt-2 mb-0" style="font-size:.72rem;">Consumo registrado en ' +
        '<b>Consumo y gasto</b> y el hilo en <b>Conversaciones</b> (#' + res.conversacion_id + ').</p>';
}

$(document).on('click', '#btnPreguntarRag', function () {
    var btn = $(this), pregunta = $.trim($('#preguntaRag').val());
    if (!pregunta) {
        mensajeWarning('Escriba una pregunta.');
        return;
    }
    btn.prop('disabled', true).html('<span class="spinner-border spinner-border-sm me-2"></span>Preguntando…');
    $('#respuestaRag').html('');
    $.ajax({
        type: 'POST',
        url: window.location.pathname,
        data: {
            'action': 'probar',
            'id': _ragProbarId,
            'pregunta': pregunta,
            'csrfmiddlewaretoken': $('input[name=csrfmiddlewaretoken]').val()
        },
        dataType: 'json',
        success: function (data) {
            var res = Array.isArray(data) ? data[0] : data;
            $('#respuestaRag').html(_pintarPruebaRag(res));
        },
        error: function () {
            $('#respuestaRag').html('<div class="alert alert-danger py-2" style="font-size:.82rem;">Error de conexión.</div>');
        },
        complete: function () {
            btn.prop('disabled', false).html('<i class="fas fa-paper-plane me-2"></i>Preguntar');
        }
    });
});

$(document).on('shown.bs.modal', '#modalProbarRag', function () {
    $('#preguntaRag').trigger('focus');
});

$(document).on('keypress', '#preguntaRag', function (e) {
    if (e.which === 13) {
        e.preventDefault();
        $('#btnPreguntarRag').click();
    }
});
