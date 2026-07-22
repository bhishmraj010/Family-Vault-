"""
Memory views — upload, list, detail, and the HTML upload page UI.

Day 7  — Build Memory Upload frontend UI
Day 8  — Ajax-driven upload progress indicator
FR-3.1 – FR-3.4, FR-4.2, FR-7.1
"""
import logging

from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import TemplateView
from rest_framework import generics, permissions, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Family, FamilyMember
from apps.consent.permissions import HasMemoryUseConsent

from .models import Memory
from .serializers import MemorySerializer, MemoryUploadSerializer

logger = logging.getLogger(__name__)


class MemoryUploadView(generics.CreateAPIView):
    """
    POST /api/memories/upload/

    Accepts multipart/form-data. On success:
    1. Saves the Memory row.
    2. Fires a Celery transcription task for audio/video (FR-4.2).
    3. Sends a new-memory notification to other family members (FR-7.1).
    """

    serializer_class = MemoryUploadSerializer
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def perform_create(self, serializer):
        family = serializer.validated_data["family"]
        subject_member = serializer.validated_data["subject_member"]

        # Must be a member of this family
        if not FamilyMember.objects.filter(family=family, user=self.request.user).exists():
            raise PermissionDenied("You are not a member of this family.")

        memory = serializer.save(uploaded_by=self.request.user)
        logger.info(
            "MemoryUploadView: user %s uploaded memory %s for subject %s.",
            self.request.user.id,
            memory.id,
            subject_member.id,
        )

        # FR-4.2: queue transcription for audio/video
        if memory.is_transcribable:
            memory.transcription_status = Memory.TranscriptionStatus.PENDING
            memory.save(update_fields=["transcription_status"])
            from .tasks import transcribe_memory
            transcribe_memory.delay(str(memory.id))
            logger.info("MemoryUploadView: queued transcription task for memory %s.", memory.id)

        # FR-7.1: notify other family members
        try:
            from apps.notifications.services import notify_new_memory_uploaded
            notify_new_memory_uploaded(
                family=family,
                uploader=self.request.user,
                subject_member=subject_member,
                memory_description=memory.title,
            )
        except Exception:
            logger.exception("MemoryUploadView: notification failed for memory %s.", memory.id)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        # Return the full read serializer so the client gets all fields
        instance = serializer.instance
        read_serializer = MemorySerializer(instance, context={"request": request})
        return Response(read_serializer.data, status=status.HTTP_201_CREATED)


class FamilyMemoryListView(generics.ListAPIView):
    """
    GET /api/memories/family/<family_id>/

    Returns all memories for a family, accessible to any family member.
    Optionally filtered by ?subject_member=<uuid> or ?category=<choice>.
    """

    serializer_class = MemorySerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        family_id = self.kwargs["family_id"]
        # Must be a member
        if not FamilyMember.objects.filter(
            family_id=family_id, user=self.request.user
        ).exists():
            raise PermissionDenied("You are not a member of this family.")

        qs = Memory.objects.filter(family_id=family_id).select_related(
            "subject_member__user", "uploaded_by", "transcription_detail"
        )

        # Optional filters
        subject_member = self.request.query_params.get("subject_member")
        if subject_member:
            qs = qs.filter(subject_member_id=subject_member)

        category = self.request.query_params.get("category")
        if category:
            qs = qs.filter(category=category)

        file_type = self.request.query_params.get("file_type")
        if file_type:
            qs = qs.filter(file_type=file_type)

        return qs


class SubjectMemoryListView(generics.ListAPIView):
    """
    GET /api/memories/subject/<subject_member_id>/

    Returns all memories for a specific subject. Used by the persona-chat
    RAG pipeline to retrieve relevant context chunks.
    Requires HasMemoryUseConsent so only gated access is possible.
    """

    serializer_class = MemorySerializer
    permission_classes = [permissions.IsAuthenticated, HasMemoryUseConsent]

    def get_queryset(self):
        subject_member_id = self.kwargs["subject_member_id"]
        return (
            Memory.objects.filter(subject_member_id=subject_member_id)
            .exclude(transcription_status=Memory.TranscriptionStatus.FAILED)
            .select_related("subject_member__user", "uploaded_by", "transcription_detail")
            .order_by("-memory_date", "-created_at")
        )


class MemoryDetailView(generics.RetrieveDestroyAPIView):
    """
    GET  /api/memories/<pk>/  — retrieve a single memory
    DELETE /api/memories/<pk>/  — uploader or Family Admin can delete
    """

    serializer_class = MemorySerializer
    permission_classes = [permissions.IsAuthenticated]
    queryset = Memory.objects.select_related(
        "family", "subject_member__user", "uploaded_by", "transcription_detail"
    )

    def get_object(self):
        obj = super().get_object()
        # Must be a family member to view
        if not FamilyMember.objects.filter(
            family=obj.family, user=self.request.user
        ).exists():
            raise PermissionDenied("You are not a member of this family.")
        return obj

    def perform_destroy(self, instance):
        user = self.request.user
        is_uploader = instance.uploaded_by_id == user.id
        is_admin = FamilyMember.objects.filter(
            family=instance.family, user=user, role=FamilyMember.Role.ADMIN
        ).exists()
        if not (is_uploader or is_admin):
            raise PermissionDenied("Only the uploader or a Family Admin can delete this memory.")
        logger.info(
            "MemoryDetailView: memory %s deleted by user %s.", instance.id, user.id
        )
        instance.delete()


class MemoryTranscriptionStatusView(APIView):
    """
    GET /api/memories/<pk>/transcription-status/

    Lightweight polling endpoint so the Ajax UI can check progress
    without re-fetching the full memory object (Day 8).
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        try:
            memory = Memory.objects.only(
                "id", "family_id", "transcription_status", "transcript"
            ).get(pk=pk)
        except Memory.DoesNotExist:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)

        if not FamilyMember.objects.filter(
            family_id=memory.family_id, user=request.user
        ).exists():
            raise PermissionDenied("You are not a member of this family.")

        return Response(
            {
                "memory_id": str(memory.id),
                "transcription_status": memory.transcription_status,
                "transcript_preview": memory.transcript[:300] if memory.transcript else "",
            }
        )


# ---------------------------------------------------------------------------
# HTML page views (Days 7–8)
# ---------------------------------------------------------------------------


class MemoryUploadPageView(LoginRequiredMixin, TemplateView):
    """
    GET /memories/upload/<family_id>/

    Renders the Ajax-based upload page. The actual upload goes to
    POST /api/memories/upload/ via JavaScript fetch().
    """

    template_name = "memories/upload.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        family_id = self.kwargs.get("family_id")
        # Pass family and user's subjects to the template
        try:
            family = Family.objects.get(pk=family_id)
            # Only allow if user is a member
            if not FamilyMember.objects.filter(family=family, user=self.request.user).exists():
                from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
                raise DjangoPermissionDenied
            members = FamilyMember.objects.filter(family=family).select_related("user")
        except Family.DoesNotExist:
            family = None
            members = []

        from apps.consent.models import ConsentRecord
        # Pre-load granted consent records for the family so the upload form can link them
        granted_consents = ConsentRecord.objects.filter(
            family=family,
            status=ConsentRecord.Status.GRANTED,
        ).select_related("subject_member__user") if family else []

        ctx.update(
            {
                "family": family,
                "members": members,
                "granted_consents": granted_consents,
                "memory_categories": Memory.Category.choices,
                "memory_file_types": Memory.FileType.choices,
                "max_audio_mb": 100,
                "max_video_mb": 500,
                "max_photo_mb": 20,
            }
        )
        return ctx
