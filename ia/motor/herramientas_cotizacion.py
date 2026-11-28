# -*- coding: utf-8 -*-
"""Herramientas sobre UNA cotización (camino agéntico del chat), comunes a todos los agentes.

En vez de EMPUJAR todo el contexto al prompt, el modelo PIDE el dato que necesita:
resumen de la cotización, precio de un plan, sus coberturas o el conocimiento de
las aseguradoras. Aquí vive todo lo que no depende del ramo: ubicar un plan por
número o nombre, el índice, el pre-fetch determinista y las cuatro herramientas.
Cada agente hereda `HerramientasCotizacion` y aporta solo sus datos (qué es un
plan, cómo se lee su precio, sus coberturas y su RAG).

El camino es OPCIONAL (`ia.motor.herramientas.tools_habilitado()`) y el motor lo
envuelve en try/except: ante cualquier fallo cae al single-shot.
"""
import re

from ia.motor.herramientas import recortar_salida

# Pre-fetch determinista (la "palanca −62 %" de backmanageria): si la pregunta ya
# determina la herramienta (precio o coberturas de un plan identificable), el
# sistema la ejecuta por CÓDIGO antes de la primera llamada y el dato viaja en el
# prompt. Se ahorra una vuelta entera y el dato llega sí o sí.
_RE_PLAN_NUMERO = re.compile(r'plan\s*#?\s*(\d{1,2})')

TEXTO_PREFETCH = ('[DATOS YA LEÍDOS] El sistema ejecutó AHORA la herramienta %s y este '
                  'es el resultado REAL:\n%s\nTrabaja DIRECTO con estos datos: NO '
                  'vuelvas a llamar a esa herramienta para esta misma pregunta.')


class HerramientasCotizacion(object):
    """Perfil de un ramo para las herramientas. Atributos de texto y hooks de datos."""

    INSTRUCCION = ''             # cómo y cuándo usar las herramientas (va en el prompt)
    RE_PRECIO = None             # la pregunta pide un precio
    RE_COBERTURA = None          # la pregunta pide coberturas o datos del plan
    # Descripción de cada herramienta para el modelo (lo que lee para decidir).
    DESCRIPCIONES = {}

    def __init__(self, conversacion, plan_ids=None):
        self.conversacion = conversacion
        self.cotizacion = conversacion.cotizacion
        self.planes = self.cargar_planes(self.cotizacion, plan_ids)

    # ── Datos del ramo (los aporta cada agente) ─────────────────────────────
    @staticmethod
    def cargar_planes(cotizacion, plan_ids=None):
        """Planes de la cotización ordenados, acotados a `plan_ids` si hay alguno válido."""
        raise NotImplementedError

    @staticmethod
    def nombre_plan(plan):
        raise NotImplementedError

    @staticmethod
    def aseguradora(plan):
        raise NotImplementedError

    @classmethod
    def linea_indice(cls, numero, plan):
        raise NotImplementedError

    def texto_resumen(self):
        raise NotImplementedError

    def texto_precio(self, plan):
        raise NotImplementedError

    def texto_coberturas(self, plan):
        raise NotImplementedError

    def buscar_conocimiento(self, tema):
        raise NotImplementedError

    def contexto_ligero(self):
        """Lo que va en el prompt del camino agéntico además del índice (vehículo, grupo)."""
        raise NotImplementedError

    @classmethod
    def clave_ambigua(cls, plan):
        """Dos candidatos con la misma clave no son ambigüedad (en salud, el mismo plan
        para varios miembros). Por defecto cada plan es distinto."""
        return id(plan)

    # ── Común ──────────────────────────────────────────────────────────────
    @classmethod
    def indice(cls, planes):
        return '\n'.join(cls.linea_indice(i, p) for i, p in enumerate(planes, 1)) or '(sin planes)'

    @classmethod
    def resolver(cls, planes, ref):
        """Plan referido por número (1, 2, 3…) o por parte del nombre o la aseguradora."""
        ref = (str(ref) if ref is not None else '').strip()
        if not planes or not ref:
            return None
        if ref.isdigit() and 1 <= int(ref) <= len(planes):
            return planes[int(ref) - 1]
        low = ref.lower()
        for plan in planes:
            if low in (cls.nombre_plan(plan) or '').lower() or low in (cls.aseguradora(plan) or '').lower():
                return plan
        return None

    def plan_mencionado(self, pregunta):
        """Plan al que la pregunta apunta sin ambigüedad, o None. Con dudas, None: mejor
        que el modelo llame la herramienta a que el sistema entregue el plan equivocado
        como dato REAL."""
        low = (pregunta or '').lower()
        m = _RE_PLAN_NUMERO.search(low)
        if m and 1 <= int(m.group(1)) <= len(self.planes):
            return self.planes[int(m.group(1)) - 1]
        candidatos = []
        for plan in self.planes:
            nombre = (self.nombre_plan(plan) or '').strip().lower()
            aseg = (self.aseguradora(plan) or '').strip().lower()
            if ((nombre and nombre != 'n/d' and nombre in low) or (aseg and aseg != 'n/d' and aseg in low)) \
                    and plan not in candidatos:
                candidatos.append(plan)
        if len({self.clave_ambigua(p) for p in candidatos}) > 1:
            return None
        return candidatos[0] if candidatos else None

    def prefetch(self, pregunta):
        """Bloque '[DATOS YA LEÍDOS]' para el prompt, o '' si la pregunta no determina
        una herramienta obvia."""
        if not self.planes:
            return ''
        quiere_precio = self.RE_PRECIO.search(pregunta or '')
        quiere_cobertura = self.RE_COBERTURA.search(pregunta or '')
        if not quiere_precio and not quiere_cobertura:
            return ''
        plan = self.plan_mencionado(pregunta)
        if quiere_cobertura and plan is not None:
            origen, dato = 'coberturas_plan', self.texto_coberturas(plan)
        elif quiere_precio and plan is not None:
            origen, dato = 'precio_plan', self.texto_precio(plan)
        elif quiere_precio:
            # Sin plan concreto ("¿cuál es el más barato?") el resumen lo cubre.
            origen, dato = 'resumen_cotizacion', self.texto_resumen()
        elif len(self.planes) == 1:
            # Un solo plan cotizado: preguntar por "el deducible" no es ambiguo.
            origen, dato = 'coberturas_plan', self.texto_coberturas(self.planes[0])
        else:
            return ''
        return TEXTO_PREFETCH % (origen, recortar_salida(dato))

    def prompt_ligero(self):
        """Contexto del ramo + índice de planes, sin volcar coberturas ni RAG."""
        return '\n\n'.join(p for p in [
            self.contexto_ligero(),
            'PLANES DE ESTA COTIZACIÓN (usa las herramientas para precios y coberturas):\n%s'
            % self.indice(self.planes)] if p)

    def _plan_o_indice(self, ref, leer):
        plan = self.resolver(self.planes, ref)
        if plan is None:
            return 'No encontré ese plan. Planes disponibles:\n' + self.indice(self.planes)
        return recortar_salida(leer(plan))

    def tools(self):
        """Las cuatro herramientas LangChain atadas a ESTA cotización."""
        from langchain_core.tools import StructuredTool

        def resumen_cotizacion() -> str:
            return recortar_salida(self.texto_resumen())

        def precio_plan(plan: str) -> str:
            return self._plan_o_indice(plan, self.texto_precio)

        def coberturas_plan(plan: str) -> str:
            return self._plan_o_indice(plan, self.texto_coberturas)

        def buscar_conocimiento(tema: str) -> str:
            return recortar_salida(self.buscar_conocimiento(tema))

        # Las cuatro solo leen: si el modelo pide varias en una vuelta, corren a la par.
        return [StructuredTool.from_function(f, name=f.__name__, description=self.DESCRIPCIONES[f.__name__],
                                             metadata={'solo_lectura': True})
                for f in (resumen_cotizacion, precio_plan, coberturas_plan, buscar_conocimiento)]
