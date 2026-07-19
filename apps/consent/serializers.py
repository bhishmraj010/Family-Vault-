from rest_framework import serializers
from .models import ConsentAuditLog
from .models import ConsentRecord


class ConsentRecordCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ConsentRecord
        fields = ["id", "family", "subject_member", "consent_type", "status", "notes", "created_at"]
        read_only_fields = ["id", "status", "created_at"]


class ConsentRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = ConsentRecord
        fields = [
            "id", "family", "subject_member", "consent_type", "status",
            "requested_by", "granted_by", "created_at", "updated_at",
            "responded_at", "objection_window_ends_at", "notes",
        ]
        read_only_fields = fields


class ConsentVerifySerializer(serializers.Serializer):
    token = serializers.UUIDField()

class ConsentObjectionSerializer(serializers.Serializer):
    consent_id = serializers.UUIDField()
    reason = serializers.CharField(required=False, allow_blank=True, default="")

class ConsentRevokeSerializer(serializers.Serializer):
    consent_id = serializers.UUIDField()
    reason = serializers.CharField(required=False, allow_blank=True, default="")

class ConsentAuditLogSerializer(serializers.ModelSerializer):
    actor_username = serializers.CharField(source="actor.username", default="System", read_only=True)
    consent_type = serializers.CharField(source="consent_record.consent_type", read_only=True)
    subject_member = serializers.UUIDField(source="consent_record.subject_member_id", read_only=True)

    class Meta:
        model = ConsentAuditLog
        fields = [
            "id", "consent_record", "subject_member", "consent_type", "action",
            "actor", "actor_username", "timestamp", "ip_address", "user_agent",
            "previous_status", "new_status", "detail",
        ]
        read_only_fields = fields