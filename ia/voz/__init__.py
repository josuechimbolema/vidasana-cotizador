# -*- coding: utf-8 -*-
"""Motor de voz común a todos los agentes.

El audio NO pasa por este servidor con Gemini Live: el navegador abre un
WebSocket directo con Google usando un token efímero con el setup sellado.
Con el motor chatbot, el chat de texto del agente es el cerebro y la voz solo
la boca (navegador, Edge/Piper propios o Gemini TTS).

Lo que cambia entre agentes (prompt, herramientas, saludo, tabla de mensajes,
metadatos de consumo) lo aporta un `perfil.PerfilVoz`; el motor no conoce
ningún ramo.

- constantes.py    voces, detección de voz, topes y transcripción.
- configuracion.py la configuración global de voz (una sola, en public).
- gemini.py        credencial de voz, modelos Live, token efímero, muestras.
- servidores.py    servidores propios de texto a voz (Edge y Piper).
- transcripcion.py voz del cliente a texto en el servidor (Gemini).
- sesion.py        abrir una llamada con Gemini Live.
- chatbot.py       abrir una llamada con el cerebro del chatbot y decir frases.
- memoria.py       la voz usa la misma memoria que el chat.
- registro.py      guardar cada turno hablado y su consumo.
- traza.py         cómo sonó cada respuesta.
- texto.py         utilidades de texto.
- perfil.py        contrato que implementa cada agente.
"""
