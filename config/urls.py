from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),

    # Bhishmraj — Backend & Platform track
    path("api/families/", include("apps.accounts.urls")),
    path("api/consent/", include("apps.consent.urls")),
    path("api/notifications/", include("apps.notifications.urls")),
    path("api/admin-tools/", include("apps.admin_audit.urls")),

    # Sujal — AI & Memory Pipeline track (wired up, filled in by Sujal)
    path("api/memories/", include("apps.memories.urls")),
    path("api/chat/", include("apps.persona_chat.urls")),
]