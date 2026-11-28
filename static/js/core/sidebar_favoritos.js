(function () {
    var menu = document.getElementById('sidebarMenu');
    if (!menu) {
        return;
    }
    menu.addEventListener('click', function (evento) {
        var boton = evento.target.closest('.sb-fav');
        if (!boton || boton.disabled) {
            return;
        }
        evento.preventDefault();
        evento.stopPropagation();
        boton.disabled = true;
        var datos = new FormData();
        datos.append('csrfmiddlewaretoken', menu.dataset.csrf || '');
        datos.append('action', 'favorito');
        datos.append('id', boton.dataset.modulo);
        fetch('/panel/', {method: 'POST', body: datos, credentials: 'same-origin'})
            .then(function (respuesta) {
                return respuesta.json();
            })
            .then(function (data) {
                var r = (data && data[0]) || {};
                if (r.error) {
                    boton.disabled = false;
                    if (window.mensajeWarning) {
                        mensajeWarning(r.message || 'No se pudo guardar.');
                    }
                    return;
                }
                location.reload();
            })
            .catch(function () {
                boton.disabled = false;
                if (window.mensajeWarning) {
                    mensajeWarning('Error en el servidor');
                }
            });
    });
})();
