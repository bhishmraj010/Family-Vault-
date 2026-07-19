from .base import *  # noqa

DEBUG = True
ALLOWED_HOSTS = ["*"]

# Convenient defaults for local dev — matches docker-compose.yml env vars.
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = "noreply@familylegacyvault.local"
FRONTEND_BASE_URL = "http://localhost:8000"