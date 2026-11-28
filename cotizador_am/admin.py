from django.contrib import admin

from .models import (AseguradoraAM, AseguradoraEmpresaAM, CoberturaPlanAM, PlanAM,
                     PlanDentalAM, ProcedimientoDentalAM, ReglaRecomendacionAM, TarifaAM)

admin.site.register(AseguradoraAM)
admin.site.register(AseguradoraEmpresaAM)
admin.site.register(PlanAM)
admin.site.register(CoberturaPlanAM)
admin.site.register(PlanDentalAM)
admin.site.register(ProcedimientoDentalAM)
admin.site.register(TarifaAM)
admin.site.register(ReglaRecomendacionAM)
