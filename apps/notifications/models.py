import uuid

from django.conf import settings
from django.db import models

from apps.accounts.models import Family


class Notification(models.Model):
    """
    In-app notifications (SRS 3.7). FR-7.1 = new_memory type today;
    FR-7.2/FR-7.3 (objection window, consent granted/revoked/expiring)
    reuse this same model on Day 28/29.
    """

    class NotificationType(models.TextChoices):
        NEW_MEMORY = "new_memory", "New Memory Uploaded"
        OBJECTION_WINDOW_OPENED = "objection_window_opened", "Objection Window Opened"
        OBJECTION_WINDOW_CLOSING = "objection_window_closing", "Objection Window Closing Soon"
        CONSENT_GRANTED = "consent_granted", "Consent Granted"
        CONSENT_REVOKED = "consent_revoked", "Consent Revoked"
        CONSENT_EXPIRING = "consent_expiring", "Consent Expiring Soon"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications"
    )
    # Nullable + SET_NULL: if the family is later deleted (Day 26), the
    # notification itself stays as a historical record, just unlinked —
    # same "anonymize, don't erase" pattern used for the consent audit log.
    family = models.ForeignKey(
        Family, on_delete=models.SET_NULL, null=True, blank=True, related_name="notifications"
    )
    notification_type = models.CharField(max_length=32, choices=NotificationType.choices)
    title = models.CharField(max_length=200)
    message = models.TextField(blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["recipient", "is_read"])]

    def __str__(self):
        return f"[{self.notification_type}] {self.title} -> {self.recipient}"

    def mark_read(self):
        if not self.is_read:
            from django.utils import timezone
            self.is_read = True
            self.read_at = timezone.now()
            self.save()