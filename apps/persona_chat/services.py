"""
AI services for the persona_chat app.

Day 15 — RAG retrieval pipeline: index transcripts/memories for search
Day 16 — Retrieval-augmented response generation (memory-grounded)
Day 17 — General AI response fallback for non-memory questions (hybrid, FR-5.3)
Day 18 — Citation/source reference display for memory-grounded answers
Day 23 — Tone/mood classification for incoming messages (FR-6.5)
Day 24 — Tone-adaptive response styling (FR-6.2)
Day 25 — Distress-signal detection and protective resource surfacing (FR-6.3)
Day 27 — Voice synthesis (FR-5.6)
Day 28 — Talking avatar / lip-sync (FR-5.7)

All OpenAI calls degrade gracefully to stubs when OPENAI_API_KEY is not set,
so the project stays locally runnable (FR Day-2 rule).
"""
from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

from django.conf import settings

if TYPE_CHECKING:
    from apps.accounts.models import FamilyMember
    from apps.memories.models import Memory
    from .models import ChatSession

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# RAG: memory retrieval pipeline (Day 15)
# ---------------------------------------------------------------------------

def retrieve_relevant_memories(
    subject_member: "FamilyMember",
    user_query: str,
    top_k: int = 5,
) -> list["Memory"]:
    """
    FR-5.2 / Day 15: retrieve the most relevant memories for a given user
    query.  Uses keyword scoring against title, description, and transcript.
    A future upgrade could swap this for pgvector semantic search.
    """
    from apps.memories.models import Memory

    candidates = Memory.objects.filter(
        subject_member=subject_member,
        transcription_status__in=[
            Memory.TranscriptionStatus.COMPLETED,
            Memory.TranscriptionStatus.NOT_APPLICABLE,
        ],
    ).only("id", "title", "description", "transcript", "category", "memory_date", "file_type")

    if not candidates.exists():
        return []

    query_words = set(re.sub(r"[^\w\s]", "", user_query.lower()).split())
    if not query_words:
        # No query words — just return the most recent memories
        return list(candidates.order_by("-memory_date", "-created_at")[:top_k])

    scored = []
    for memory in candidates:
        haystack = " ".join(
            filter(
                None,
                [
                    memory.title or "",
                    memory.description or "",
                    memory.transcript or "",
                    memory.category or "",
                ],
            )
        ).lower()
        score = sum(1 for w in query_words if w in haystack)
        if score > 0:
            scored.append((score, memory))

    scored.sort(key=lambda t: t[0], reverse=True)
    top_memories = [m for _, m in scored[:top_k]]

    # If nothing matched keywords, fall back to most-recent
    if not top_memories:
        top_memories = list(candidates.order_by("-memory_date", "-created_at")[:top_k])

    return top_memories


def build_memory_context_block(memories: list["Memory"]) -> str:
    """
    Day 16 / FR-5.2: formats retrieved memories into a system-prompt
    context block for the LLM.
    """
    if not memories:
        return ""

    parts = ["=== MEMORY CONTEXT ==="]
    for i, mem in enumerate(memories, 1):
        date_str = str(mem.memory_date) if mem.memory_date else "unknown date"
        parts.append(
            f"[Memory {i}] {mem.title} ({mem.get_category_display()}, {date_str})\n"
            f"{mem.description or ''}\n"
            f"Transcript: {mem.transcript[:800] if mem.transcript else '(no transcript)'}"
        )
    parts.append("=== END OF MEMORY CONTEXT ===")
    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# Tone / mood classification (Day 23 — FR-6.5)
# ---------------------------------------------------------------------------

# Lightweight keyword heuristic for offline / no-API-key fallback
_DISTRESS_KEYWORDS = frozenset(
    [
        "suicid", "kill myself", "end my life", "don't want to live",
        "hopeless", "worthless", "can't go on", "harm myself",
        "self-harm", "hurt myself", "no reason to live", "die",
        "crisis", "emergency", "help me",
    ]
)

_TONE_KEYWORD_MAP = {
    "happy": ["happy", "joy", "celebrat", "excit", "wonderful", "amazing", "love", "great"],
    "sad": ["sad", "miss", "loss", "cry", "grief", "mourn", "heart-broken", "lonely"],
    "nostalgic": ["remember", "memories", "old days", "used to", "reminisce", "childhood"],
    "curious": ["how", "why", "what", "tell me", "explain", "curious", "wonder"],
    "anxious": ["worry", "anxious", "scared", "afraid", "nervous", "stress", "overwhelm"],
}


def classify_tone(text: str) -> str:
    """
    FR-6.5 / Day 23: classify the emotional tone of a user message.
    Uses OpenAI if available; falls back to keyword heuristic.
    Returns one of ChatMessage.ToneLabel values.
    """
    from .models import ChatMessage

    api_key = getattr(settings, "OPENAI_API_KEY", None)
    if api_key:
        try:
            return _classify_tone_openai(text, api_key)
        except Exception:
            logger.exception("classify_tone: OpenAI call failed, using heuristic.")

    return _classify_tone_heuristic(text)


def _classify_tone_openai(text: str, api_key: str) -> str:
    import openai

    client = openai.OpenAI(api_key=api_key)
    system = (
        "You are a tone classifier. Respond with exactly one word — the emotional tone of the "
        "user's message. Choose from: neutral, happy, sad, nostalgic, curious, anxious, distressed."
    )
    resp = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[{"role": "system", "content": system}, {"role": "user", "content": text[:500]}],
        max_tokens=5,
        temperature=0,
    )
    tone = resp.choices[0].message.content.strip().lower()
    from .models import ChatMessage
    valid_tones = {c[0] for c in ChatMessage.ToneLabel.choices}
    return tone if tone in valid_tones else "neutral"


def _classify_tone_heuristic(text: str) -> str:
    lower = text.lower()
    if detect_distress(text):
        return "distressed"
    for tone, keywords in _TONE_KEYWORD_MAP.items():
        if any(kw in lower for kw in keywords):
            return tone
    return "neutral"


# ---------------------------------------------------------------------------
# Distress detection (Day 25 — FR-6.3)
# ---------------------------------------------------------------------------

DISTRESS_RESOURCES = {
    "iCall (India)": "9152987821",
    "Vandrevala Foundation (24/7)": "1860-2662-345",
    "iCall Chat": "https://icallhelpline.org/",
    "Befrienders Worldwide": "https://www.befrienders.org/find-a-helpline",
}


def detect_distress(text: str) -> bool:
    """
    FR-6.3 / Day 25: returns True if the text contains signals that the
    user may be in crisis. Keyword heuristic — conservative (false positives
    are safer than false negatives for a safety feature).
    """
    lower = text.lower()
    return any(kw in lower for kw in _DISTRESS_KEYWORDS)


def format_distress_resources() -> str:
    """Returns a formatted string of mental health resources to surface in-chat."""
    lines = ["⚠️ It sounds like you might be going through a really difficult time."]
    lines.append("Here are some resources that can help:\n")
    for name, contact in DISTRESS_RESOURCES.items():
        lines.append(f"• {name}: {contact}")
    lines.append(
        "\nPlease reach out to a trusted person or one of the above services. "
        "You don't have to go through this alone."
    )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Tone-adaptive response prefix (Day 24 — FR-6.2)
# ---------------------------------------------------------------------------

_TONE_STYLE_INSTRUCTIONS = {
    "happy": "The user is in a celebratory, happy mood. Match their warmth and share in the joy.",
    "sad": (
        "The user is sad or grieving. Respond with empathy and gentleness. "
        "Do not try to minimise their feelings."
    ),
    "nostalgic": (
        "The user is feeling nostalgic and reflective. Respond warmly, "
        "honouring the memories and emotions they're recalling."
    ),
    "curious": "The user is curious. Respond thoughtfully, inviting further exploration.",
    "anxious": (
        "The user sounds anxious or worried. Respond calmly and reassuringly. "
        "Avoid overwhelming them with too much information at once."
    ),
    "distressed": (
        "The user shows signs of distress. Respond with compassion and care. "
        "Do not continue the persona role-play — prioritise the user's wellbeing."
    ),
    "child_safe": (
        "This is a child-mode session. Use simple, age-appropriate language. "
        "Avoid any mention of death, illness, or difficult emotions without parental framing."
    ),
}


def get_tone_style_instruction(tone: str) -> str:
    """FR-6.2 / Day 24: inject tone-adaptive behaviour into the system prompt."""
    return _TONE_STYLE_INSTRUCTIONS.get(tone, "")


# ---------------------------------------------------------------------------
# Core AI response generation (Days 16–17 — FR-5.2, FR-5.3)
# ---------------------------------------------------------------------------

def generate_ai_response(
    session: "ChatSession",
    user_message: str,
    memories: list["Memory"],
    tone: str = "neutral",
    is_child_mode: bool = False,
) -> dict:
    """
    FR-5.2 / Day 16–17: produce an AI response grounded in retrieved memories,
    with a fallback to general knowledge if memories are sparse.

    Returns a dict with:
        text          — the response text
        source_ids    — list of Memory UUID strings used for citations (FR-5.3)
        is_grounded   — True if memory context was used
    """
    api_key = getattr(settings, "OPENAI_API_KEY", None)

    memory_context = build_memory_context_block(memories)
    source_ids = [str(m.id) for m in memories]
    is_grounded = bool(memories)

    if not api_key:
        # Stub response for local dev without API key
        stub = (
            f"[AI Persona stub — OPENAI_API_KEY not set]\n\n"
            f"I would respond to: '{user_message[:100]}'\n"
            f"Using {len(memories)} memory context chunk(s)."
        )
        return {"text": stub, "source_ids": source_ids, "is_grounded": is_grounded}

    try:
        text = _call_openai_chat(
            session=session,
            user_message=user_message,
            memory_context=memory_context,
            tone=tone,
            is_child_mode=is_child_mode,
        )
    except Exception:
        logger.exception("generate_ai_response: OpenAI call failed.")
        text = (
            "I'm sorry, I'm having trouble connecting right now. "
            "Please try again in a moment."
        )

    return {"text": text, "source_ids": source_ids, "is_grounded": is_grounded}


def _call_openai_chat(
    session: "ChatSession",
    user_message: str,
    memory_context: str,
    tone: str,
    is_child_mode: bool,
) -> str:
    import openai

    api_key = settings.OPENAI_API_KEY
    client = openai.OpenAI(api_key=api_key)

    # Build persona
    try:
        persona = session.subject_member.ai_persona
        persona_name = persona.persona_name
        base_prompt = persona.base_prompt
    except Exception:
        persona_name = str(session.subject_member)
        base_prompt = ""

    # Core system prompt (FR-5.8 label + memory-grounded instructions)
    system_parts = [
        f"You are '{persona_name}', an AI recreation of a real person built from their recorded memories.",
        "⚠️ IMPORTANT: You are an AI. You are not the actual person. "
        "Do not claim to be real or deny being an AI if asked directly.",
    ]
    if base_prompt:
        system_parts.append(base_prompt)

    # Tone-adaptive instruction (FR-6.2 / Day 24)
    tone_instr = get_tone_style_instruction("child_safe" if is_child_mode else tone)
    if tone_instr:
        system_parts.append(tone_instr)

    # Memory context (FR-5.2 / Day 16)
    if memory_context:
        system_parts.append(
            memory_context
            + "\n\nUse the memories above to answer. "
            "If the answer is not in the memories, say so honestly and answer from general knowledge "
            "but make clear you are not drawing on a recorded memory (FR-5.3 hybrid fallback)."
        )
    else:
        system_parts.append(
            "No specific memories are available for this question. "
            "Answer from general knowledge but acknowledge the limitation. (FR-5.3 fallback)"
        )

    system_prompt = "\n\n".join(system_parts)

    # Fetch last N turns for context window (keep small to stay cost-effective)
    from .models import ChatMessage

    recent_messages = list(
        session.messages.exclude(role=ChatMessage.Role.SYSTEM).order_by("-created_at")[:10]
    )[::-1]  # reverse to chronological

    messages = [{"role": "system", "content": system_prompt}]
    for msg in recent_messages:
        messages.append({"role": msg.role, "content": msg.content})
    messages.append({"role": "user", "content": user_message})

    resp = client.chat.completions.create(
        model=getattr(settings, "OPENAI_CHAT_MODEL", "gpt-4o-mini"),
        messages=messages,
        max_tokens=600,
        temperature=0.7,
    )
    return resp.choices[0].message.content.strip()


# ---------------------------------------------------------------------------
# Voice synthesis (Day 27 — FR-5.6)
# ---------------------------------------------------------------------------

def synthesize_voice(text: str, voice_model_id: str) -> str:
    """
    FR-5.6 / Day 27: convert text to audio using ElevenLabs (or similar).
    Returns a URL to the audio file, or an empty string on failure/stub.

    Requires ELEVENLABS_API_KEY in settings.
    """
    api_key = getattr(settings, "ELEVENLABS_API_KEY", None)
    if not api_key or not voice_model_id:
        logger.info("synthesize_voice: no API key or voice_model_id — returning stub.")
        return ""

    try:
        import requests  # standard lib in most Django environments

        url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_model_id}"
        headers = {
            "xi-api-key": api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "text": text[:2500],  # ElevenLabs limit
            "model_id": "eleven_multilingual_v2",
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
        }
        resp = requests.post(url, json=payload, headers=headers, timeout=30)
        resp.raise_for_status()
        # In a real deployment this audio blob would be uploaded to S3 / object storage
        # and a CDN URL returned. For now we return a data URI stub.
        logger.info("synthesize_voice: received %d bytes of audio.", len(resp.content))
        return ""  # replace with real storage URL when object-storage is wired
    except Exception:
        logger.exception("synthesize_voice: call failed.")
        return ""


# ---------------------------------------------------------------------------
# Talking avatar / lip-sync (Day 28 — FR-5.7)
# ---------------------------------------------------------------------------

def generate_avatar_video(text: str, avatar_model_id: str) -> str:
    """
    FR-5.7 / Day 28: generate a talking-avatar video using HeyGen / D-ID.
    Returns a video URL, or empty string on failure/stub.

    Requires HEYGEN_API_KEY in settings.
    """
    api_key = getattr(settings, "HEYGEN_API_KEY", None)
    if not api_key or not avatar_model_id:
        logger.info("generate_avatar_video: no API key or avatar_model_id — returning stub.")
        return ""

    try:
        import requests

        url = "https://api.heygen.com/v2/video/generate"
        headers = {"X-Api-Key": api_key, "Content-Type": "application/json"}
        payload = {
            "video_inputs": [
                {
                    "character": {"type": "avatar", "avatar_id": avatar_model_id},
                    "voice": {"type": "text", "input_text": text[:1000]},
                }
            ],
            "dimension": {"width": 1280, "height": 720},
        }
        resp = requests.post(url, json=payload, headers=headers, timeout=60)
        resp.raise_for_status()
        data = resp.json()
        video_id = data.get("data", {}).get("video_id", "")
        if video_id:
            return f"https://api.heygen.com/v1/video_status.get?video_id={video_id}"
        return ""
    except Exception:
        logger.exception("generate_avatar_video: call failed.")
        return ""
