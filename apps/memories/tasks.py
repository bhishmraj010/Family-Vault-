"""
Celery tasks for the memories app.

Day 12 — integrate Whisper speech-to-text API (FR-4.1)
Day 13 — async transcription via Celery with retry (FR-4.2)
Day 14 — notify complete/failed (FR-4.3)

The task is registered with autoretry so transient API errors are retried
automatically (up to 3 times, exponential back-off).
"""
import logging

from celery import shared_task
from django.conf import settings

logger = logging.getLogger(__name__)


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_kwargs={"max_retries": 3},
    retry_backoff=True,         # 1s, 2s, 4s between retries
    retry_backoff_max=60,       # cap at 60 s
    name="memories.transcribe_memory",
)
def transcribe_memory(self, memory_id: str) -> dict:
    """
    FR-4.2: asynchronous Whisper transcription.

    1. Load the Memory row and mark IN_PROGRESS.
    2. Open the media file and POST it to OpenAI Whisper.
    3. Persist the transcript text + detail record.
    4. Notify family members of completion (FR-4.3).
    5. On failure after all retries, mark FAILED and notify.
    """
    from .models import Memory, MemoryTranscription
    from apps.notifications.services import (
        notify_transcription_complete,
        notify_transcription_failed,
    )

    try:
        memory = Memory.objects.select_related(
            "family", "subject_member__user", "uploaded_by"
        ).get(pk=memory_id)
    except Memory.DoesNotExist:
        logger.error("transcribe_memory: Memory %s not found.", memory_id)
        return {"status": "error", "detail": f"Memory {memory_id} not found."}

    if not memory.is_transcribable:
        logger.info(
            "transcribe_memory: Memory %s (%s) is not audio/video — skipping.",
            memory_id,
            memory.file_type,
        )
        return {"status": "skipped", "reason": "not_audio_video"}

    # Mark as in-progress so the UI can show a spinner
    memory.mark_transcription_started()
    logger.info("transcribe_memory: Starting transcription for memory %s.", memory_id)

    try:
        transcript_text, detail = _call_whisper(memory)
    except Exception as exc:
        logger.exception(
            "transcribe_memory: Whisper call failed for memory %s (attempt %d).",
            memory_id,
            self.request.retries + 1,
        )
        # If we still have retries left, let Celery retry
        if self.request.retries < self.max_retries:
            raise  # triggers autoretry

        # All retries exhausted — mark failed and notify
        memory.mark_transcription_failed()
        try:
            notify_transcription_failed(memory)
        except Exception:
            logger.exception("transcribe_memory: notification failed after task failure.")
        return {"status": "failed", "memory_id": memory_id, "error": str(exc)}

    # Persist transcript on the Memory row
    memory.mark_transcription_complete(transcript_text)

    # Persist detailed transcription record
    MemoryTranscription.objects.update_or_create(
        memory=memory,
        defaults={
            "provider": "openai_whisper",
            "detected_language": detail.get("language", ""),
            "transcript_text": transcript_text,
            "audio_duration_seconds": detail.get("duration"),
            "avg_confidence": _avg_confidence(detail.get("segments", [])),
            "raw_response": detail,
        },
    )

    # FR-4.3: notify family members
    try:
        notify_transcription_complete(memory)
    except Exception:
        logger.exception("transcribe_memory: completion notification failed.")

    logger.info(
        "transcribe_memory: Completed for memory %s. Language: %s.",
        memory_id,
        detail.get("language", "unknown"),
    )
    return {
        "status": "completed",
        "memory_id": memory_id,
        "language": detail.get("language", ""),
        "chars": len(transcript_text),
    }


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _call_whisper(memory) -> tuple[str, dict]:
    """
    POST the media file to the OpenAI Whisper API (transcriptions endpoint).
    Returns (transcript_text, raw_response_dict).

    Falls back to a stub if OPENAI_API_KEY is not configured, so the
    project stays locally runnable without an API key (Day 2 rule).
    """
    api_key = getattr(settings, "OPENAI_API_KEY", None)
    if not api_key:
        logger.warning(
            "_call_whisper: OPENAI_API_KEY not set. Returning stub transcript."
        )
        stub = "[Transcript unavailable — set OPENAI_API_KEY to enable Whisper]"
        return stub, {"language": "unknown", "duration": None, "segments": []}

    import openai  # only imported when the key is present

    client = openai.OpenAI(api_key=api_key)

    # Open the file from storage
    with memory.file.open("rb") as fh:
        # Whisper requires the filename to infer the codec
        filename = memory.original_filename or memory.file.name.split("/")[-1]
        language = memory.language if memory.language != "auto" else None

        kwargs = {
            "model": "whisper-1",
            "file": (filename, fh),
            "response_format": "verbose_json",
        }
        if language:
            kwargs["language"] = language

        response = client.audio.transcriptions.create(**kwargs)

    raw = response.model_dump() if hasattr(response, "model_dump") else dict(response)
    text = raw.get("text", "")
    return text, raw


def _avg_confidence(segments: list) -> float | None:
    """Compute mean avg_logprob across Whisper segments as a rough confidence."""
    if not segments:
        return None
    import math
    logprobs = [s.get("avg_logprob", 0) for s in segments if "avg_logprob" in s]
    if not logprobs:
        return None
    # Convert log-probability to 0–1 range (clamped)
    return round(min(1.0, math.exp(sum(logprobs) / len(logprobs))), 4)
