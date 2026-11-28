/* Ayudantes de las pantallas publicas de emision: pantalla de espera con
   blockUI y los atajos de SweetAlert. Estaban en linea dentro de baseam.html,
   que se elimino. Requiere jQuery, blockUI y SweetAlert2 ya cargados. */
function bloquearProcesando(mensaje, submensaje) {
    $.blockUI({
        message: `
            <div style="padding:1rem;text-align:center;">
                <div style="font-size:3rem;color:#0891B2;margin-bottom:.75rem;line-height:1;">
                    <i class="fas fa-shield-heart fa-beat-fade"></i>
                </div>
                <h4 style="color:#0A2540;font-family:'Plus Jakarta Sans',sans-serif;font-weight:700;margin:0 0 .25rem;">
                    ${mensaje || 'Estamos procesando tu solicitud'}
                </h4>
                <p style="color:#64748B;margin:0;font-size:.92rem;" id="bloqueo-submensaje">
                    ${submensaje || 'Un momento, por favor…'}
                </p>
                <div class="spinner-border mt-3" role="status" style="width:1.6rem;height:1.6rem;color:#0891B2;"></div>
            </div>`,
        css: {
            border: '0', borderRadius: '20px', padding: '1rem',
            backgroundColor: '#fff', boxShadow: '0 12px 40px rgba(0,0,0,.18)',
            width: '380px', left: 'calc(50% - 190px)', top: '30%',
        },
        overlayCSS: { backgroundColor: '#0F172A', opacity: 0.55, cursor: 'wait' },
    });
}
function desbloquear() {
    if (window._fraseRotacionTimer) { clearInterval(window._fraseRotacionTimer); window._fraseRotacionTimer = null; }
    $.unblockUI();
}

// ─────────── BlockUI con frases rotativas ───────────
function bloquearConFrases(titulo, frases, intervaloMs) {
    let idx = 0;
    bloquearProcesando(titulo, frases[0]);
    window._fraseRotacionTimer = setInterval(() => {
        idx = (idx + 1) % frases.length;
        const sub = document.getElementById('bloqueo-submensaje');
        if (sub) sub.textContent = frases[idx];
    }, intervaloMs || 2000);
}

// ─────────── SweetAlert helpers ───────────
const escaparHtml = (txt) => (txt === null || txt === undefined ? '' : String(txt))
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
const textoAHtml = (txt) => escaparHtml(txt).replace(/\n/g, '<br>');
const swalInfo = (titulo, html) => Swal.fire({
    icon: 'info', title: titulo, html: html || '', confirmButtonColor: '#0F4C81',
    confirmButtonText: 'Entendido',
});
const swalSuccess = (titulo, html) => Swal.fire({
    icon: 'success', title: titulo, html: html || '', confirmButtonColor: '#10B981',
    timer: 2200, timerProgressBar: true, showConfirmButton: false,
});
const swalError = (titulo, html) => Swal.fire({
    icon: 'error', title: titulo, html: html || '', confirmButtonColor: '#EF4444',
});
const swalWarning = (titulo, html) => Swal.fire({
    icon: 'warning', title: titulo, html: html || '', confirmButtonColor: '#F59E0B',
});
const swalConfirm = (titulo, html) => Swal.fire({
    icon: 'question', title: titulo, html: html || '',
    showCancelButton: true, confirmButtonText: 'Sí, continuar', cancelButtonText: 'Cancelar',
    confirmButtonColor: '#10B981', cancelButtonColor: '#94A3B8',
});
const swalToast = (icon, titulo) => Swal.fire({
    toast: true, position: 'top-end', icon, title: titulo,
    showConfirmButton: false, timer: 2400, timerProgressBar: true,
});
