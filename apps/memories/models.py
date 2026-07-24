"""
Memory model — core data entity for the AI & Memory Pipeline track.

SRS Section 3.3 — Memory Upload & Management
FR-3.1  Every memory must be linked to a subject_member + a granted ConsentRecord
FR-3.2  Supported file types: audio, video, photo, document
FR-3.3  File type/size validation (max sizes per type)
FR-3.4  Metadata: date, uploader, category, consent linkage
FR-4.1  Transcript stored on the Memory itself after Whisper processing
FR-4.2  Transcription is asynchronous (Celery); status tracked here
FR-4.3  Processing complete/failed notified via notifications service
"""
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models
from django.utils import timezone

from apps.accounts.models import Family, FamilyMember
from apps.consent.models import ConsentRecord


# ---------------------------------------------------------------------------
# File-type / size constants (FR-3.2, FR-3.3)
# ---------------------------------------------------------------------------

ALLOWED_AUDIO_EXTENSIONS = ["mp3", "wav", "m4a", "ogg", "flac", "aac", "opus", "webm"]
ALLOWED_VIDEO_EXTENSIONS = ["mp4", "mov", "avi", "mkv", "webm", "m4v"]
ALLOWED_PHOTO_EXTENSIONS = ["jpg", "jpeg", "png", "gif", "heic", "heif", "webp", "bmp"]
ALLOWED_DOCUMENT_EXTENSIONS = ["pdf", "txt", "doc", "docx"]

# Max file sizes in bytes (FR-3.3)
MAX_AUDIO_SIZE_MB = int(getattr(settings, "MAX_AUDIO_SIZE_MB", 100))
MAX_VIDEO_SIZE_MB = int(getattr(settings, "MAX_VIDEO_SIZE_MB", 500))
MAX_PHOTO_SIZE_MB = int(getattr(settings, "MAX_PHOTO_SIZE_MB", 20))
MAX_DOCUMENT_SIZE_MB = int(getattr(settings, "MAX_DOCUMENT_SIZE_MB", 10))

SIZE_LIMITS = {
    "audio": MAX_AUDIO_SIZE_MB * 1024 * 1024,
    "video": MAX_VIDEO_SIZE_MB * 1024 * 1024,
    "photo": MAX_PHOTO_SIZE_MB * 1024 * 1024,
    "document": MAX_DOCUMENT_SIZE_MB * 1024 * 1024,
}

ALL_ALLOWED_EXTENSIONS = (
    ALLOWED_AUDIO_EXTENSIONS
    + ALLOWED_VIDEO_EXTENSIONS
    + ALLOWED_PHOTO_EXTENSIONS
    + ALLOWED_DOCUMENT_EXTENSIONS
)


def validate_file_size(file):
    """FR-3.3: reject oversized files; the per-type limit is enforced in Memory.clean()."""
    max_total = SIZE_LIMITS["video"]  # largest allowed ceiling
    if file.size > max_total:
        raise ValidationError(
            f"File too large ({file.size // (1024 * 1024)} MB). "
            f"Maximum allowed is {max_total // (1024 * 1024)} MB."
        )


def memory_file_path(instance, filename):
    """
    Organises uploaded files under:
      media/memories/<family_id>/<subject_member_id>/<memory_id>/<filename>
    """
    return (
        f"memories/{instance.family_id}/{instance.subject_member_id}"
        f"/{instance.id}/{filename}"
    )


class Memory(models.Model):
    """
    A single uploaded memory item — audio, video, photo, or document —
    linked to a subject family-member with a granted consent record.

    SRS 3.3  FR-3.1 – FR-3.4, FR-4.1 – FR-4.3
    """

    # -----------------------------------------------------------------------
    # File type choices (FR-3.2)
    # -----------------------------------------------------------------------
    class FileType(models.TextChoices):
        AUDIO = "audio", "Audio"
        VIDEO = "video", "Video"
        PHOTO = "photo", "Photo"
        DOCUMENT = "document", "Document"

    # -----------------------------------------------------------------------
    # Category choices (FR-3.4, Day 4)
    # -----------------------------------------------------------------------
    class Category(models.TextChoices):
        CHILDHOOD = "childhood", "Childhood"
        WEDDING = "wedding", "Wedding"
        FESTIVAL = "festival", "Festival/Celebration"
        TRAVEL = "travel", "Travel"
        FAMILY_GATHERING = "family_gathering", "Family Gathering"
        ACHIEVEMENT = "achievement", "Achievement"
        DAILY_LIFE = "daily_life", "Daily Life"
        LAST_DAYS = "last_days", "Final Days / Farewell"
        OTHER = "other", "Other"

    # -----------------------------------------------------------------------
    # Transcription status (FR-4.2)
    # -----------------------------------------------------------------------
    class TranscriptionStatus(models.TextChoices):
        NOT_APPLICABLE = "not_applicable", "Not Applicable"  # photo/document
        PENDING = "pending", "Pending"
        IN_PROGRESS = "in_progress", "In Progress"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    # FR-3.1: every memory belongs to a family and is attributed to a subject
    family = models.ForeignKey(
        Family, on_delete=models.CASCADE, related_name="memories"
    )
    subject_member = models.ForeignKey(
        FamilyMember,
        on_delete=models.CASCADE,
        related_name="memories_as_subject",
        help_text="The family member being remembered.",
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="uploaded_memories",
    )

    # FR-3.1: consent gate — the granted ConsentRecord that unlocked this upload
    consent_record = models.ForeignKey(
        ConsentRecord,
        on_delete=models.PROTECT,
        related_name="memories",
        help_text="The granted ConsentRecord that authorises using this memory.",
    )

    # --- Core metadata (FR-3.4) ---
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    category = models.CharField(
        max_length=30, choices=Category.choices, default=Category.OTHER
    )
    memory_date = models.DateField(
        null=True,
        blank=True,
        help_text="When the event in this memory occurred (optional).",
    )
    location = models.CharField(max_length=255, blank=True)
    language = models.CharField(
        max_length=20,
        default="auto",
        help_text="Primary spoken language (e.g. 'hi', 'en', 'auto'). Used as Whisper hint.",
    )

    # --- File (FR-3.2, FR-3.3) ---
    file = models.FileField(
        upload_to=memory_file_path,
        validators=[
            FileExtensionValidator(allowed_extensions=ALL_ALLOWED_EXTENSIONS),
            validate_file_size,
        ],
    )
    file_type = models.CharField(max_length=10, choices=FileType.choices)
    file_size = models.PositiveBigIntegerField(
        default=0, help_text="File size in bytes, stored on upload."
    )
    original_filename = models.CharField(max_length=255, blank=True)

    # --- Transcription (FR-4.1, FR-4.2) ---
    transcription_status = models.CharField(
        max_length=20,
        choices=TranscriptionStatus.choices,
        default=TranscriptionStatus.NOT_APPLICABLE,
    )
    transcript = models.TextField(
        blank=True,
        help_text="Raw transcript from Whisper, populated after async task completes.",
    )

    # --- Timestamps ---
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["family", "subject_member"]),
            models.Index(fields=["family", "category"]),
            models.Index(fields=["transcription_status"]),
        ]

    def __str__(self):
        return f"[{self.file_type}] {self.title} — {self.subject_member}"

    # -----------------------------------------------------------------------
    # FR-3.3: per-type file size validation
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()
        if self.file and self.file_type:
            limit = SIZE_LIMITS.get(self.file_type, SIZE_LIMITS["document"])
            size = getattr(self.file, "size", self.file_size or 0)
            if size > limit:
                limit_mb = limit // (1024 * 1024)
                actual_mb = size // (1024 * 1024)
                raise ValidationError(
                    {
                        "file": (
                            f"{self.get_file_type_display()} files must be under {limit_mb} MB. "
                            f"Uploaded file is {actual_mb} MB."
                        )
                    }
                )

    def save(self, *args, **kwargs):
        # Persist file_size from the in-memory file if available
        if self.file and hasattr(self.file, "size") and self.file.size:
            self.file_size = self.file.size
        if self.file:
            self.original_filename = self.original_filename or getattr(self.file, "name", "")
        super().save(*args, **kwargs)

    # -----------------------------------------------------------------------
    # Helpers
    # -----------------------------------------------------------------------
    def mark_transcription_started(self):
        self.transcription_status = self.TranscriptionStatus.IN_PROGRESS
        self.save(update_fields=["transcription_status", "updated_at"])

    def mark_transcription_complete(self, transcript_text):
        self.transcript = transcript_text
        self.transcription_status = self.TranscriptionStatus.COMPLETED
        self.save(update_fields=["transcript", "transcription_status", "updated_at"])

    def mark_transcription_failed(self):
        self.transcription_status = self.TranscriptionStatus.FAILED
        self.save(update_fields=["transcription_status", "updated_at"])

    @property
    def is_transcribable(self):
        """Audio and video files can be sent to Whisper; photos/documents cannot."""
        return self.file_type in (self.FileType.AUDIO, self.FileType.VIDEO)


class MemoryTranscription(models.Model):
    """
    Stores the detailed transcription record produced by Whisper (FR-4.1, FR-4.2).
    Separate from Memory.transcript so the raw model response is preserved
    without bloating the main memory row.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    memory = models.OneToOneField(
        Memory, on_delete=models.CASCADE, related_name="transcription_detail"
    )
    provider = models.CharField(
        max_length=50,
        default="openai_whisper",
        help_text="Which STT provider produced this transcript.",
    )
    detected_language = models.CharField(max_length=20, blank=True)
    transcript_text = models.TextField()
    # Whisper returns a duration in seconds
    audio_duration_seconds = models.FloatField(null=True, blank=True)
    # Whisper returns per-segment confidence; we store the average
    avg_confidence = models.FloatField(null=True, blank=True)
    raw_response = models.JSONField(
        default=dict,
        blank=True,
        help_text="Full JSON response from the STT provider (for debugging).",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Transcription for {self.memory} [{self.provider}]"
