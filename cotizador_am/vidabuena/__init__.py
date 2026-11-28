"""Integración con la API de Vida Buena (emisión en línea de asistencia médica).

Vive DENTRO de ``cotizador_am`` (no es una app aparte): así no se registra una
app nueva y los modelos siguen en ``cotizador_am/models.py``. Este subpaquete
lleva solo el cliente HTTP, la trazabilidad y el servicio de emisión.

Piezas:
  * ``urls_de_api``  — host/token POR TENANT (credencial) + builders de endpoint.
  * ``api_classes``  — wrappers ligeros de la respuesta ({id, text}).
  * ``api_requests`` — clientes HTTP (planes/enfermedades/bancos/insured/emisión).
  * ``trazabilidad`` — TrazaEmisionAM + registro request↔response (EmisionApiRequestAM).
  * ``servicio_emision`` — arma el multipart y persiste la EmisionAM.
"""
