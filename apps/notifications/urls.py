from django.urls import path

from . import views

app_name = "notifications"

urlpatterns = [
    path("", views.MyNotificationsListView.as_view(), name="my-notifications"),
    path("<uuid:notification_id>/read/", views.MarkNotificationReadView.as_view(), name="mark-read"),
    path("demo/new-memory/<uuid:family_id>/", views.DemoNewMemoryNotificationView.as_view(), name="demo-new-memory"),
]