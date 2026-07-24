"""
Serializers for the persona_chat app.
Follows the same patterns used in apps/consent/serializers.py.
"""
from rest_framework import serializers

from .models import AIPersona, ChatMessage, ChatSession


class AIPersonaSerializer(serializers.ModelSerializer):
    subject_member_name = serializers.CharField(
        source="subject_member.user.username", read_only=True
    )

    class Meta:
        model = AIPersona
        fields = [
            "id",
            "subject_member",
            "subject_member_name",
            "persona_name",
            "base_prompt",
            "voice_model_id",
            "avatar_model_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class ChatMessageSerializer(serializers.ModelSerializer):
    source_memories = serializers.SerializerMethodField()

    class Meta:
        model = ChatMessage
        fields = [
            "id",
            "session",
            "role",
            "content",
            "tone_label",
            "is_distress_flagged",
            "distress_resources_shown",
            "is_child_safe_mode",
            "source_memory_ids",
            "source_memories",
            "recreation_label_shown",
            "audio_url",
            "video_url",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "role",
            "tone_label",
            "is_distress_flagged",
            "distress_resources_shown",
            "is_child_safe_mode",
            "source_memory_ids",
            "recreation_label_shown",
            "audio_url",
            "video_url",
            "created_at",
        ]

    def get_source_memories(self, obj):
        """FR-5.3 / Day 18: return lightweight citation info for memories used."""
        if not obj.source_memory_ids:
            return []
        from apps.memories.models import Memory

        memories = Memory.objects.filter(id__in=obj.source_memory_ids).only(
            "id", "title", "category", "memory_date", "file_type"
        )
        return [
            {
                "id": str(m.id),
                "title": m.title,
                "category": m.category,
                "memory_date": str(m.memory_date) if m.memory_date else None,
                "file_type": m.file_type,
            }
            for m in memories
        ]


class ChatSessionSerializer(serializers.ModelSerializer):
    participant_username = serializers.CharField(
        source="participant.username", read_only=True
    )
    messages = ChatMessageSerializer(many=True, read_only=True)
    message_count = serializers.SerializerMethodField()

    class Meta:
        model = ChatSession
        fields = [
            "id",
            "family",
            "subject_member",
            "participant",
            "participant_username",
            "mode",
            "ai_disclaimer_shown",
            "is_child_mode",
            "is_active",
            "messages",
            "message_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "participant",
            "ai_disclaimer_shown",
            "is_child_mode",
            "created_at",
            "updated_at",
        ]

    def get_message_count(self, obj):
        return obj.messages.count()


class ChatSessionCreateSerializer(serializers.ModelSerializer):
    """Minimal write serializer to open a new session."""

    class Meta:
        model = ChatSession
        fields = ["id", "family", "subject_member", "mode"]
        read_only_fields = ["id"]


class SendMessageSerializer(serializers.Serializer):
    """Payload for POST /api/chat/sessions/<id>/message/"""

    content = serializers.CharField(max_length=4000)
    # Client may hint the mode for voice/video turns
    mode = serializers.ChoiceField(
        choices=ChatSession.Mode.choices,
        required=False,
        default=ChatSession.Mode.TEXT,
    )


class SwitchModeSerializer(serializers.Serializer):
    """Payload for POST /api/chat/sessions/<id>/switch-mode/  (FR-5.9 / Day 30)"""

    mode = serializers.ChoiceField(choices=ChatSession.Mode.choices)
