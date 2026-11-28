/* Captura del micrófono para Vida Sana Live.
   Convierte el audio del contexto (44,1 o 48 kHz) a PCM de 16 bits a 16 kHz,
   que es lo que pide la Live API, y lo entrega en bloques de ~40 ms junto con
   el nivel RMS del bloque (lo usa el detector de voz local y el medidor). */
class CapturaPCM16 extends AudioWorkletProcessor {
    constructor() {
        super();
        this.razon = sampleRate / 16000;
        this.posicion = 0;
        this.bloque = new Int16Array(640);
        this.llenos = 0;
        this.suma = 0;
    }

    process(entradas) {
        const canal = entradas[0] && entradas[0][0];
        if (!canal) return true;
        while (this.posicion < canal.length) {
            const i = Math.floor(this.posicion);
            const f = this.posicion - i;
            const a = canal[i];
            const b = i + 1 < canal.length ? canal[i + 1] : a;
            const muestra = Math.max(-1, Math.min(1, a + (b - a) * f));
            this.suma += muestra * muestra;
            this.bloque[this.llenos++] = muestra < 0 ? muestra * 0x8000 : muestra * 0x7fff;
            if (this.llenos === this.bloque.length) {
                const rms = Math.sqrt(this.suma / this.llenos);
                this.port.postMessage({pcm: this.bloque.buffer, rms: rms}, [this.bloque.buffer]);
                this.bloque = new Int16Array(640);
                this.llenos = 0;
                this.suma = 0;
            }
            this.posicion += this.razon;
        }
        this.posicion -= canal.length;
        return true;
    }
}

registerProcessor('captura-pcm16', CapturaPCM16);
