from rest_framework import serializers
from .models import Invite

from .models import Family, FamilyMember
from .models import FamilyRelationship


class FamilySerializer(serializers.ModelSerializer):
    class Meta:
        model = Family
        fields = ["id", "name", "created_by", "created_at", "updated_at"]
        read_only_fields = ["id", "created_by", "created_at", "updated_at"]


class FamilyMemberSerializer(serializers.ModelSerializer):
    class Meta:
        model = FamilyMember
        fields = ["id", "family", "user", "role", "joined_at"]
        read_only_fields = ["id", "joined_at"]

class InviteCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Invite
        fields = ["id", "family", "email", "role", "status", "created_at", "expires_at", "token"]
        read_only_fields = ["id", "status", "created_at", "expires_at", "token"]


class InviteAcceptSerializer(serializers.Serializer):
    token = serializers.UUIDField()

class FamilyRelationshipSerializer(serializers.ModelSerializer):
    class Meta:
        model = FamilyRelationship
        fields = ["id", "family", "from_member", "to_member", "relation_type", "created_at"]
        read_only_fields = ["id", "created_at"]


class FamilyTreeSerializer(serializers.Serializer):
    """Read-only graph view: nodes = members, edges = relationships (FR-1.4)."""
    members = FamilyMemberSerializer(many=True)
    relationships = FamilyRelationshipSerializer(many=True)