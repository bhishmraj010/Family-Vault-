"""
Persona Chat models — AI persona, chat sessions, messages.

Day 21  Text Chat (FR-3.1)
Day 22  Persistent AI disclaimer (FR-5.8)
Day 23  Tone/mood classification (FR-6.5)
Day 24  Tone-adaptive responses (FR-6.2)
Day 25  Distress-signal detection (FR-6.3)
Day 26  Child-mode UI (FR-6.4)
Day 27  Voice Chat (FR-5.6)
Day 28  Video Chat (FR-5.7)
Day 29  AI-generated recreation label (FR-5.8)
Day 30  Seamless mode switching (FR-5.9)
"""
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.accounts.models import Family, FamilyMember


# ---------------------------------------------------------------------------
# AI Persona (one per subject member)
# ---------------------------------------------------------------------------

class AIPersona(models.Model):
    """
    Stores the persona configuration for an AI reconstruction of a subject.
    Created/updated when the Family Admin configures the persona for a subject.
    FR-5.1 — Every persona must be tied to a consented subject member.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    subject_member = models.OneToOneField(
        FamilyMember,
        on_delete=models.CASCADE,
        related_name="ai_persona",
    )
    persona_name = models.CharField(
        max_length=255,
        help_text="Display name shown to users, e.g. 'Grandma Kamla'.",
    )
    # Base system prompt injected into every chat request
    base_prompt = models.TextField(
        blank=True,
        help_text=(
            "Custom system-level instructions that shape this persona's tone, "
            "vocabulary, and personality."
        ),
    )
    # External provider IDs for voice/video (Day 27-28)
    voice_model_id = models.CharField(
        max_length=255,
        blank=True,
        help_text="ElevenLabs voice ID (or similar provider) for voice synthesis.",
    )
    avatar_model_id = models.CharField(
        max_length=255,
        blank=True,
        help_text="HeyGen / D-ID avatar ID for video/talking-avatar generation.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "AI Persona"
        verbose_name_plural = "AI Personas"

    def __str__(self):
        return f"{self.persona_name} (persona for {self.subject_member})"


# ---------------------------------------------------------------------------
# Chat Session (Day 21, FR-3.1, FR-5.9)
# ---------------------------------------------------------------------------

class ChatSession(models.Model):
    """
    A single conversation between a family participant and the AI persona
    of a subject. Each session can switch mode (text/voice/video) during
    its lifetime (FR-5.9).
    """

    class Mode(models.TextChoices):
        TEXT = "text", "Text Chat"
        VOICE = "voice", "Voice Chat"
        VIDEO = "video", "Video Chat"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    family = models.ForeignKey(
        Family, on_delete=models.CASCADE, related_name="chat_sessions"
    )
    subject_member = models.ForeignKey(
        FamilyMember,
        on_delete=models.CASCADE,
        related_name="chat_sessions_as_subject",
        help_text="The subject whose AI persona is being talked to.",
    )
    participant = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="chat_sessions",
        help_text="The family member who initiated this chat.",
    )
    mode = models.CharField(max_length=10, choices=Mode.choices, default=Mode.TEXT)

    # FR-5.8 + Day 22: track whether the user has seen the AI disclaimer
    ai_disclaimer_shown = models.BooleanField(default=False)

    # Day 26: child-mode flag — set when participant is a child role member
    is_child_mode = models.BooleanField(default=False)

    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["family", "participant"]),
            models.Index(fields=["subject_member", "is_active"]),
        ]

    def __str__(self):
        return (
            f"ChatSession({self.participant} ↔ {self.subject_member} "
            f"[{self.mode}] {self.created_at:%Y-%m-%d})"
        )

    def close(self):
        self.is_active = False
        self.save(update_fields=["is_active", "updated_at"])


# ---------------------------------------------------------------------------
# Chat Message (Day 21, FR-6.2, FR-6.3, FR-6.5)
# ---------------------------------------------------------------------------

class ChatMessage(models.Model):
    """
    Individual message turn inside a ChatSession.
    Stores raw content, tone classification, distress flag, and the
    source memories that grounded the AI response (for citations FR-5.3).
    """

    class Role(models.TextChoices):
        USER = "user", "User"
        ASSISTANT = "assistant", "Assistant (AI Persona)"
        SYSTEM = "system", "System"

    class ToneLabel(models.TextChoices):
        NEUTRAL = "neutral", "Neutral"
        HAPPY = "happy", "Happy / Celebratory"
        SAD = "sad", "Sad / Grieving"
        NOSTALGIC = "nostalgic", "Nostalgic / Reflective"
        CURIOUS = "curious", "Curious / Inquisitive"
        ANXIOUS = "anxious", "Anxious / Worried"
        DISTRESSED = "distressed", "Distressed / Crisis"
        CHILD_SAFE = "child_safe", "Child-safe simplified"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(
        ChatSession, on_delete=models.CASCADE, related_name="messages"
    )
    role = models.CharField(max_length=10, choices=Role.choices)
    content = models.TextField()

    # FR-6.5: tone classification (Day 23)
    tone_label = models.CharField(
        max_length=20,
        choices=ToneLabel.choices,
        default=ToneLabel.NEUTRAL,
        blank=True,
    )

    # FR-6.3: distress detection (Day 25)
    is_distress_flagged = models.BooleanField(default=False)
    distress_resources_shown = models.BooleanField(
        default=False,
        help_text="True if protective resources were surfaced alongside this message.",
    )

    # FR-6.4: child-mode flag (Day 26)
    is_child_safe_mode = models.BooleanField(default=False)

    # FR-5.3: memory citation — UUIDs of Memory rows that grounded this response
    source_memory_ids = models.JSONField(
        default=list,
        blank=True,
        help_text="List of Memory UUIDs that contributed to this AI response (for citations).",
    )

    # FR-5.8: recreation label shown alongside assistant messages
    recreation_label_shown = models.BooleanField(
        default=False,
        help_text="True if the 'AI Recreation' label was displayed alongside this assistant message.",
    )

    # Voice/video artefacts (Days 27–28)
    audio_url = models.URLField(
        blank=True,
        help_text="URL of synthesised voice audio for this response (Day 27).",
    )
    video_url = models.URLField(
        blank=True,
        help_text="URL of talking-avatar video for this response (Day 28).",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["session", "role"]),
            models.Index(fields=["is_distress_flagged"]),
        ]

    def __str__(self):
        preview = self.content[:60] + "…" if len(self.content) > 60 else self.content
        return f"[{self.role}] {preview}"
