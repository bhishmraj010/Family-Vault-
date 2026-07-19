import os

from .base import *  # noqa

DEBUG = False

ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",") if h.strip()]

# ---------------------------------------------------------------
# Encryption in transit (FR / Sec. 5 — Month 1 review, Day 20)
# ---------------------------------------------------------------
SECURE_SSL_REDIRECT = True                # force HTTP -> HTTPS
SESSION_COOKIE_SECURE = True              # cookies only sent over HTTPS
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000            # 1 year — tells browsers to always use HTTPS
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")  # for TLS-terminating proxy/ingress

# ---------------------------------------------------------------
# General hardening
# ---------------------------------------------------------------
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_BROWSER_XSS_FILTER = True
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True

# ---------------------------------------------------------------
# Secrets: must come from environment in production, never hardcoded.
# ---------------------------------------------------------------
SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]  # raises KeyError loudly if missing — fail closed, not open

# ---------------------------------------------------------------
# Encryption at rest (documented, enforced at infra level — see notes below)
# ---------------------------------------------------------------
# - PostgreSQL: enable storage-level encryption at the managed DB / volume
#   layer (e.g. cloud provider's "encryption at rest" toggle, or LUKS on
#   the Kubernetes PersistentVolume). Django/psycopg2 has no setting for
#   this — it's an infra config, not app config.
# - Uploaded memory files (Sujal's track, apps/memories): when object
#   storage (S3-compatible) is wired up, enable server-side encryption
#   (SSE-S3 or SSE-KMS) on the bucket.
# - Redis: if it ever stores anything beyond ephemeral task state,
#   enable `requirepass` + TLS (`rediss://`) in production, not the
#   plain `redis://` used in local dev.