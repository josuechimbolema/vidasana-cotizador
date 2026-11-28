"""Contrasenas, sesion, idioma y usuario.

Parte de `backcotizador/settings/`. El orden de importacion lo fija `__init__.py`.
"""

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

# A dónde manda `@login_required` a quien no tiene sesión. La ruta canónica es
# `/login/` (`public/urls.py`), que es la que emite el resto del panel; existe
# además `/autenticacion/login/` apuntando a la MISMA vista, pero no es la que se
# publica. Estaba definido dos veces —acá y en `estaticos.py`— con valores
# distintos, así que mandaba el último import y reordenarlos cambiaba el login de
# toda la app sin que nada avisara.
LOGIN_URL = '/login/'

# Django lo usa cuando algo redirige tras el login sin `?next=`. Sin definirlo
# quedaba el default `/accounts/profile/`, que en este proyecto es un 404.
LOGIN_REDIRECT_URL = '/'

# Internationalization
# https://docs.djangoproject.com/en/4.1/topics/i18n/

LANGUAGE_CODE = 'es-ec'

TIME_ZONE = 'America/Guayaquil'

USE_I18N = True

USE_L10N = True

# USE_TZ = True

AUTH_USER_MODEL = "autenticacion.Usuario"
