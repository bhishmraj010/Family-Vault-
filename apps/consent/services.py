from .models import ConsentRecord


def get_feature_gates(subject_member):
    """
    FR-2.6/FR-2.7 (+ Day 18 gating): the single source of truth for
    whether memory use / Voice Chat / Video Chat are currently allowed
    for a subject. Used by both the read-only status endpoint and the
    enforcement permission classes below, so the two can never drift.
    """
    from .views import _finalize_expired_objection_windows  # local import avoids a circular import

    qs = ConsentRecord.objects.filter(subject_member=subject_member)
    _finalize_expired_objection_windows(qs)

    def is_granted(consent_type):
        return qs.filter(consent_type=consent_type, status=ConsentRecord.Status.GRANTED).exists()

    return {
        "memory_use_enabled": is_granted(ConsentRecord.ConsentType.LIVING_SUBJECT)
            or is_granted(ConsentRecord.ConsentType.POSTHUMOUS_FAMILY),
        "voice_chat_enabled": is_granted(ConsentRecord.ConsentType.VOICE),
        "video_chat_enabled": is_granted(ConsentRecord.ConsentType.VIDEO),
    }
def notify_consent_granted(consent_record):
    """FR-7.3: a living_subject/voice/video consent was granted via self-verification."""
    if consent_record.family is None:
        return []
    title = f"Consent granted: {consent_record.get_consent_type_display()}"
    message = (
        f"{consent_record.subject_member} granted '{consent_record.get_consent_type_display()}' "
        f"for the '{consent_record.family.name}' family."
    )
    return notify_family_members(
        consent_record.family, Notification.NotificationType.CONSENT_GRANTED, title, message
    )


def notify_consent_revoked(consent_record, revoked_by_user):
    """FR-7.3: a granted consent was revoked."""
    if consent_record.family is None:
        return []
    who = revoked_by_user.username if revoked_by_user else "someone"
    title = f"Consent revoked: {consent_record.get_consent_type_display()}"
    message = (
        f"{who} revoked '{consent_record.get_consent_type_display()}' for "
        f"{consent_record.subject_member} in the '{consent_record.family.name}' family. "
        f"This takes effect immediately."
    )
    return notify_family_members(
        consent_record.family, Notification.NotificationType.CONSENT_REVOKED, title, message
    )


def notify_consent_expiring(consent_record, hours_left):
    """FR-7.3: a self-verification link (living_subject/voice/video) is about to expire unused."""
    if consent_record.family is None or consent_record.subject_member is None:
        return []
    subject_user = consent_record.subject_member.user
    title = f"Reminder: consent request expiring soon"
    message = (
        f"Your '{consent_record.get_consent_type_display()}' request for "
        f"'{consent_record.family.name}' expires in about {hours_left} hour(s) — "
        f"please confirm it if you still want to grant this consent."
    )
    return Notification.objects.create(
        recipient=subject_user,
        family=consent_record.family,
        notification_type=Notification.NotificationType.CONSENT_EXPIRING,
        title=title,
        message=message,
    )