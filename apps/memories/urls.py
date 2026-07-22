from django.urls import path

from . import views

app_name = "memories"

urlpatterns = [
    # API endpoints
    path("upload/", views.MemoryUploadView.as_view(), name="memory-upload"),
    path("family/<uuid:family_id>/", views.FamilyMemoryListView.as_view(), name="family-memory-list"),
    path("subject/<uuid:subject_member_id>/", views.SubjectMemoryListView.as_view(), name="subject-memory-list"),
    path("<uuid:pk>/", views.MemoryDetailView.as_view(), name="memory-detail"),
    path("<uuid:pk>/transcription-status/", views.MemoryTranscriptionStatusView.as_view(), name="transcription-status"),

    # HTML page (Day 7)
    path("page/upload/<uuid:family_id>/", views.MemoryUploadPageView.as_view(), name="upload-page"),
]
