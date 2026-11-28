(function () {
    var capa = null;
    var elTitulo = null;
    var elFrase = null;
    var rotacion = null;

    function construir() {
        if (capa) return capa;
        capa = document.createElement('div');
        capa.className = 'bloqueo-am';
        capa.setAttribute('role', 'status');
        capa.setAttribute('aria-live', 'polite');
        capa.setAttribute('aria-hidden', 'true');
        capa.innerHTML =
            '<div class="bloqueo-am-card">' +
            '<div class="bloqueo-am-icono"><i class="fas fa-shield-heart"></i></div>' +
            '<h4 class="bloqueo-am-titulo"></h4>' +
            '<p class="bloqueo-am-frase"></p>' +
            '<div class="bloqueo-am-barra"></div>' +
            '</div>';
        document.body.appendChild(capa);
        elTitulo = capa.querySelector('.bloqueo-am-titulo');
        elFrase = capa.querySelector('.bloqueo-am-frase');
        return capa;
    }

    function detenerRotacion() {
        if (rotacion) {
            clearInterval(rotacion);
            rotacion = null;
        }
    }

    function bloquearPantalla(titulo, frases) {
        construir();
        detenerRotacion();

        var lista = [];
        if (typeof frases === 'string') {
            lista = [frases];
        } else if (Array.isArray(frases)) {
            lista = frases.filter(function (f) { return f; });
        }

        elTitulo.textContent = titulo || 'Estamos procesando su solicitud';
        elFrase.textContent = lista.length ? lista[0] : 'Un momento, por favor…';

        capa.classList.add('is-open');
        capa.setAttribute('aria-hidden', 'false');
        document.body.style.overflow = 'hidden';

        if (lista.length > 1) {
            var i = 0;
            rotacion = setInterval(function () {
                i = (i + 1) % lista.length;
                elFrase.classList.add('is-cambiando');
                setTimeout(function () {
                    elFrase.textContent = lista[i];
                    elFrase.classList.remove('is-cambiando');
                }, 250);
            }, 2600);
        }
    }

    function desbloquearPantalla() {
        detenerRotacion();
        if (!capa) return;
        capa.classList.remove('is-open');
        capa.setAttribute('aria-hidden', 'true');
        document.body.style.overflow = '';
    }

    window.bloquearPantalla = bloquearPantalla;
    window.desbloquearPantalla = desbloquearPantalla;

    window.bloquearProcesando = function (mensaje, submensaje) {
        bloquearPantalla(mensaje, submensaje);
    };
    window.bloquearConFrases = function (titulo, frases) {
        bloquearPantalla(titulo, frases);
    };
    window.desbloquear = desbloquearPantalla;
})();
