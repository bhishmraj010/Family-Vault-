from django.urls import path

from . import views

app_name = "persona_chat"

urlpatterns = [
    # AI Persona configuration (Family Admin)
    path("persona/<uuid:subject_member_id>/", views.AIPersonaCreateUpdateView.as_view(), name="persona-update"),
    path("persona/<uuid:subject_member_id>/info/", views.AIPersonaDetailView.as_view(), name="persona-detail"),

    # Chat sessions
    path("sessions/", views.ChatSessionCreateView.as_view(), name="session-create"),
    path("sessions/mine/", views.MyChatSessionsView.as_view(), name="my-sessions"),
    path("sessions/<uuid:pk>/", views.ChatSessionDetailView.as_view(), name="session-detail"),
    path("sessions/<uuid:pk>/close/", views.ChatSessionCloseView.as_view(), name="session-close"),

    # Messaging + mode switching
    path("sessions/<uuid:pk>/message/", views.SendMessageView.as_view(), name="send-message"),
    path("sessions/<uuid:pk>/switch-mode/", views.SwitchModeView.as_view(), name="switch-mode"),

    # HTML chat page (Day 21)
    path("page/<uuid:family_id>/<uuid:subject_member_id>/", views.ChatPageView.as_view(), name="chat-page"),
]
