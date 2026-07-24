"""
Serializers for the memories app.
Follows the same patterns used in apps/consent/serializers.py.
"""
import mimetypes

from rest_framework import serializers

from apps.accounts.models import FamilyMember
from apps.consent.models import ConsentRecord
from apps.consent.services import get_feature_gates

from .models import Memory, MemoryTranscription

# Derive file_type from extension on upload
EXTENSION_TO_TYPE = {}
for ext in ["mp3", "wav", "m4a", "ogg", "flac", "aac", "opus"]:
    EXTENSION_TO_TYPE[ext] = Memory.FileType.AUDIO
for ext in ["mp4", "mov", "avi", "mkv", "m4v"]:
    EXTENSION_TO_TYPE[ext] = Memory.FileType.VIDEO
for ext in ["jpg", "jpeg", "png", "gif", "heic", "heif", "webp", "bmp"]:
    EXTENSION_TO_TYPE[ext] = Memory.FileType.PHOTO
for ext in ["pdf", "txt", "doc", "docx"]:
    EXTENSION_TO_TYPE[ext] = Memory.FileType.DOCUMENT
# webm can be audio or video; default to audio (most common in browser recordings)
EXTENSION_TO_TYPE["webm"] = Memory.FileType.AUDIO


def _derive_file_type(file_obj):
    """FR-3.2: infer file_type from the uploaded file's extension."""
    name = getattr(file_obj, "name", "") or ""
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return EXTENSION_TO_TYPE.get(ext, Memory.FileType.DOCUMENT)


class MemoryTranscriptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = MemoryTranscription
        fields = [
            "id",
            "provider",
            "detected_language",
            "transcript_text",
            "audio_duration_seconds",
            "avg_confidence",
            "created_at",
        ]
        read_only_fields = fields


class MemorySerializer(serializers.ModelSerializer):
    """Full read serializer — used for list/detail responses."""

    subject_member_name = serializers.SerializerMethodField()
    uploaded_by_username = serializers.CharField(
        source="uploaded_by.username", default="Unknown", read_only=True
    )
    file_size_mb = serializers.SerializerMethodField()
    transcription_detail = MemoryTranscriptionSerializer(read_only=True)

    class Meta:
        model = Memory
        fields = [
            "id",
            "family",
            "subject_member",
            "subject_member_name",
            "uploaded_by",
            "uploaded_by_username",
            "consent_record",
            "title",
            "description",
            "category",
            "memory_date",
            "location",
            "language",
            "file",
            "file_type",
            "file_size",
            "file_size_mb",
            "original_filename",
            "transcription_status",
            "transcript",
            "transcription_detail",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "uploaded_by",
            "file_type",
            "file_size",
            "original_filename",
            "transcription_status",
            "transcript",
            "transcription_detail",
            "created_at",
            "updated_at",
        ]

    def get_subject_member_name(self, obj):
        if obj.subject_member:
            return str(obj.subject_member.user.get_full_name() or obj.subject_member.user.username)
        return None

    def get_file_size_mb(self, obj):
        if obj.file_size:
            return round(obj.file_size / (1024 * 1024), 2)
        return 0


class MemoryUploadSerializer(serializers.ModelSerializer):
    """
    Write serializer for POST /api/memories/upload/.
    Accepts the file + metadata; derives file_type automatically from extension.
    Validates consent gate before saving (FR-3.1).
    """

    class Meta:
        model = Memory
        fields = [
            "id",
            "family",
            "subject_member",
            "consent_record",
            "title",
            "description",
            "category",
            "memory_date",
            "location",
            "language",
            "file",
        ]
        read_only_fields = ["id"]

    # ------------------------------------------------------------------
    # Validation (FR-3.1, FR-3.3)
    # ------------------------------------------------------------------

    def validate(self, attrs):
        family = attrs.get("family")
        subject_member = attrs.get("subject_member")
        consent_record = attrs.get("consent_record")
        file_obj = attrs.get("file")

        # 1. subject_member must belong to the family
        if subject_member and family and subject_member.family_id != family.id:
            raise serializers.ValidationError(
                {"subject_member": "This member does not belong to the given family."}
            )

        # 2. consent_record must be GRANTED and for this subject_member (FR-3.1)
        if consent_record:
            if consent_record.status != ConsentRecord.Status.GRANTED:
                raise serializers.ValidationError(
                    {
                        "consent_record": (
                            "The selected consent record is not in 'granted' status. "
                            "Memory upload requires active, granted consent."
                        )
                    }
                )
            if subject_member and consent_record.subject_member_id != subject_member.id:
                raise serializers.ValidationError(
                    {"consent_record": "This consent record does not belong to the selected subject."}
                )

        # 3. Double-check via feature gates (FR-3.1)
        if subject_member:
            gates = get_feature_gates(subject_member)
            if not gates.get("memory_use_enabled"):
                raise serializers.ValidationError(
                    {
                        "subject_member": (
                            "Memory upload is not allowed — consent has not been granted for this subject."
                        )
                    }
                )

        # 4. Per-type size validation (FR-3.3)
        if file_obj:
            file_type = _derive_file_type(file_obj)
            from .models import SIZE_LIMITS
            limit = SIZE_LIMITS.get(file_type, SIZE_LIMITS["document"])
            if file_obj.size > limit:
                limit_mb = limit // (1024 * 1024)
                raise serializers.ValidationError(
                    {
                        "file": (
                            f"File is too large for type '{file_type}'. "
                            f"Maximum is {limit_mb} MB."
                        )
                    }
                )

        return attrs

    def create(self, validated_data):
        file_obj = validated_data.get("file")
        validated_data["file_type"] = _derive_file_type(file_obj) if file_obj else Memory.FileType.DOCUMENT
        validated_data["original_filename"] = getattr(file_obj, "name", "") if file_obj else ""
        validated_data["file_size"] = file_obj.size if file_obj else 0

        memory = Memory(**validated_data)
        memory.full_clean()
        memory.save()
        return memory
