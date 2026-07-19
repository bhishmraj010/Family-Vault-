import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from apps.accounts.models import Family, FamilyMember


class ConsentRecord(models.Model):
    """
    Tracks consent for using a family member's memories to build/operate
    their AI persona (SRS 3.2, FR-2.1).

    State machine (allowed transitions enforced in `transition_to`):
        PENDING   -> GRANTED, OBJECTED, EXPIRED
        GRANTED   -> REVOKED
        OBJECTED  -> (terminal; a new ConsentRecord must be created to retry)
        REVOKED   -> (terminal)
        EXPIRED   -> (terminal; a new ConsentRecord must be created to retry)
    """

    class ConsentType(models.TextChoices):
        LIVING_SUBJECT = "living_subject", "Living Subject Consent"
        POSTHUMOUS_FAMILY = "posthumous_family", "Posthumous Family Consensus"
        VOICE = "voice", "Voice Consent"
        VIDEO = "video", "Video Consent"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        GRANTED = "granted", "Granted"
        OBJECTED = "objected", "Objected"
        REVOKED = "revoked", "Revoked"
        EXPIRED = "expired", "Expired"

    ALLOWED_TRANSITIONS = {
        Status.PENDING: {Status.GRANTED, Status.OBJECTED, Status.EXPIRED},
        Status.GRANTED: {Status.REVOKED},
        Status.OBJECTED: set(),
        Status.REVOKED: set(),
        Status.EXPIRED: set(),
    }

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    # Day 26: nullable + SET_NULL so the consent audit trail survives a
    # family-data deletion (accountability is preserved, just anonymized).
    family = models.ForeignKey(
        Family, on_delete=models.SET_NULL, null=True, blank=True, related_name="consent_records"
    )
    subject_member = models.ForeignKey(
        FamilyMember,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="consent_records",
        help_text="The family member whose memories/persona this consent covers.",
    )
    consent_type = models.CharField(max_length=20, choices=ConsentType.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="consents_requested",
    )
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="consents_granted",
        help_text="The living subject themself, or the responding Family Admin for posthumous consensus.",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    # FR-2.3: posthumous objection window — only set for POSTHUMOUS_FAMILY records
    objection_window_ends_at = models.DateTimeField(null=True, blank=True)

    notes = models.TextField(blank=True)

    # FR-2.2: living-subject / voice / video verification (email/SMS link)
    verification_token = models.UUIDField(default=uuid.uuid4, editable=False, null=True, blank=True)
    verification_sent_at = models.DateTimeField(null=True, blank=True)
    verification_expires_at = models.DateTimeField(null=True, blank=True)

    # Day 29: prevents sending duplicate "expiring soon" reminders
    expiry_reminder_sent = models.BooleanField(default=False)

    class Meta:
        indexes = [
            models.Index(fields=["family", "subject_member", "consent_type"]),
        ]

    def __str__(self):
        return f"{self.consent_type} for {self.subject_member} — {self.status}"

    def transition_to(self, new_status, *, actor=None, save=True, detail="", ip_address=None, user_agent=""):
        """
        Enforces the consent state machine and writes an immutable audit
        log entry (who/what/when/device/IP) for every transition. Also
        fires objection-window closed notifications (FR-7.2, Day 28) and
        granted/revoked notifications (FR-7.3, Day 29).
        """
        allowed = self.ALLOWED_TRANSITIONS.get(self.status, set())
        if new_status not in allowed:
            raise ValidationError(
                f"Cannot transition ConsentRecord from '{self.status}' to '{new_status}'."
            )

        action_map = {
            self.Status.GRANTED: (
                ConsentAuditLog.Action.VERIFIED if self.consent_type in (
                    self.ConsentType.LIVING_SUBJECT, self.ConsentType.VOICE, self.ConsentType.VIDEO,
                )
                else ConsentAuditLog.Action.AUTO_GRANTED
            ),
            self.Status.OBJECTED: ConsentAuditLog.Action.OBJECTED,
            self.Status.REVOKED: ConsentAuditLog.Action.REVOKED,
            self.Status.EXPIRED: ConsentAuditLog.Action.EXPIRED,
        }

        previous_status = self.status
        self.status = new_status
        self.responded_at = timezone.now()
        if actor is not None:
            self.granted_by = actor
        if save:
            self.save()

        ConsentAuditLog.objects.create(
            consent_record=self,
            action=action_map.get(new_status, ConsentAuditLog.Action.CREATED),
            actor=actor,
            previous_status=previous_status,
            new_status=new_status,
            detail=detail,
            ip_address=ip_address,
            user_agent=user_agent[:500],
        )

        # FR-7.2 (exit): objection window closing, either by auto-grant or objection.
        if (
            self.consent_type == self.ConsentType.POSTHUMOUS_FAMILY
            and previous_status == self.Status.PENDING
            and new_status in (self.Status.GRANTED, self.Status.OBJECTED)
            and self.family_id is not None
        ):
            from apps.notifications.services import notify_objection_window_closed
            resolution = (
                "granted automatically (no objections raised)" if new_status == self.Status.GRANTED
                else "objected — this request has been stopped"
            )
            notify_objection_window_closed(self, resolution)

        # FR-7.3: consent granted via self-verification (living_subject/voice/video).
        # Posthumous auto-grant is already covered by the objection-window
        # notification above, so it's deliberately excluded here to avoid
        # sending two notifications for the same event.
        if (
            new_status == self.Status.GRANTED
            and self.consent_type in (
                self.ConsentType.LIVING_SUBJECT, self.ConsentType.VOICE, self.ConsentType.VIDEO,
            )
            and self.family_id is not None
        ):
            from apps.notifications.services import notify_consent_granted
            notify_consent_granted(self)

        # FR-7.3: consent revoked.
        if new_status == self.Status.REVOKED and self.family_id is not None:
            from apps.notifications.services import notify_consent_revoked
            notify_consent_revoked(self, actor)

        return self


class ConsentAuditLog(models.Model):
    """
    FR-2.5: Immutable, append-only log of every consent state change —
    captures who, what, when, from what device, and from what IP. Rows
    can be created but never updated or deleted (enforced below).
    """

    class Action(models.TextChoices):
        CREATED = "created", "Created"
        VERIFIED = "verified", "Verified (living subject)"
        OBJECTED = "objected", "Objected"
        REVOKED = "revoked", "Revoked"
        AUTO_GRANTED = "auto_granted", "Auto-granted (objection window closed)"
        EXPIRED = "expired", "Expired"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    consent_record = models.ForeignKey(ConsentRecord, on_delete=models.PROTECT, related_name="audit_log")

    action = models.CharField(max_length=20, choices=Action.choices)             # WHAT
    actor = models.ForeignKey(                                                    # WHO
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        help_text="Null for system-driven actions (e.g. objection window auto-expiry).",
    )
    timestamp = models.DateTimeField(auto_now_add=True)                           # WHEN

    ip_address = models.GenericIPAddressField(null=True, blank=True)              # IP
    user_agent = models.CharField(max_length=500, blank=True)                     # DEVICE

    previous_status = models.CharField(max_length=20, blank=True)
    new_status = models.CharField(max_length=20)
    detail = models.TextField(blank=True)

    class Meta:
        ordering = ["-timestamp"]

    def __str__(self):
        return f"[{self.timestamp:%Y-%m-%d %H:%M}] {self.consent_record_id} {self.action} by {self.actor_id}"

    def save(self, *args, **kwargs):
        if self.pk and ConsentAuditLog.objects.filter(pk=self.pk).exists():
            raise ValidationError("ConsentAuditLog entries are immutable and cannot be updated.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("ConsentAuditLog entries are immutable and cannot be deleted.")