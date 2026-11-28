/* Imagen del asistente de Vida Sana Live. Dos estilos, a elegir en la
   configuración global:
   - asistente / asistente_hombre: asistente de salud ilustrada (SVG), mujer u
     hombre, que habla, escucha y piensa.
   - esfera:    esfera de conocimiento (canvas) con partículas que, al pensar,
                se conectan como una red.
   - orbe:      disco con degradado (cian → magenta por defecto) y siete barras
                que respiran en reposo, siguen la voz al escuchar y al hablar, y
                barren mientras piensa. Colores: opciones.orbe = {desde, hasta}.
   Ambos comparten el anillo que se llena al detectar el fin de habla, las
   partículas en órbita de "pensando" y la burbuja con el ícono de lo que se
   está consultando.

   var av = VidaSanaAvatar(contenedor, {estilo: 'asistente'});
   av.pintar(estado, {nivel, cierre, detalle, herramienta});   // en cada cuadro
   av.cambiarEstilo('esfera');
   Además de parpadear, los ojos de la asistente siguen al mouse (o al último
   toque) y vuelven al frente cuando el puntero se queda quieto. */
(function () {
    'use strict';

    var CIRCUNFERENCIA = 2 * Math.PI * 112;
    // Biblioteca versionada (catálogo en ia/voz/avatares.py): 'familia@versión';
    // sin '@' es la versión 1. Una versión nueva se suma, no reemplaza.
    var VERSIONES = {asistente: [1], asistente_hombre: [1], esfera: [1], orbe: [1, 2]};
    function resolverEstilo(valor) {
        var partes = String(valor || '').split('@'), familia = partes[0], version = Number(partes[1] || 1);
        if (!VERSIONES[familia]) return {familia: 'asistente', version: 1, valor: 'asistente'};
        if (VERSIONES[familia].indexOf(version) < 0) version = VERSIONES[familia][VERSIONES[familia].length - 1];
        return {familia: familia, version: version, valor: version > 1 ? familia + '@' + version : familia};
    }
    // Barras del orbe: altura base, ganancia y qué banda de la voz siguen (0 graves · 1 medios · 2 agudos).
    var BARRAS_ORBE = [[48, .55, 2], [66, .7, 1], [86, .9, 1], [100, 1, 0], [84, .88, 1], [64, .72, 1], [50, .55, 2]];
    // Orbe v2 (de marca): cinco barras más anchas.
    var BARRAS_ORBE_V2 = [[56, .62, 2], [82, .88, 1], [100, 1, 0], [82, .88, 1], [56, .62, 2]];

    var TEXTOS = {
        apagado: 'Toca «Hablar» para empezar',
        reposo: 'Te escucho cuando quieras',
        escuchando: 'Te escucho…',
        cerrando: 'Te sigo escuchando…',
        entendido: 'Entendido',
        procesando: 'Un momento…',
        hablando: 'Te estoy respondiendo'
    };

    var ICONO_HERRAMIENTA = {
        resumen_cotizacion: 'fa-file-medical',
        precio_plan: 'fa-dollar-sign',
        coberturas_plan: 'fa-shield-heart',
        buscar_conocimiento: 'fa-book-medical',
        mostrar_contacto_asesor: 'fa-user-tie'
    };

    var ANILLOS = '' +
        '<svg class="vsa-anillos" viewBox="0 0 240 240" aria-hidden="true">' +
        '  <circle class="vsa-anillo-base" cx="120" cy="120" r="112"/>' +
        '  <circle class="vsa-anillo-pulso" cx="120" cy="120" r="112"/>' +
        '  <circle class="vsa-anillo-cierre" cx="120" cy="120" r="112" transform="rotate(-90 120 120)"/>' +
        '  <g class="vsa-orbita vsa-orbita-1"><circle cx="120" cy="8" r="4.5"/><circle cx="232" cy="120" r="3"/><circle cx="120" cy="232" r="3.8"/></g>' +
        '  <g class="vsa-orbita vsa-orbita-2"><circle cx="40.8" cy="40.8" r="2.6"/><circle cx="199.2" cy="199.2" r="3.4"/><circle cx="199.2" cy="40.8" r="2.2"/></g>' +
        '</svg>';

    /* Personaje de salud: cuerpo, cara, ojos, boca y auricular son comunes (la
       animación los busca por clase); cambian el cabello, las cejas y la barba. */
    var RASGOS = {
        mujer: {
            // Cabello suelto hasta los hombros (el moño se veía serio).
            cabelloAtras: '<path d="M68 112 C62 58 96 44 122 44 C150 44 178 60 172 112 C172 140 178 160 186 176 C168 182 152 176 146 164 L94 164 C88 176 72 182 54 176 C62 160 68 140 68 112 Z" fill="#4A3226"/>',
            cara: '<ellipse cx="120" cy="110" rx="44" ry="50" fill="#F2C7A5"/>',
            cuello: '<rect x="108" y="146" width="24" height="32" rx="10" fill="#E3AE88"/>',
            cabelloFrente: '<path d="M75 106 C74 66 104 50 132 54 C154 57 168 74 166 104 C160 88 150 78 136 74 C124 84 104 92 82 96 C79 99 77 102 75 106 Z" fill="#4A3226"/>',
            cejas: '<path class="vsa-ceja-i" d="M95 92 Q105 85 114 90"/><path class="vsa-ceja-d" d="M126 90 Q135 85 145 92"/>',
            grosorCejas: 3, rubor: '.55', barba: '',
            aretes: '<circle cx="76" cy="126" r="3.2" fill="#F2C94C"/><circle cx="164" cy="126" r="3.2" fill="#F2C94C"/>',
            // Blusa blanca con escote en V y un collar fino.
            prenda: '<path d="M101 175 L120 214 L139 175 Z" fill="#FFFFFF"/>',
            detalle: '<path d="M108 178 Q120 196 132 178" fill="none" stroke="#E2B955" stroke-width="1.8"/><circle cx="120" cy="190" r="2.4" fill="#E2B955"/>'
        },
        hombre: {
            // Corte corto moderno: volumen arriba, raya al costado y patillas
            // cortas. Sin barba: la sombra oscurecía la cara y se veía sucio.
            cabelloAtras: '<path d="M76 106 C70 70 92 46 122 45 C152 44 172 66 166 106 L160 104 C158 86 146 72 124 71 C102 70 88 82 84 98 C82 101 80 104 79 107 Z" fill="#33251E"/>',
            cara: '<path d="M79 100 C79 73 97 59 120 59 C143 59 161 73 161 100 L161 116 C161 141 146 160 120 162 C94 160 79 141 79 116 Z" fill="#EDC19F"/>',
            cuello: '<path d="M107 148 H133 V180 C133 184 128 186 120 186 C112 186 107 184 107 180 Z" fill="#DDA882"/>',
            cabelloFrente: '<path d="M78 104 C74 76 90 53 118 48 C142 44 163 56 166 82 C167 91 165 99 162 106 C159 93 152 83 140 79 C126 75 108 77 97 84 C89 89 83 96 79 104 Z" fill="#3B2B22"/>' +
                '<path d="M106 50 C101 58 99 67 100 77" fill="none" stroke="#2A1E18" stroke-width="1.6" stroke-linecap="round" opacity=".6"/>' +
                '<path d="M112 55 C126 49 144 52 156 63" fill="none" stroke="#6A4F3E" stroke-width="3" stroke-linecap="round" opacity=".5"/>',
            cejas: '<path class="vsa-ceja-i" d="M93 93 Q104 86 115 90"/><path class="vsa-ceja-d" d="M125 90 Q136 86 147 93"/>',
            grosorCejas: 4.4, rubor: '.22', aretes: '',
            // Camisa blanca, cuello y corbata.
            prenda: '<path d="M100 175 L120 222 L140 175 Z" fill="#FFFFFF"/>',
            detalle: '<path d="M103 173 L113 190 L120 178 Z M137 173 L127 190 L120 178 Z" fill="#EEF2F7" stroke="#D5DCE6" stroke-width="1"/>' +
                '<path d="M115.5 179 H124.5 L122.5 186 H117.5 Z" fill="#0B7F65"/>' +
                '<path d="M117.5 186 H122.5 L126 213 L120 221 L114 213 Z" fill="#0E9F7E"/>',
            barba: ''
        }
    };

    function personaje(genero) {
        var r = RASGOS[genero] || RASGOS.mujer;
        return '' +
        '<svg class="vsa-personaje" viewBox="0 0 240 240" role="img" aria-label="Asesor comercial">' +
        '  <defs><clipPath id="vsaCirculo"><circle cx="120" cy="120" r="104"/></clipPath>' +
        '  <radialGradient id="vsaFondo" cx="50%" cy="35%" r="70%"><stop offset="0" stop-color="#FFF6EC"/><stop offset="1" stop-color="#D6E8F7"/></radialGradient></defs>' +
        '  <g clip-path="url(#vsaCirculo)">' +
        '    <rect width="240" height="240" fill="url(#vsaFondo)"/>' +
        '    <g class="vsa-cuerpo">' +
        // Asesor comercial (no médico): saco azul marino, solapas y credencial de la empresa.
        '      <path d="M34 250 C36 196 76 174 120 174 C164 174 204 196 206 250 Z" fill="#3F7CC0"/>' +
        r.prenda +
        '      <path d="M100 175 L86 186 L106 216 L120 224 Z" fill="#5391D2"/>' +
        '      <path d="M140 175 L154 186 L134 216 L120 224 Z" fill="#5391D2"/>' +
        r.cuello + r.detalle +
        '      <rect x="148" y="203" width="30" height="13" rx="3" fill="#FFFFFF"/>' +
        '      <rect x="152" y="207" width="4" height="5" rx="1" fill="#0E9F7E"/>' +
        '      <path d="M159 208 H174 M159 211.5 H169" stroke="#9AA9BB" stroke-width="1.6" stroke-linecap="round"/>' +
        '    </g>' +
        '    <g class="vsa-cabeza">' +
        r.cabelloAtras +
        '      <ellipse cx="76" cy="112" rx="8" ry="11" fill="#E8B892"/>' +
        '      <ellipse cx="164" cy="112" rx="8" ry="11" fill="#E8B892"/>' +
        r.cara +
        r.barba + r.cabelloFrente + (r.aretes || '') +
        '      <g class="vsa-cejas" stroke="#3B2A22" stroke-width="' + r.grosorCejas + '" stroke-linecap="round" fill="none">' + r.cejas + '</g>' +
        '      <g class="vsa-ojos"><g class="vsa-mirada">' +
        '        <g class="vsa-ojo"><ellipse cx="105" cy="108" rx="6" ry="7" fill="#2B2A33"/><circle cx="107.3" cy="105.5" r="2.2" fill="#FFFFFF"/><circle cx="103.2" cy="110.5" r="1" fill="#FFFFFF" opacity=".8"/></g>' +
        '        <g class="vsa-ojo"><ellipse cx="135" cy="108" rx="6" ry="7" fill="#2B2A33"/><circle cx="137.3" cy="105.5" r="2.2" fill="#FFFFFF"/><circle cx="133.2" cy="110.5" r="1" fill="#FFFFFF" opacity=".8"/></g>' +
        '      </g></g>' +
        '      <ellipse cx="95" cy="126" rx="7" ry="4" fill="#EE9A9A" opacity="' + r.rubor + '"/>' +
        '      <ellipse cx="145" cy="126" rx="7" ry="4" fill="#EE9A9A" opacity="' + r.rubor + '"/>' +
        '      <path d="M120 113 Q116 123 121 125" fill="none" stroke="#D29A76" stroke-width="2" stroke-linecap="round"/>' +
        '      <g transform="translate(120 138)">' +
        '        <ellipse class="vsa-boca" cx="0" cy="0" rx="9" ry="1" fill="#7A2E3A"/>' +
        // Sonrisa abierta con dientes: la expresión de reposo es de bienvenida.
        '        <g class="vsa-sonrisa"><path d="M-13 -2 Q0 13 13 -2 Q0 1 -13 -2 Z" fill="#9B3B4A"/>' +
        '          <path d="M-10.5 -1.2 Q0 1.6 10.5 -1.2 L9.2 1.6 Q0 4 -9.2 1.6 Z" fill="#FFFFFF"/></g>' +
        '      </g>' +
        '      <path d="M70 110 C70 52 170 52 170 110" fill="none" stroke="#5B6F82" stroke-width="4" stroke-linecap="round"/>' +
        '      <rect x="64" y="101" width="12" height="20" rx="6" fill="#5B6F82"/>' +
        '      <path d="M70 120 C74 142 92 150 104 148" fill="none" stroke="#5B6F82" stroke-width="2.6" stroke-linecap="round"/>' +
        '      <circle class="vsa-mic" cx="105" cy="148" r="4.5"/>' +
        '    </g>' +
        '    <g class="vsa-idea"><circle cx="150" cy="44" r="5"/><circle cx="165" cy="37" r="5"/><circle cx="180" cy="44" r="5"/></g>' +
        '  </g>' +
        '</svg>';
    }

    var PENSANDO = '' +
        '<div class="vsa-pensando" aria-hidden="true"><i class="fas fa-lightbulb"></i>' +
        '<span class="vsa-puntos"><span></span><span></span><span></span></span></div>';

    /* ── Esfera de conocimiento (canvas) ──────────────────────────────
       Orbe fluido: el borde ondula con la voz, tres manchas de color se
       mueven por dentro y un brillo de vidrio le da volumen.
       - escuchando: anillos que salen hacia afuera con tu voz.
       - procesando: gira más rápido y orbitan destellos (está pensando).
       - hablando: el borde late con el volumen de su voz.
       - apagado: gris y quieto. */
    var PALETA = {
        apagado:    [[148, 163, 175], [176, 188, 197], [120, 136, 150]],
        reposo:     [[14, 159, 126], [56, 189, 248], [94, 234, 212]],
        escuchando: [[34, 197, 139], [45, 212, 191], [132, 204, 22]],
        cerrando:   [[34, 197, 139], [45, 212, 191], [132, 204, 22]],
        entendido:  [[14, 159, 126], [56, 189, 248], [94, 234, 212]],
        procesando: [[59, 130, 246], [139, 92, 246], [14, 165, 233]],
        hablando:   [[14, 159, 126], [6, 182, 212], [59, 130, 246]]
    };

    function Esfera(canvas) {
        var ctx = canvas.getContext('2d');
        var colores = PALETA.reposo.map(function (c) { return c.slice(); });
        var energia = 0;          // nivel suavizado (voz)
        var giro = 0;             // fase acumulada: más rápida al pensar
        var anillos = [];         // ondas al escuchar
        var ultimoAnillo = 0;

        function rgba(c, a) { return 'rgba(' + Math.round(c[0]) + ',' + Math.round(c[1]) + ',' + Math.round(c[2]) + ',' + a + ')'; }

        function borde(radio, t, amplitud) {
            ctx.beginPath();
            for (var i = 0; i <= 96; i++) {
                var th = i / 96 * Math.PI * 2;
                var r = radio * (1 + amplitud * (0.55 * Math.sin(3 * th + t * 1.7) +
                                                 0.30 * Math.sin(5 * th - t * 2.3) +
                                                 0.15 * Math.sin(8 * th + t * 3.1)));
                var x = 120 + Math.cos(th) * r, y = 120 + Math.sin(th) * r;
                if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
            }
            ctx.closePath();
        }

        return function dibujar(estado, nivel) {
            var t = performance.now() / 1000;
            var escala = canvas.width / 240;
            var destino = PALETA[estado] || PALETA.reposo;
            colores.forEach(function (c, n) { for (var k = 0; k < 3; k++) c[k] += (destino[n][k] - c[k]) * 0.06; });
            var apagado = estado === 'apagado', pensando = estado === 'procesando';
            var voz = (estado === 'hablando' || estado === 'escuchando' || estado === 'cerrando') ? (nivel || 0) : 0;
            energia += (voz - energia) * 0.25;
            giro += (apagado ? 0.002 : (pensando ? 0.045 : 0.012));

            ctx.setTransform(escala, 0, 0, escala, 0, 0);
            ctx.clearRect(0, 0, 240, 240);
            var radio = 66 + energia * 10 + (apagado ? 0 : Math.sin(t * 1.3) * 1.5);
            var amplitud = apagado ? 0.004 : 0.016 + energia * 0.035 + (pensando ? 0.01 : 0);

            // Halo exterior del color principal.
            var halo = ctx.createRadialGradient(120, 120, radio * 0.8, 120, 120, radio * 1.6);
            halo.addColorStop(0, rgba(colores[0], apagado ? 0.12 : 0.28 + energia * 0.25));
            halo.addColorStop(1, rgba(colores[0], 0));
            ctx.fillStyle = halo;
            ctx.beginPath(); ctx.arc(120, 120, radio * 1.6, 0, Math.PI * 2); ctx.fill();

            // Escuchando: una onda nueva cada tanto, más seguida con más voz.
            if (!apagado && (estado === 'escuchando' || estado === 'cerrando') && t - ultimoAnillo > 0.9 - energia * 0.5) {
                anillos.push({r: radio, a: 0.5}); ultimoAnillo = t;
            }
            anillos = anillos.filter(function (o) { return o.a > 0.02; });
            anillos.forEach(function (o) {
                o.r += 0.9; o.a *= 0.965;
                ctx.strokeStyle = rgba(colores[1], o.a.toFixed(3)); ctx.lineWidth = 2;
                ctx.beginPath(); ctx.arc(120, 120, o.r, 0, Math.PI * 2); ctx.stroke();
            });

            // Cuerpo del orbe: base profunda + manchas de color que se mezclan.
            ctx.save();
            borde(radio, t, amplitud);
            ctx.clip();
            var base = ctx.createRadialGradient(120, 132, 10, 120, 120, radio * 1.1);
            base.addColorStop(0, rgba(colores[0], 1));
            base.addColorStop(1, apagado ? '#5B6B78' : '#123E57');
            ctx.fillStyle = base;
            ctx.fillRect(0, 0, 240, 240);
            ctx.globalCompositeOperation = 'lighter';
            for (var n = 0; n < 3; n++) {
                var fase = giro * (1 + n * 0.35) + n * 2.1;
                var mx = 120 + Math.cos(fase) * radio * 0.42, my = 120 + Math.sin(fase * 1.3) * radio * 0.38;
                var mancha = ctx.createRadialGradient(mx, my, 2, mx, my, radio * (0.75 + energia * 0.2));
                mancha.addColorStop(0, rgba(colores[n], apagado ? 0.16 : 0.7));
                mancha.addColorStop(1, rgba(colores[n], 0));
                ctx.fillStyle = mancha;
                ctx.fillRect(0, 0, 240, 240);
            }
            ctx.globalCompositeOperation = 'source-over';
            // Brillo de vidrio arriba a la izquierda.
            var brillo = ctx.createRadialGradient(96, 88, 2, 96, 88, radio * 0.75);
            brillo.addColorStop(0, 'rgba(255,255,255,' + (apagado ? '.3' : '.5') + ')');
            brillo.addColorStop(1, 'rgba(255,255,255,0)');
            ctx.fillStyle = brillo;
            ctx.fillRect(0, 0, 240, 240);
            ctx.restore();

            // Borde luminoso fino.
            borde(radio, t, amplitud);
            ctx.strokeStyle = 'rgba(255,255,255,' + (apagado ? 0.25 : 0.45) + ')';
            ctx.lineWidth = 1.2;
            ctx.stroke();

            // Pensando: tres destellos orbitan el orbe.
            if (pensando) {
                for (var d = 0; d < 3; d++) {
                    var ang = t * 2.4 + d * (Math.PI * 2 / 3);
                    var ox = 120 + Math.cos(ang) * (radio + 14), oy = 120 + Math.sin(ang) * (radio + 14);
                    var chispa = ctx.createRadialGradient(ox, oy, 0, ox, oy, 7);
                    chispa.addColorStop(0, 'rgba(255,255,255,.95)');
                    chispa.addColorStop(1, rgba(colores[1], 0));
                    ctx.fillStyle = chispa;
                    ctx.beginPath(); ctx.arc(ox, oy, 7, 0, Math.PI * 2); ctx.fill();
                }
            }
        };
    }

    /* ── Mirada que sigue al puntero ─────────────────────────────────
       Un solo par de oyentes para todos los avatares de la página: guardan
       dónde está el mouse (o el último toque) y cuándo se movió. */
    var puntero = {x: 0, y: 0, t: 0};
    var SIN_MOVIMIENTO_MS = 4000;     // quieto este tiempo: vuelve a mirar al frente
    var MAX_X = 3.4, MAX_Y = 2.6;     // cuánto se corren los ojos (unidades del SVG)
    var sinMovimiento = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    function registrarPuntero(e) {
        var p = e.touches ? e.touches[0] : e;
        if (!p) return;
        puntero.x = p.clientX; puntero.y = p.clientY; puntero.t = performance.now();
    }
    if (!sinMovimiento) {
        document.addEventListener('pointermove', registrarPuntero, {passive: true});
        document.addEventListener('touchstart', registrarPuntero, {passive: true});
    }

    function Mirada(grupo) {
        var x = 0, y = 0, centro = null, medido = 0;
        return function mirar() {
            var ahora = performance.now();
            if (!centro || ahora - medido > 500) {   // medir cada medio segundo, no en cada cuadro
                var r = grupo.getBoundingClientRect();
                centro = {x: r.left + r.width / 2, y: r.top + r.height / 2};
                medido = ahora;
            }
            var destinoX = 0, destinoY = 0;
            if (puntero.t && ahora - puntero.t < SIN_MOVIMIENTO_MS) {
                var dx = puntero.x - centro.x, dy = puntero.y - centro.y;
                var distancia = Math.sqrt(dx * dx + dy * dy) || 1;
                var fuerza = Math.min(1, distancia / 160);   // cerca del rostro se mueve menos
                destinoX = dx / distancia * MAX_X * fuerza;
                destinoY = dy / distancia * MAX_Y * fuerza;
            }
            x += (destinoX - x) * 0.14;
            y += (destinoY - y) * 0.14;
            grupo.setAttribute('transform', 'translate(' + x.toFixed(2) + ' ' + y.toFixed(2) + ')');
        };
    }

    /* ── Orbe: disco con barras que reaccionan a la voz ─────────────────── */
    function Orbe(marco, colores, version) {
        colores = colores || {};
        var v2 = version === 2, BARRAS = v2 ? BARRAS_ORBE_V2 : BARRAS_ORBE;
        marco.innerHTML = '<div class="vsa-orbe' + (v2 ? ' vsa-orbe--v2' : '') + '" role="img" aria-label="Asistente de voz">' +
            '<span class="vsa-orbe-aura"></span>' + (v2 ? '<span class="vsa-orbe-corona"></span>' : '') +
            '<span class="vsa-orbe-anillo"></span>' +
            '<span class="vsa-orbe-disco"><span class="vsa-orbe-halo"></span><span class="vsa-orbe-nucleo"></span>' +
            (v2 ? '<span class="vsa-orbe-brillo"></span>' : '') +
            '<span class="vsa-orbe-barras">' + BARRAS.map(function (b, i) {
                return '<span class="vsa-orbe-barra" style="--i:' + i + ';--h:' + b[0] + '%"></span>';
            }).join('') + '</span></span></div>';
        var orbe = marco.querySelector('.vsa-orbe');
        if (colores.desde) orbe.style.setProperty('--orbe-desde', colores.desde);
        if (colores.hasta) orbe.style.setProperty('--orbe-hasta', colores.hasta);
        var barras = Array.prototype.slice.call(orbe.querySelectorAll('.vsa-orbe-barra'));
        var bandas = [0, 0, 0];   // graves, medios, agudos (sintetizados del volumen, suavizados distinto)
        var estadoPrevio = '';
        return function dibujar(estado, nivel) {
            if (estado !== estadoPrevio) { orbe.dataset.estado = estado; estadoPrevio = estado; }
            var t = performance.now() / 1000;
            var voz = (estado === 'hablando' || estado === 'escuchando' || estado === 'cerrando') ? (nivel || 0) : 0;
            bandas[0] += (voz * 0.9 - bandas[0]) * 0.08;
            bandas[1] += (voz - bandas[1]) * 0.22;
            bandas[2] += (voz * (0.7 + 0.3 * Math.sin(t * 23)) - bandas[2]) * 0.45;
            orbe.style.setProperty('--orbe-nivel', voz.toFixed(3));
            barras.forEach(function (barra, i) {
                var b = BARRAS[i], escala;
                if (voz > 0.01) {
                    escala = 0.18 + b[1] * Math.min(1, bandas[b[2]] * 2.4);
                } else if (estado === 'procesando' || estado === 'entendido') {
                    escala = 0.25 + 0.55 * Math.max(0, Math.sin(t * 6 - i * 0.7));
                } else if (estado === 'apagado') {
                    escala = 0.12;
                } else {
                    escala = 0.22 + 0.12 * Math.sin(t * 2.2 + i * 0.9);
                }
                barra.style.transform = 'scaleY(' + escala.toFixed(3) + ')';
            });
        };
    }

    /* ── Componente ───────────────────────────────────────────────────── */
    window.IAVozAvatar = window.VidaSanaAvatar = function (contenedor, opciones) {
        opciones = opciones || {};
        var textos = opciones.textos || {};   // la página puede cambiar los textos de estado
        contenedor.classList.add('vsa');
        contenedor.innerHTML = '<div class="vsa-escena">' + ANILLOS + '<div class="vsa-marco"></div>' + PENSANDO + '</div>' +
            '<div class="vsa-estado"><span class="vsa-punto"></span><span class="vsa-texto"></span></div>';
        var escena = contenedor.querySelector('.vsa-escena');
        var marco = contenedor.querySelector('.vsa-marco');
        var cierre = contenedor.querySelector('.vsa-anillo-cierre');
        var texto = contenedor.querySelector('.vsa-texto');
        var icono = contenedor.querySelector('.vsa-pensando i');
        cierre.style.strokeDasharray = CIRCUNFERENCIA;
        cierre.style.strokeDashoffset = CIRCUNFERENCIA;

        var estilo = '';
        var boca, sonrisa, cejas, dibujarEsfera, mirar;
        var ultimo = '', ultimoTexto = '', ultimoIcono = '';

        function cambiarEstilo(valor) {
            var elegido = resolverEstilo(valor);
            if (elegido.valor === estilo) return;
            estilo = elegido.valor;
            contenedor.dataset.estilo = elegido.familia;
            contenedor.dataset.version = String(elegido.version);
            var familia = elegido.familia;
            if (familia === 'esfera') {
                marco.innerHTML = '<canvas class="vsa-esfera" width="480" height="480" role="img" aria-label="Esfera de conocimiento"></canvas>';
                dibujarEsfera = Esfera(marco.querySelector('canvas'));
                boca = sonrisa = cejas = mirar = null;
            } else if (familia === 'orbe') {
                dibujarEsfera = Orbe(marco, opciones.orbe, elegido.version);
                boca = sonrisa = cejas = mirar = null;
            } else {
                marco.innerHTML = personaje(familia === 'asistente_hombre' ? 'hombre' : 'mujer');
                boca = marco.querySelector('.vsa-boca');
                sonrisa = marco.querySelector('.vsa-sonrisa');
                cejas = marco.querySelector('.vsa-cejas');
                mirar = sinMovimiento ? null : Mirada(marco.querySelector('.vsa-mirada'));
                dibujarEsfera = null;
            }
            pintar(ultimo || 'apagado');
        }

        function pintar(estado, info) {
            info = info || {};
            var nivel = Math.max(0, Math.min(1, info.nivel || 0));
            if (estado !== ultimo) { contenedor.dataset.estado = estado; ultimo = estado; }

            var t = (estado === 'procesando' && info.detalle) ? info.detalle : (textos[estado] || TEXTOS[estado]);
            if (t !== ultimoTexto) { texto.textContent = t; ultimoTexto = t; }
            var ic = 'fas ' + ((opciones.iconosHerramienta || {})[info.herramienta] ||
                ICONO_HERRAMIENTA[info.herramienta] || 'fa-lightbulb');
            if (ic !== ultimoIcono) { icono.className = ic; ultimoIcono = ic; }

            var hablando = estado === 'hablando';
            escena.style.setProperty('--nivel', (estado === 'escuchando' || hablando ? nivel : 0).toFixed(3));
            var c = estado === 'cerrando' ? Math.max(0, Math.min(1, info.cierre || 0)) : (estado === 'entendido' ? 1 : 0);
            cierre.style.strokeDashoffset = (CIRCUNFERENCIA * (1 - c)).toFixed(1);

            if (dibujarEsfera) { dibujarEsfera(estado, nivel); return; }
            // Boca: se abre con el volumen; un leve temblor evita que se vea mecánica.
            var vibra = hablando ? 0.75 + 0.25 * Math.sin(performance.now() / 55) : 1;
            var pensando = estado === 'procesando';
            boca.setAttribute('ry', (hablando ? 1 + nivel * 10 * vibra : (pensando ? 3 : 1)).toFixed(2));
            boca.setAttribute('rx', (hablando ? 8 + nivel * 3 : (pensando ? 4 : 9)).toFixed(2));
            sonrisa.style.opacity = hablando ? Math.max(0, 1 - nivel * 2.2).toFixed(2) : (pensando ? '0' : '1');
            cejas.style.transform = 'translateY(' + (-(hablando ? nivel * 3 : (estado === 'procesando' ? 2.5 : 0))).toFixed(1) + 'px)';
        }

        // Fuera de una llamada nadie llama a pintar(): la esfera se sigue moviendo sola.
        var ultimoPintado = 0;
        var pintarDesdeMotor = pintar;
        pintar = function (estado, info) { ultimoPintado = performance.now(); pintarDesdeMotor(estado, info); };
        // Se corta cuando el avatar SALE del DOM; si todavía no entró (se arma antes de
        // insertarlo) espera, antes el bucle moría en el primer cuadro y quedaba quieto.
        // Con "reducir movimiento" el reposo no anima: solo pinta cuando hay llamada.
        var estuvoEnPagina = false;
        var sinMovimiento = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)');
        (function animarEnReposo() {
            if (contenedor.isConnected) estuvoEnPagina = true;
            else if (estuvoEnPagina) return;
            if (!(sinMovimiento && sinMovimiento.matches) && !document.hidden) {
                if (dibujarEsfera && performance.now() - ultimoPintado > 100) dibujarEsfera(ultimo || 'apagado', 0);
                if (mirar) mirar();
            }
            requestAnimationFrame(animarEnReposo);
        })();

        /* Detección de dinero: cuando llega un precio, salen símbolos $ flotando
           alrededor del asistente. */
        var ultimoDinero = 0;
        function efectoDinero() {
            var ahora = performance.now();
            if (ahora - ultimoDinero < 1500) return;
            ultimoDinero = ahora;
            for (var i = 0; i < 7; i++) {
                var m = document.createElement('span');
                m.className = 'vsa-moneda';
                m.textContent = '$';
                var angulo = -Math.PI / 2 + (i - 3) * 0.42 + (Math.random() - 0.5) * 0.2;
                m.style.left = (50 + Math.cos(angulo) * 46) + '%';
                m.style.top = (50 + Math.sin(angulo) * 46) + '%';
                m.style.animationDelay = (i * 70) + 'ms';
                m.style.fontSize = (14 + Math.random() * 10).toFixed(0) + 'px';
                escena.appendChild(m);
                setTimeout(function (n) { n.remove(); }.bind(null, m), 1900);
            }
        }

        cambiarEstilo(opciones.estilo);
        return {pintar: pintar, cambiarEstilo: cambiarEstilo, efectoDinero: efectoDinero};
    };
})();
