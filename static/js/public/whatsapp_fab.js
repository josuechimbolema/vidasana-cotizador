(function () {
    var widget = document.getElementById('waWidget');
    var nube = document.getElementById('waNube');
    var cerrar = document.getElementById('waNubeCerrar');
    if (!widget || !nube) return;

    var CLAVE = 'wa_nube_cerrada';
    var DEMORA = 4000;
    var interactuado = false;

    try {
        if (sessionStorage.getItem(CLAVE) === '1') return;
    } catch (e) {
    }

    function sonar() {
        if (!interactuado) return;
        var Audio = window.AudioContext || window.webkitAudioContext;
        if (!Audio) return;
        try {
            var ctx = new Audio();
            var ahora = ctx.currentTime;
            [880, 1174.66].forEach(function (hz, i) {
                var osc = ctx.createOscillator();
                var vol = ctx.createGain();
                osc.type = 'sine';
                osc.frequency.value = hz;
                var inicio = ahora + i * 0.13;
                vol.gain.setValueAtTime(0, inicio);
                vol.gain.linearRampToValueAtTime(0.06, inicio + 0.02);
                vol.gain.exponentialRampToValueAtTime(0.0001, inicio + 0.28);
                osc.connect(vol);
                vol.connect(ctx.destination);
                osc.start(inicio);
                osc.stop(inicio + 0.3);
            });
            setTimeout(function () {
                try { ctx.close(); } catch (e) {}
            }, 900);
        } catch (e) {
        }
    }

    function mostrar() {
        nube.hidden = false;
        requestAnimationFrame(function () { nube.classList.add('is-open'); });
        sonar();
    }

    function ocultar() {
        nube.classList.remove('is-open');
        setTimeout(function () { nube.hidden = true; }, 250);
        try { sessionStorage.setItem(CLAVE, '1'); } catch (e) {}
    }

    ['pointerdown', 'keydown', 'scroll'].forEach(function (evento) {
        window.addEventListener(evento, function () { interactuado = true; },
            {once: true, passive: true});
    });

    if (cerrar) {
        cerrar.addEventListener('click', function (e) {
            e.preventDefault();
            e.stopPropagation();
            ocultar();
        });
    }

    widget.querySelector('.wa-fab').addEventListener('click', ocultar);

    setTimeout(mostrar, DEMORA);
})();
