"""Listas de apps del proyecto, separadas del settings para encontrarlas rapido.

Mismo criterio que `core/apps.py` de mgaseguros. Alla ademas dividia en SHARED_APPS y
TENANT_APPS porque cada tenant era un schema de Postgres; aca la tenencia es por
columna (`seguridad.Empresa` resuelta por host), asi que **no hay apps por tenant**:
todas comparten las mismas tablas y el alcance lo pone `EmpresaManager`.
"""

# Van antes que las de Django porque pisan templates o comandos suyos.
APPS_PREVIAS = (
    'django.contrib.admin',
)

APPS_DJANGO = (
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',
)

# De terceros.
APPS_EXTERNAS = (
    'django_select2',
    'for_django_projects.form_utils',
    'webpush',
    'corsheaders',
)

# Del producto.
APPS_PROPIAS = (
    'autenticacion.apps.AutenticacionConfig',
    'seguridad.apps.SeguridadConfig',
    'area_geografica.apps.AreaGeograficaConfig',
    'cotizador_am.apps.CotizadorAmConfig',
    'ia.apps.IaConfig',
    'public.apps.PublicConfig',
    'pwa.apps.PwaConfig',
)


def instaladas():
    return list(APPS_PREVIAS + APPS_DJANGO + APPS_PROPIAS + APPS_EXTERNAS)
