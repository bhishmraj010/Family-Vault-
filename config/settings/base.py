"""
Django settings for the Family Legacy Vault project — base/shared config.
Environment-specific overrides live in local.py (dev) and production.py.
"""

import os
from pathlib import Path

# BASE_DIR = repo root (config/settings/base.py -> settings -> config -> root)
BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "django-insecure-change-me-in-prod")

DEBUG = False
ALLOWED_HOSTS = []

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    # third-party
    "rest_framework",

    # Bhishmraj — Backend & Platform track
    "apps.accounts",
    "apps.consent",
    "apps.notifications",
    "apps.admin_audit",

    # Sage — AI & Memory Pipeline track
    "apps.memories",
    "apps.persona_chat",
]

AUTH_USER_MODEL = "accounts.User"

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"], 
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# --- Database (env vars used everywhere, real values injected via docker-compose/K8s) ---
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("POSTGRES_DB", "flv_db"),
        "USER": os.environ.get("POSTGRES_USER", "flv_user"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", "flv_pass"),
        "HOST": os.environ.get("POSTGRES_HOST", "postgres"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# --- Media files (user-uploaded memories — FR-3.2) ---
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Celery (SRS Sec. 6 Processing Layer — shared broker/queue with Sage's tasks) ---
CELERY_BROKER_URL = os.environ.get("CELERY_BROKER_URL", "redis://redis:6379/0")
CELERY_RESULT_BACKEND = os.environ.get("CELERY_RESULT_BACKEND", "redis://redis:6379/1")
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"

# --- Redis cache — also used for consent-status caching (SRS Sec. 6 Data Layer) ---
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": os.environ.get("REDIS_URL", "redis://redis:6379/2"),
    }
}

# --- Django REST Framework (single merged config — do NOT redefine this
# dict a second time anywhere below, it will silently overwrite these
# keys, e.g. auth/permission classes disappearing) ---
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.TokenAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES":{
    
        # Day 35: consent-verify, invite-accept — token-guessing surfaces
        "token_verify": "10/min",
    },
}

# --- AI / ML services (Sage track) ---
# OpenAI — Whisper transcription (Day 12-13) + ChatGPT persona chat (Days 16-17)
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
OPENAI_CHAT_MODEL = os.environ.get("OPENAI_CHAT_MODEL", "gpt-4o-mini")

# ElevenLabs — Voice synthesis (Day 27, FR-5.6)
ELEVENLABS_API_KEY = os.environ.get("ELEVENLABS_API_KEY", "")

# HeyGen — Talking avatar / video (Day 28, FR-5.7)
HEYGEN_API_KEY = os.environ.get("HEYGEN_API_KEY", "")

# --- File upload size limits (FR-3.3, Day 5) ---
MAX_AUDIO_SIZE_MB    = int(os.environ.get("MAX_AUDIO_SIZE_MB", 100))
MAX_VIDEO_SIZE_MB    = int(os.environ.get("MAX_VIDEO_SIZE_MB", 500))
MAX_PHOTO_SIZE_MB    = int(os.environ.get("MAX_PHOTO_SIZE_MB", 20))
MAX_DOCUMENT_SIZE_MB = int(os.environ.get("MAX_DOCUMENT_SIZE_MB", 10))

# Django's own upload limit: set to the largest allowed type (video)
DATA_UPLOAD_MAX_MEMORY_SIZE = MAX_VIDEO_SIZE_MB * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = MAX_VIDEO_SIZE_MB * 1024 * 1024
