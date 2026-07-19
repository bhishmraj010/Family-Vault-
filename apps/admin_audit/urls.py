from django.urls import path

from . import views

app_name = "admin_audit"

urlpatterns = [
    path("consent-dashboard/<uuid:family_id>/", views.ConsentDashboardView.as_view(), name="consent-dashboard"),
    path("audit-log/<uuid:family_id>/", views.AuditLogDashboardView.as_view(), name="audit-log-dashboard"),
    path("system-health/", views.SystemHealthView.as_view(), name="system-health"),
    path("system-health/dashboard/", views.SystemHealthDashboardView.as_view(), name="system-health-dashboard"),
    path("export/<uuid:family_id>/", views.FamilyDataExportView.as_view(), name="family-data-export"),
    path("delete-family/<uuid:family_id>/", views.FamilyDataDeletionView.as_view(), name="family-data-deletion"),
]