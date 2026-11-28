# -*- coding: utf-8 -*-
"""Alcance por empresa: el filtro que hace real la separación entre brókers."""
from django.db import models


class EmpresaQuerySet(models.QuerySet):

    def de_empresa(self, empresa):
        """Filtra por una empresa concreta. `None` no devuelve nada: pedir «la empresa."""
        if empresa is None:
            return self.none()
        return self.filter(empresa=empresa)

    def todas(self):
        """No-op a nivel de queryset: una vez filtrado no se puede des-filtrar."""
        return self

    def del_request(self):
        """Solo la empresa del request en curso. Fuera de un request devuelve todo."""
        from core.custom_middleware import get_empresa_actual
        empresa = get_empresa_actual()
        return self.de_empresa(empresa) if empresa is not None else self


class EmpresaManager(models.Manager.from_queryset(EmpresaQuerySet)):
    """Manager por defecto de los modelos con FK `empresa`."""

    def get_queryset(self):
        return super().get_queryset().del_request()

    def todas(self):
        """Todas las empresas, a propósito: reportes de plataforma, comandos, el panel."""
        return super().get_queryset()

    def de_empresa(self, empresa):
        """Una empresa concreta, sin importar cuál resolvió el host."""
        return super().get_queryset().de_empresa(empresa)
