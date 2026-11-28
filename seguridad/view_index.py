from django.contrib.auth.decorators import login_required

from core.grupos import GRUPO_CLIENTE
from .view_index_adm import index_adm
from .view_index_cli import index_cli


@login_required
def index(request):
    # Panel de cliente solo para quien NO opera el sistema: su unico grupo es Cliente.
    grupos = list(request.user.groups.values_list('name', flat=True))
    if grupos == [GRUPO_CLIENTE] and not request.user.is_staff and not request.user.is_superuser:
        return index_cli(request)
    return index_adm(request)
