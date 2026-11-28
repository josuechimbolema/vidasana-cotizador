(function () {
    var SELECTORES = '.select2-simple, .select2js, .jsselect2, .jselect2';

    function yaIniciado(el) {
        return $(el).hasClass('select2-hidden-accessible');
    }

    function restaurarFiltrosGet(contexto) {
        try {
            contexto.find('form').filter(function () {
                return (this.method || '').toLowerCase() === 'get';
            }).find('select').each(function () {
                var marcada = this.querySelector('option[selected]');
                if (marcada && this.value !== marcada.value) this.value = marcada.value;
            });
        } catch (e) {
            if (window.console) console.warn('restaurarFiltrosGet', e);
        }
    }

    function iniciarSelect2(contexto, padre) {
        if (!$.fn.select2) return;
        contexto.find(SELECTORES).each(function () {
            if (yaIniciado(this)) return;
            var opciones = {width: '100%'};
            if (padre) opciones.dropdownParent = padre;
            $(this).select2(opciones);
        });
    }

    function iniciarDropify(contexto) {
        if (!$.fn.dropify) return;
        contexto.find('.dropify:not(.dropify-rendered)').dropify({
            messages: {
                default: 'Arrastre y suelte un archivo o haga clic aquí.',
                replace: 'Arrastre y suelte un archivo o haga clic aquí.',
                remove: 'Eliminar',
            },
            imgFileExtensions: ['jpg', 'jpeg', 'png', 'tiff', 'jfif', 'svg']
        });
    }

    $(function () {
        if ($.fn.select2) $.fn.select2.defaults.set('language', 'es');
        restaurarFiltrosGet($(document));
        iniciarSelect2($(document), null);
        iniciarDropify($(document));

        $(document).on('shown.bs.modal', '.modal', function () {
            var modal = $(this);
            iniciarSelect2(modal, modal);
            iniciarDropify(modal);
        });
    });
})();
