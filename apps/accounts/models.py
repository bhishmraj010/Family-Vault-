from django.contrib.auth.models import AbstractUser
from django.conf import settings
from django.db import models
import uuid
from django.utils import timezone
from datetime import timedelta


class User(AbstractUser):
    """
    Custom user model, swapped in on Day 2 (project setup) so AUTH_USER_MODEL
    never needs to change later. Role/Family fields land on Day 5 per FR-1.1.
    """
    pass


class Family(models.Model):
    """
    A family workspace — the top-level container for members, consent
    records, and memories (SRS 3.1, FR-1.1).
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="families_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name


class FamilyMember(models.Model):
    """
    Links a User to a Family with a specific role (SRS 3.1, FR-1.3).
    """
    class Role(models.TextChoices):
        ADMIN = "admin", "Family Admin"
        MEMBER = "member", "Member"
        SUBJECT = "subject", "Subject (person being remembered)"
        CHILD = "child", "Child"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    family = models.ForeignKey(Family, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="family_memberships",
    )
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.MEMBER)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("family", "user")

    def __str__(self):
        return f"{self.user} - {self.family} ({self.role})"
    
class Invite(models.Model):
    """
    Family Admin invite-member flow via email/link (SRS 3.1, FR-1.2).
    An Admin creates an Invite for an email + role; the recipient clicks
    a link containing the token to join the family.
    """
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        EXPIRED = "expired", "Expired"
        REVOKED = "revoked", "Revoked"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    family = models.ForeignKey(Family, on_delete=models.CASCADE, related_name="invites")
    email = models.EmailField()
    role = models.CharField(max_length=20, choices=FamilyMember.Role.choices, default=FamilyMember.Role.MEMBER)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="invites_sent",
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    def __str__(self):
        return f"Invite({self.email} -> {self.family}, {self.status})"
    
class FamilyRelationship(models.Model):
    """
    Directed edge between two FamilyMembers, used to render the family
    tree (SRS 3.1, FR-1.4).
    """
    class RelationType(models.TextChoices):
        PARENT_OF = "parent_of", "Parent of"
        SPOUSE_OF = "spouse_of", "Spouse of"
        SIBLING_OF = "sibling_of", "Sibling of"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    family = models.ForeignKey(Family, on_delete=models.CASCADE, related_name="relationships")
    from_member = models.ForeignKey(
        FamilyMember, on_delete=models.CASCADE, related_name="relationships_from"
    )
    to_member = models.ForeignKey(
        FamilyMember, on_delete=models.CASCADE, related_name="relationships_to"
    )
    relation_type = models.CharField(max_length=20, choices=RelationType.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("from_member", "to_member", "relation_type")

    def __str__(self):
        return f"{self.from_member} -{self.relation_type}-> {self.to_member}"