"""
Notification service functions.
Original: Bhishmraj track (consent + family notifications).
Extended: Sage track — transcription complete/failed notifications (FR-4.3).
"""
from apps.accounts.models import FamilyMember

from .models import Notification


def notify_family_members(family, notification_type, title, message, exclude_user=None):
    """
    Creates one Notification per family member (optionally skipping the
    person who triggered the event, e.g. the uploader shouldn't be
    notified about their own upload).
    """
    members = FamilyMember.objects.filter(family=family).select_related("user")
    if exclude_user is not None:
        members = members.exclude(user=exclude_user)

    notifications = [
        Notification(
            recipient=member.user,
            family=family,
            notification_type=notification_type,
            title=title,
            message=message,
        )
        for member in members
    ]
    return Notification.objects.bulk_create(notifications)


def notify_new_memory_uploaded(family, uploader, subject_member, memory_description=""):
    """
    FR-7.1: called whenever a memory is uploaded for a subject. Sujal's
    real Memory Upload view (apps/memories) will call this one line once
    it exists — nothing else needs to change here.
    """
    title = f"New memory added for {subject_member}"
    message = (
        f"{uploader.username} uploaded a new memory"
        f"{f': {memory_description}' if memory_description else '.'}"
    )
    return notify_family_members(
        family, Notification.NotificationType.NEW_MEMORY, title, message, exclude_user=uploader
    )


def notify_objection_window_opened(consent_record):
    """FR-7.2 (enter): a posthumous_family consent request just opened its 7-day objection window."""
    if consent_record.family is None:
        return []
    title = f"Objection window open: {consent_record.subject_member}"
    message = (
        f"A posthumous persona consent request was opened for {consent_record.subject_member} "
        f"in the '{consent_record.family.name}' family. Any family member can object within 7 days "
        f"(by {consent_record.objection_window_ends_at:%d %b %Y, %H:%M UTC}). "
        f"If no one objects, consent will be automatically granted."
    )
    return notify_family_members(
        consent_record.family, Notification.NotificationType.OBJECTION_WINDOW_OPENED, title, message
    )


def notify_objection_window_closed(consent_record, resolution):
    """FR-7.2 (exit): the objection window closed — either auto-granted or objected."""
    if consent_record.family is None:
        return []
    title = f"Objection window closed: {consent_record.subject_member}"
    message = f"The objection window for {consent_record.subject_member}'s posthumous consent has closed — {resolution}."
    return notify_family_members(
        consent_record.family, Notification.NotificationType.OBJECTION_WINDOW_CLOSING, title, message
    )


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
    title = "Reminder: consent request expiring soon"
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


# ---------------------------------------------------------------------------
# Sage track — Memory Transcription notifications (FR-4.3 / Day 14)
# ---------------------------------------------------------------------------


def notify_transcription_complete(memory):
    """
    FR-4.3 / Day 14: notify family members when a memory's audio/video
    transcription has completed successfully.
    Called by the transcribe_memory Celery task on success.
    """
    if memory.family is None:
        return []
    title = f"Transcript ready: {memory.title}"
    message = (
        f"The transcript for '{memory.title}' (uploaded for "
        f"{memory.subject_member}) is now available and ready for use."
    )
    return notify_family_members(
        memory.family,
        Notification.NotificationType.NEW_MEMORY,
        title,
        message,
        exclude_user=memory.uploaded_by,
    )


def notify_transcription_failed(memory):
    """
    FR-4.3 / Day 14: notify the uploader when transcription has failed
    after all retries so they can re-upload or investigate.
    """
    if memory.uploaded_by is None:
        return []
    title = f"Transcription failed: {memory.title}"
    message = (
        f"We were unable to transcribe '{memory.title}'. "
        f"Please try re-uploading the file, or check the file format and quality."
    )
    return Notification.objects.create(
        recipient=memory.uploaded_by,
        family=memory.family,
        notification_type=Notification.NotificationType.NEW_MEMORY,
        title=title,
        message=message,
    )
