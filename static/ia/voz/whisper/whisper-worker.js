/* Transcripción de voz en el navegador del cliente (Whisper base con
   transformers.js), para los navegadores cuyo reconocimiento nativo no
   devuelve texto (Opera, Brave, Firefox). Todo sale de esta carpeta de
   static: no llama a ningún servidor ni gasta nada.

   Mensajes:
   → {tipo: 'cargar'}                       carga el modelo (la primera vez lo descarga)
   → {tipo: 'transcribir', id, audio}       audio: Float32Array mono 16 kHz
   ← {tipo: 'progreso', porcentaje}
   ← {tipo: 'listo', ms}
   ← {tipo: 'texto', id, texto, ms}
   ← {tipo: 'error', id, mensaje} */
import {env, pipeline} from './transformers.min.js';

const BASE = new URL('./', import.meta.url).href;
env.allowRemoteModels = false;
env.allowLocalModels = true;
env.localModelPath = BASE + 'modelos/';
env.backends.onnx.wasm.numThreads = 1;
// nginx no sirve .mjs como JavaScript: el cargador del motor va como .js.
env.backends.onnx.wasm.wasmPaths = {
    mjs: BASE + 'ort-wasm-simd-threaded.jsep.js',
    wasm: BASE + 'ort-wasm-simd-threaded.jsep.wasm'
};

let transcriptor = null;

function cargar() {
    if (!transcriptor) {
        const inicio = performance.now();
        const bajado = {};
        transcriptor = pipeline('automatic-speech-recognition', 'whisper-base', {
            device: 'wasm',
            dtype: {encoder_model: 'q8', decoder_model_merged: 'q8'},
            progress_callback: function (p) {
                if (p.status !== 'progress' || !p.total) return;
                bajado[p.file] = [p.loaded, p.total];
                let cargado = 0, total = 0;
                Object.values(bajado).forEach(function (v) { cargado += v[0]; total += v[1]; });
                self.postMessage({tipo: 'progreso', porcentaje: Math.round(cargado * 100 / total)});
            }
        }).then(function (t) {
            self.postMessage({tipo: 'listo', ms: Math.round(performance.now() - inicio)});
            return t;
        }).catch(function (e) {
            transcriptor = null;
            throw e;
        });
    }
    return transcriptor;
}

self.onmessage = function (ev) {
    const d = ev.data || {};
    if (d.tipo === 'cargar') {
        cargar().catch(function (e) { self.postMessage({tipo: 'error', mensaje: String(e && e.message || e)}); });
        return;
    }
    if (d.tipo !== 'transcribir') return;
    const inicio = performance.now();
    cargar().then(function (t) {
        return t(d.audio, {language: 'spanish', task: 'transcribe'});
    }).then(function (r) {
        self.postMessage({tipo: 'texto', id: d.id, texto: (r && r.text || '').trim(),
                          ms: Math.round(performance.now() - inicio)});
    }).catch(function (e) {
        self.postMessage({tipo: 'error', id: d.id, mensaje: String(e && e.message || e)});
    });
};
