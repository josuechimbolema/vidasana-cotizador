function verDetalleConsumo(pk) {
    var cuerpo = document.getElementById('tablaDetalleConsumo');
    var meta = document.getElementById('preMetadatos');
    cuerpo.innerHTML = '<tbody><tr><td class="text-muted">Cargando…</td></tr></tbody>';
    meta.textContent = '';

    $.getJSON(window.location.pathname, {action: 'detalle', id: pk}, function (data) {
        if (!data.result) {
            cuerpo.innerHTML = '<tbody><tr><td class="text-danger">' +
                escapar(data.message || 'No se pudo cargar el detalle.') + '</td></tr></tbody>';
            return;
        }
        var d = data.detalle;
        var filas = [
            ['Tenant', d.empresa],
            ['Fecha', d.fecha],
            ['Origen', d.origen],
            ['Proveedor', d.proveedor],
            ['Modelo', d.modelo],
            ['Tokens entrada', d.tokens_entrada],
            ['Tokens salida', d.tokens_salida],
            ['Tokens total', d.tokens_total],
            ['Costo USD', '$' + d.costo_usd]
        ];
        var html = '<tbody>';
        filas.forEach(function (f) {
            html += '<tr><th style="width:38%">' + escapar(f[0]) + '</th><td>' +
                escapar(String(f[1] === null || f[1] === undefined ? '—' : f[1])) + '</td></tr>';
        });
        cuerpo.innerHTML = html + '</tbody>';
        meta.textContent = d.metadatos || '{}';
        bootstrap.Modal.getOrCreateInstance(
            document.getElementById('modalDetalleConsumo')).show();
    }).fail(function () {
        cuerpo.innerHTML = '<tbody><tr><td class="text-danger">Error de conexión.</td></tr></tbody>';
    });
}

function escapar(texto) {
    var d = document.createElement('div');
    d.textContent = texto === null || texto === undefined ? '' : texto;
    return d.innerHTML;
}

$(function () {
    var chk = document.getElementById('chkAutoRefresh');
    if (!chk) return;

    var CLAVE = 'ia_consumo_auto_refresh';
    var temporizador = null;

    function aplicar() {
        if (temporizador) {
            clearInterval(temporizador);
            temporizador = null;
        }
        if (chk.checked) {
            temporizador = setInterval(function () {
                window.location.reload();
            }, 30000);
        }
        try {
            localStorage.setItem(CLAVE, chk.checked ? '1' : '0');
        } catch (e) {
        }
    }

    try {
        chk.checked = localStorage.getItem(CLAVE) === '1';
    } catch (e) {
    }
    chk.addEventListener('change', aplicar);
    aplicar();
});
