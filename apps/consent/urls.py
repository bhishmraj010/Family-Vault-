from django.urls import path

from . import views

app_name = "consent"

urlpatterns = [
    path("", views.ConsentRequestCreateView.as_view(), name="consent-request"),
    path("verify/", views.ConsentVerifyView.as_view(), name="consent-verify"),
    path("object/", views.ConsentObjectionView.as_view(), name="consent-object"),
    path("revoke/", views.ConsentRevokeView.as_view(), name="consent-revoke"),
    path("family/<uuid:family_id>/", views.FamilyConsentListView.as_view(), name="family-consent-list"),
    path("subject/<uuid:subject_member_id>/", views.SubjectConsentStatusView.as_view(), name="subject-consent-status"),
    path("subject/<uuid:subject_member_id>/gates/", views.SubjectFeatureGateView.as_view(), name="subject-feature-gates"),
    path("subject/<uuid:subject_member_id>/demo-memory-upload/", views.MemoryUploadGateCheckView.as_view(), name="demo-memory-upload"),
    path("family/<uuid:family_id>/audit-log/", views.FamilyAuditLogListView.as_view(), name="family-audit-log"),
    path("check-expiring/", views.TriggerExpiryCheckView.as_view(), name="check-expiring"),
]
