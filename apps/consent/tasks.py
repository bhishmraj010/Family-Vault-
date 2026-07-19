from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from .models import ConsentRecord


@shared_task
def check_expiring_consent_verifications():
    """
    FR-7.3: finds PENDING living_subject/voice/video consent requests
    whose 48-hour verification link expires within the next 6 hours,
    and sends one reminder each (expiry_reminder_sent prevents repeats).

    Not yet on a schedule — Celery Beat isn't running in this project's
    docker-compose (only a plain `worker`). This can be called manually
    (see the admin-triggered endpoint) until Beat is added alongside the
    Kubernetes deployment work later.
    """
    from apps.notifications.services import notify_consent_expiring

    soon = timezone.now() + timedelta(hours=6)
    candidates = ConsentRecord.objects.filter(
        status=ConsentRecord.Status.PENDING,
        consent_type__in=[
            ConsentRecord.ConsentType.LIVING_SUBJECT,
            ConsentRecord.ConsentType.VOICE,
            ConsentRecord.ConsentType.VIDEO,
        ],
        verification_expires_at__isnull=False,
        verification_expires_at__lte=soon,
        verification_expires_at__gt=timezone.now(),
        expiry_reminder_sent=False,
    )

    notified = 0
    for consent in candidates:
        hours_left = max(1, int((consent.verification_expires_at - timezone.now()).total_seconds() // 3600))
        notify_consent_expiring(consent, hours_left)
        consent.expiry_reminder_sent = True
        consent.save(update_fields=["expiry_reminder_sent"])
        notified += 1

    return f"Sent {notified} expiry reminder(s)."