from django.contrib import admin

from .models import Memory, MemoryTranscription


@admin.register(Memory)
class MemoryAdmin(admin.ModelAdmin):
    list_display = [
        "title", "subject_member", "family", "file_type", "category",
        "transcription_status", "uploaded_by", "created_at",
    ]
    list_filter = ["file_type", "category", "transcription_status", "family"]
    search_fields = ["title", "description", "subject_member__user__username"]
    readonly_fields = [
        "id", "uploaded_by", "file_type", "file_size", "original_filename",
        "transcription_status", "transcript", "created_at", "updated_at",
    ]
    raw_id_fields = ["subject_member", "uploaded_by", "consent_record", "family"]
    date_hierarchy = "created_at"


@admin.register(MemoryTranscription)
class MemoryTranscriptionAdmin(admin.ModelAdmin):
    list_display = ["memory", "provider", "detected_language", "audio_duration_seconds", "created_at"]
    readonly_fields = [
        "id", "memory", "provider", "detected_language", "transcript_text",
        "audio_duration_seconds", "avg_confidence", "raw_response", "created_at",
    ]
    search_fields = ["memory__title", "transcript_text"]
