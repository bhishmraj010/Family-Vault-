from rest_framework import generics, permissions, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import FamilyMember

from .models import Notification
from .serializers import NotificationSerializer
from .services import notify_new_memory_uploaded


class MyNotificationsListView(generics.ListAPIView):
    """Lists the logged-in user's own notifications, newest first."""
    serializer_class = NotificationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        qs = Notification.objects.filter(recipient=self.request.user)
        unread_only = self.request.query_params.get("unread")
        if unread_only == "true":
            qs = qs.filter(is_read=False)
        return qs


class MarkNotificationReadView(APIView):
    """Marks a single notification as read — only the recipient may do this."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, notification_id):
        notification = Notification.objects.filter(id=notification_id).first()
        if notification is None:
            return Response({"detail": "Notification not found."}, status=404)
        if notification.recipient_id != request.user.id:
            raise PermissionDenied("You can only mark your own notifications as read.")
        notification.mark_read()
        return Response({"detail": "Marked as read."}, status=status.HTTP_200_OK)


class DemoNewMemoryNotificationView(APIView):
    """
    Day 27 demo: proves the notification mechanism works before Sujal's
    real Memory Upload view exists. Any family member can "simulate" an
    upload for a subject_member in their own family; every other member
    gets notified.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, family_id):
        subject_member_id = request.data.get("subject_member")
        subject_member = FamilyMember.objects.filter(id=subject_member_id, family_id=family_id).first()
        if subject_member is None:
            return Response({"detail": "subject_member not found in this family."}, status=400)

        is_member = FamilyMember.objects.filter(family_id=family_id, user=request.user).exists()
        if not is_member:
            raise PermissionDenied("You are not a member of this family.")

        created = notify_new_memory_uploaded(
            subject_member.family, request.user, subject_member,
            memory_description=request.data.get("description", ""),
        )
        return Response({"detail": f"Notified {len(created)} family member(s)."}, status=status.HTTP_200_OK)