"""
Celery tasks for the persona_chat app.
Currently thin — heavy AI work is done synchronously in the view
(response latency is already bounded by the OpenAI API call).
Async tasks here handle fire-and-forget post-processing.
"""
import logging

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(name="persona_chat.generate_voice_async")
def generate_voice_async(message_id: str) -> dict:
    """
    Day 27 / FR-5.6: generate voice audio for an assistant ChatMessage
    that was created synchronously but needs audio generated in the background.
    Updates the ChatMessage.audio_url when done.
    """
    from .models import ChatMessage
    from .services import synthesize_voice

    try:
        msg = ChatMessage.objects.select_related(
            "session__subject_member__ai_persona"
        ).get(pk=message_id)
    except ChatMessage.DoesNotExist:
        logger.error("generate_voice_async: ChatMessage %s not found.", message_id)
        return {"status": "error"}

    try:
        persona = msg.session.subject_member.ai_persona
        voice_model_id = persona.voice_model_id
    except Exception:
        logger.warning("generate_voice_async: no persona/voice_model_id for message %s.", message_id)
        return {"status": "skipped"}

    audio_url = synthesize_voice(msg.content, voice_model_id)
    if audio_url:
        msg.audio_url = audio_url
        msg.save(update_fields=["audio_url"])
        logger.info("generate_voice_async: audio generated for message %s.", message_id)
        return {"status": "done", "audio_url": audio_url}

    return {"status": "no_audio"}


@shared_task(name="persona_chat.generate_avatar_async")
def generate_avatar_async(message_id: str) -> dict:
    """
    Day 28 / FR-5.7: generate a talking-avatar video for an assistant
    ChatMessage in the background. Updates ChatMessage.video_url when done.
    """
    from .models import ChatMessage
    from .services import generate_avatar_video

    try:
        msg = ChatMessage.objects.select_related(
            "session__subject_member__ai_persona"
        ).get(pk=message_id)
    except ChatMessage.DoesNotExist:
        logger.error("generate_avatar_async: ChatMessage %s not found.", message_id)
        return {"status": "error"}

    try:
        persona = msg.session.subject_member.ai_persona
        avatar_model_id = persona.avatar_model_id
    except Exception:
        logger.warning("generate_avatar_async: no persona/avatar_model_id for message %s.", message_id)
        return {"status": "skipped"}

    video_url = generate_avatar_video(msg.content, avatar_model_id)
    if video_url:
        msg.video_url = video_url
        msg.save(update_fields=["video_url"])
        logger.info("generate_avatar_async: video URL set for message %s.", message_id)
        return {"status": "done", "video_url": video_url}

    return {"status": "no_video"}
