"""
Persona Chat views — API + HTML page.

Day 21  Text Chat API + UI (FR-3.1)
Day 22  Persistent AI disclaimer banner
Day 23  Tone classification on every inbound message
Day 24  Tone-adaptive AI responses
Day 25  Distress detection + resource surfacing
Day 26  Child-mode session support
Day 27  Voice synthesis on assistant turns
Day 28  Talking-avatar / video generation
Day 29  AI-generated recreation label overlay
Day 30  Seamless mode switching
"""
import logging

from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import TemplateView
from rest_framework import generics, permissions, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Family, FamilyMember
from apps.consent.permissions import HasMemoryUseConsent

from .models import AIPersona, ChatMessage, ChatSession
from .serializers import (
    AIPersonaSerializer,
    ChatMessageSerializer,
    ChatSessionCreateSerializer,
    ChatSessionSerializer,
    SendMessageSerializer,
    SwitchModeSerializer,
)
from .services import (
    classify_tone,
    detect_distress,
    format_distress_resources,
    generate_ai_response,
    generate_avatar_video,
    retrieve_relevant_memories,
    synthesize_voice,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# AI Persona CRUD
# ---------------------------------------------------------------------------


class AIPersonaCreateUpdateView(generics.UpdateAPIView):
    """
    PUT /api/chat/persona/<subject_member_id>/
    Family Admin creates or fully updates the AI persona for a subject.
    """

    serializer_class = AIPersonaSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        subject_member_id = self.kwargs["subject_member_id"]
        subject_member = FamilyMember.objects.filter(pk=subject_member_id).first()
        if not subject_member:
            from rest_framework.exceptions import NotFound
            raise NotFound("Subject member not found.")

        # Must be family admin
        if not FamilyMember.objects.filter(
            family=subject_member.family, user=self.request.user, role=FamilyMember.Role.ADMIN
        ).exists():
            raise PermissionDenied("Only a Family Admin can configure AI personas.")

        persona, _ = AIPersona.objects.get_or_create(subject_member=subject_member)
        return persona

    def update(self, request, *args, **kwargs):
        kwargs["partial"] = True
        return super().update(request, *args, **kwargs)


class AIPersonaDetailView(generics.RetrieveAPIView):
    """GET /api/chat/persona/<subject_member_id>/info/"""

    serializer_class = AIPersonaSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        subject_member_id = self.kwargs["subject_member_id"]
        subject_member = FamilyMember.objects.filter(pk=subject_member_id).first()
        if not subject_member:
            from rest_framework.exceptions import NotFound
            raise NotFound("Subject member not found.")
        if not FamilyMember.objects.filter(
            family=subject_member.family, user=self.request.user
        ).exists():
            raise PermissionDenied("You are not a member of this family.")
        try:
            return subject_member.ai_persona
        except AIPersona.DoesNotExist:
            from rest_framework.exceptions import NotFound
            raise NotFound("No AI persona configured for this subject yet.")


# ---------------------------------------------------------------------------
# Chat Session
# ---------------------------------------------------------------------------


class ChatSessionCreateView(generics.CreateAPIView):
    """
    POST /api/chat/sessions/
    Opens a new chat session. Checks consent + sets child mode automatically.
    Day 21 / FR-3.1, Day 22 / FR-5.8.
    """

    serializer_class = ChatSessionCreateSerializer
    permission_classes = [permissions.IsAuthenticated]

    def perform_create(self, serializer):
        family = serializer.validated_data["family"]
        subject_member = serializer.validated_data["subject_member"]

        # Must be a member
        participant_membership = FamilyMember.objects.filter(
            family=family, user=self.request.user
        ).first()
        if not participant_membership:
            raise PermissionDenied("You are not a member of this family.")

        # Consent gate check
        from apps.consent.services import get_feature_gates
        gates = get_feature_gates(subject_member)
        if not gates.get("memory_use_enabled"):
            raise PermissionDenied(
                "Consent has not been granted for this subject — chat session cannot be opened."
            )

        # Day 26: auto-detect child mode
        is_child = participant_membership.role == FamilyMember.Role.CHILD

        session = serializer.save(
            participant=self.request.user,
            is_child_mode=is_child,
        )
        logger.info(
            "ChatSessionCreateView: session %s opened by user %s (child_mode=%s).",
            session.id,
            self.request.user.id,
            is_child,
        )

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        read_serializer = ChatSessionSerializer(
            serializer.instance, context={"request": request}
        )
        return Response(read_serializer.data, status=status.HTTP_201_CREATED)


class ChatSessionDetailView(generics.RetrieveAPIView):
    """GET /api/chat/sessions/<pk>/  — full session including all messages."""

    serializer_class = ChatSessionSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return ChatSession.objects.prefetch_related("messages").filter(
            participant=self.request.user
        )


class MyChatSessionsView(generics.ListAPIView):
    """GET /api/chat/sessions/mine/  — all sessions for the authenticated user."""

    serializer_class = ChatSessionSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return ChatSession.objects.filter(
            participant=self.request.user
        ).prefetch_related("messages").order_by("-created_at")


class ChatSessionCloseView(APIView):
    """POST /api/chat/sessions/<pk>/close/"""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        try:
            session = ChatSession.objects.get(pk=pk, participant=request.user)
        except ChatSession.DoesNotExist:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        session.close()
        return Response({"detail": "Session closed."})


# ---------------------------------------------------------------------------
# Send Message — the core turn loop (Days 21–29)
# ---------------------------------------------------------------------------


class SendMessageView(APIView):
    """
    POST /api/chat/sessions/<pk>/message/

    Full turn pipeline:
    1. Save user message.
    2. Classify tone (Day 23 / FR-6.5).
    3. Detect distress (Day 25 / FR-6.3).
    4. Retrieve relevant memories — RAG (Day 15-16).
    5. Generate AI response with memory context + tone adaptation (Days 16-17).
    6. Optionally synthesise voice (Day 27) or avatar video (Day 28).
    7. Save assistant message with recreation label flag (Day 29 / FR-5.8).
    8. Mark disclaimer shown if first turn (Day 22).
    """

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        try:
            session = ChatSession.objects.select_related(
                "subject_member__user", "subject_member__ai_persona", "family"
            ).get(pk=pk, participant=request.user, is_active=True)
        except ChatSession.DoesNotExist:
            return Response(
                {"detail": "Session not found or already closed."},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = SendMessageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user_text = serializer.validated_data["content"]

        # ---- Step 1: save user message ----
        user_msg = ChatMessage.objects.create(
            session=session,
            role=ChatMessage.Role.USER,
            content=user_text,
            is_child_safe_mode=session.is_child_mode,
        )

        # ---- Step 2: tone classification (Day 23) ----
        tone = classify_tone(user_text)
        user_msg.tone_label = tone
        user_msg.save(update_fields=["tone_label"])

        # ---- Step 3: distress detection (Day 25) ----
        is_distress = detect_distress(user_text)
        user_msg.is_distress_flagged = is_distress
        user_msg.save(update_fields=["is_distress_flagged"])

        if is_distress:
            distress_reply = format_distress_resources()
            distress_msg = ChatMessage.objects.create(
                session=session,
                role=ChatMessage.Role.ASSISTANT,
                content=distress_reply,
                is_distress_flagged=True,
                distress_resources_shown=True,
                is_child_safe_mode=session.is_child_mode,
                recreation_label_shown=True,
            )
            return Response(
                {
                    "user_message": ChatMessageSerializer(user_msg).data,
                    "assistant_message": ChatMessageSerializer(distress_msg).data,
                    "distress_detected": True,
                },
                status=status.HTTP_200_OK,
            )

        # ---- Step 4: RAG retrieval (Day 15) ----
        memories = retrieve_relevant_memories(session.subject_member, user_text)

        # ---- Step 5: AI response generation (Days 16-17) ----
        ai_result = generate_ai_response(
            session=session,
            user_message=user_text,
            memories=memories,
            tone=tone,
            is_child_mode=session.is_child_mode,
        )
        response_text = ai_result["text"]
        source_ids = ai_result["source_ids"]

        # ---- Step 6: voice / video synthesis (Days 27-28) ----
        audio_url = ""
        video_url = ""
        mode = serializer.validated_data.get("mode", session.mode)

        try:
            persona = session.subject_member.ai_persona
        except AIPersona.DoesNotExist:
            persona = None

        if mode == ChatSession.Mode.VOICE and persona and persona.voice_model_id:
            audio_url = synthesize_voice(response_text, persona.voice_model_id)
        elif mode == ChatSession.Mode.VIDEO and persona and persona.avatar_model_id:
            video_url = generate_avatar_video(response_text, persona.avatar_model_id)

        # ---- Step 7: save assistant message (Day 29 / FR-5.8) ----
        assistant_msg = ChatMessage.objects.create(
            session=session,
            role=ChatMessage.Role.ASSISTANT,
            content=response_text,
            tone_label=tone,
            source_memory_ids=source_ids,
            is_child_safe_mode=session.is_child_mode,
            recreation_label_shown=True,  # always shown (FR-5.8)
            audio_url=audio_url,
            video_url=video_url,
        )

        # ---- Step 8: mark disclaimer shown (Day 22) ----
        if not session.ai_disclaimer_shown:
            session.ai_disclaimer_shown = True
            session.save(update_fields=["ai_disclaimer_shown", "updated_at"])

        return Response(
            {
                "user_message": ChatMessageSerializer(user_msg).data,
                "assistant_message": ChatMessageSerializer(assistant_msg).data,
                "distress_detected": False,
                "memories_used": len(memories),
                "is_grounded": ai_result["is_grounded"],
            },
            status=status.HTTP_200_OK,
        )


# ---------------------------------------------------------------------------
# Mode switching (Day 30 / FR-5.9)
# ---------------------------------------------------------------------------


class SwitchModeView(APIView):
    """POST /api/chat/sessions/<pk>/switch-mode/"""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        try:
            session = ChatSession.objects.get(pk=pk, participant=request.user, is_active=True)
        except ChatSession.DoesNotExist:
            return Response({"detail": "Session not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = SwitchModeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        new_mode = serializer.validated_data["mode"]

        # Consent gate: video requires video consent
        if new_mode == ChatSession.Mode.VIDEO:
            from apps.consent.services import get_feature_gates
            gates = get_feature_gates(session.subject_member)
            if not gates.get("video_chat_enabled"):
                return Response(
                    {"detail": "Video Chat requires Video Consent to be granted first."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        if new_mode == ChatSession.Mode.VOICE:
            from apps.consent.services import get_feature_gates
            gates = get_feature_gates(session.subject_member)
            if not gates.get("voice_chat_enabled"):
                return Response(
                    {"detail": "Voice Chat requires Voice Consent to be granted first."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        old_mode = session.mode
        session.mode = new_mode
        session.save(update_fields=["mode", "updated_at"])

        logger.info(
            "SwitchModeView: session %s switched from %s to %s.", pk, old_mode, new_mode
        )
        return Response(
            {
                "session_id": str(session.id),
                "previous_mode": old_mode,
                "current_mode": new_mode,
            }
        )


# ---------------------------------------------------------------------------
# HTML page views (Days 21–26)
# ---------------------------------------------------------------------------


class ChatPageView(LoginRequiredMixin, TemplateView):
    """
    GET /chat/<family_id>/<subject_member_id>/
    Renders the full chat UI (text, voice, video mode-switching).
    Day 21 — base chat UI
    Day 22 — persistent disclaimer banner
    Day 26 — child mode styling (auto-detected server-side)
    """

    template_name = "persona_chat/chat.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        family_id = self.kwargs.get("family_id")
        subject_member_id = self.kwargs.get("subject_member_id")

        try:
            family = Family.objects.get(pk=family_id)
            subject_member = FamilyMember.objects.select_related(
                "user", "ai_persona"
            ).get(pk=subject_member_id, family=family)
        except (Family.DoesNotExist, FamilyMember.DoesNotExist):
            family = None
            subject_member = None

        participant_membership = None
        if family:
            participant_membership = FamilyMember.objects.filter(
                family=family, user=self.request.user
            ).first()

        is_child_mode = (
            participant_membership is not None
            and participant_membership.role == FamilyMember.Role.CHILD
        )

        try:
            persona = subject_member.ai_persona if subject_member else None
        except AIPersona.DoesNotExist:
            persona = None

        ctx.update(
            {
                "family": family,
                "subject_member": subject_member,
                "persona": persona,
                "is_child_mode": is_child_mode,
                "chat_modes": ChatSession.Mode.choices,
            }
        )
        return ctx
