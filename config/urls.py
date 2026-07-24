from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),

    # Bhishmraj — Backend & Platform track
    path("api/families/", include("apps.accounts.urls")),
    path("api/consent/", include("apps.consent.urls")),
    path("api/notifications/", include("apps.notifications.urls")),
    path("api/admin-tools/", include("apps.admin_audit.urls")),

    # Sage — AI & Memory Pipeline track (API + HTML page routes)
    path("api/memories/", include("apps.memories.urls")),
    path("api/chat/", include("apps.persona_chat.urls")),
]

# Serve uploaded media files in local development (FR-3.2)
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
