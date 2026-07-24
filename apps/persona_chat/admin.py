from django.contrib import admin

from .models import AIPersona, ChatMessage, ChatSession


@admin.register(AIPersona)
class AIPersonaAdmin(admin.ModelAdmin):
    list_display = ["persona_name", "subject_member", "voice_model_id", "avatar_model_id", "created_at"]
    search_fields = ["persona_name", "subject_member__user__username"]
    readonly_fields = ["id", "created_at", "updated_at"]


@admin.register(ChatSession)
class ChatSessionAdmin(admin.ModelAdmin):
    list_display = [
        "id", "participant", "subject_member", "family", "mode",
        "is_child_mode", "is_active", "ai_disclaimer_shown", "created_at",
    ]
    list_filter = ["mode", "is_active", "is_child_mode", "family"]
    search_fields = ["participant__username", "subject_member__user__username"]
    readonly_fields = ["id", "created_at", "updated_at"]


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = [
        "id", "session", "role", "tone_label",
        "is_distress_flagged", "recreation_label_shown", "created_at",
    ]
    list_filter = ["role", "tone_label", "is_distress_flagged", "is_child_safe_mode"]
    readonly_fields = ["id", "created_at"]
    search_fields = ["content", "session__participant__username"]
