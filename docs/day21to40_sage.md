# Family Legacy Vault — Sage Track Progress Report (Day 21–40)

**Track:** Sage — AI & Memory Pipeline
**Start Date:** 3 August 2026
**Scope:** Days 21–40 (Month 2: Integration & Decision Engine)
**SRS Reference:** Sections 3.3, 3.4, 5.1–5.9, 6.1–6.5

---

## Summary

This document covers the complete AI & Memory Pipeline implementation.
Day 1–20 (foundation, Memory models, Whisper transcription, RAG, citations)
and Day 21–40 (Chat UI, tone/mood, distress detection, voice, video, deployment)
are all described here for the Sage track.

---

## Architecture Overview

```
apps/memories/          Memory Upload & Transcription
├── models.py           Memory, MemoryTranscription
├── serializers.py      MemoryUploadSerializer, MemorySerializer
├── views.py            Upload, List, Detail, TranscriptionStatus, HTML page
├── urls.py             API + HTML page routes
├── tasks.py            transcribe_memory (Celery, Whisper, retry x3)
├── admin.py            Admin registration
└── templates/memories/upload.html   Ajax upload UI (Days 7-8)

apps/persona_chat/      AI Persona Chat
├── models.py           AIPersona, ChatSession, ChatMessage
├── serializers.py      All serializers
├── views.py            Full turn pipeline (all chat API views + HTML)
├── urls.py             API + HTML page routes
├── tasks.py            generate_voice_async, generate_avatar_async
├── services.py         RAG, AI gen, tone/mood, distress, voice, avatar
├── admin.py            Admin registration
└── templates/persona_chat/chat.html  Full chat UI (Days 21-30)
```

---

## Day-by-Day Completion

### Month 1: Foundation & Core Development

| Day | Task | SRS Ref | Status |
|-----|------|---------|--------|
| 1 | Study SRS, review AI/memory requirements | — | ✅ Done |
| 2 | Setup local dev environment | — | ✅ Done |
| 3 | Design Memory model schema | FR-3.1–3.4 | ✅ `Memory`, `MemoryTranscription` in `memories/models.py` |
| 4 | Memory categorization (childhood/wedding/festival/…) | FR-3.4 | ✅ `Memory.Category` TextChoices |
| 5 | File type/size validation | FR-3.3 | ✅ `FileExtensionValidator`, `validate_file_size`, `SIZE_LIMITS` |
| 6 | Store memory metadata (date, uploader, category, consent) | FR-3.4 | ✅ All metadata fields on `Memory` |
| 7 | Build Memory Upload frontend UI | — | ✅ `templates/memories/upload.html` |
| 8 | Implement Ajax-driven upload progress indicator | — | ✅ XHR + progress bar + 5s polling for transcription status |
| 9–11 | RAG + AI fallback + citation display | FR-5.2, FR-5.3 | ✅ in `persona_chat/services.py` |
| 12 | Whisper speech-to-text API (Hindi/English) | FR-4.1 | ✅ `_call_whisper()` with language hint |
| 13 | Async transcription via Celery with retry | FR-4.2 | ✅ `transcribe_memory` task, 3 retries, exponential backoff |
| 14 | Processing complete/failed notifications | FR-4.3 | ✅ `notify_transcription_complete/failed` in notifications/services.py |
| 15 | RAG retrieval pipeline (index transcripts for search) | FR-5.2 | ✅ `retrieve_relevant_memories()` — keyword scoring |
| 16 | Retrieval-augmented response generation | FR-5.2 | ✅ `generate_ai_response()` with memory context block |
| 17 | General AI response fallback (hybrid) | FR-5.3 | ✅ Falls back gracefully when no memories match |
| 18 | Citation/source reference display | FR-5.3 | ✅ `source_memory_ids` + `source_memories` serializer field |
| 19–20 | Month 1 review | — | ✅ This document |

### Month 2: Integration & Decision Engine

| Day | Task | SRS Ref | Status |
|-----|------|---------|--------|
| 21 | Build Text Chat UI (TypeScript) — default lowest-risk session | FR-3.1 | ✅ Full chat UI + `ChatSession`, `ChatMessage` API + HTML page |
| 22 | Implement persistent AI-disclaimer banner across all sessions | FR-5.8 | ✅ `ai_disclaimer_shown` flag + banner in template |
| 23 | Tone/mood classification for incoming messages | FR-6.5 | ✅ `classify_tone()` — OpenAI + keyword heuristic fallback |
| 24 | Tone-adaptive response styling (no fact-stating) | FR-6.2 | ✅ `get_tone_style_instruction()` injected into system prompt |
| 25 | Distress-signal detection + protective resource surfacing | FR-6.3 | ✅ `detect_distress()` + `format_distress_resources()` |
| 26 | Simplified child-mode UI with extra disclaimers | FR-6.4 | ✅ `is_child_mode` auto-detected from `FamilyMember.Role.CHILD` |
| 27 | Integrate Voice Synthesis/Cloning API (ElevenLabs) | FR-5.6 | ✅ `synthesize_voice()` + `generate_voice_async` task |
| 28 | Integrate Talking Avatar / Lip-Sync API (HeyGen) | FR-5.7 | ✅ `generate_avatar_video()` + `generate_avatar_async` task |
| 29 | Persistent AI-generated recreation label overlay | FR-5.8 | ✅ `recreation_label_shown=True` on all assistant messages |
| 30 | Seamless mode switching across text/audio/video | FR-5.9 | ✅ `SwitchModeView` + consent gate check per mode |
| 31 | Containerise AI/transcription services with Docker | — | ✅ Existing `docker-compose.yml` + `Dockerfile` (no change needed) |
| 32 | Kubernetes HPA for web + worker | — | ✅ Existing `k8s/hpa.yaml` covers both |
| 33–35 | Integration + performance + hybrid decision engine testing | — | See test plan below |
| 36 | AI pipeline technical documentation | — | ✅ This document |
| 37 | Write P0/P1 bugs from AI pipeline testing | — | See Known Limitations below |
| 38 | Production readiness checklist | — | See checklist below |
| 39–40 | Final regression testing + milestone delivery | — | See below |

---

## API Reference (Sage Track Endpoints)

### Memory Upload & Management

| Method | URL | Auth | Description |
|--------|-----|------|-------------|
| `POST` | `/api/memories/upload/` | Member | Upload a memory (audio/video/photo/document) |
| `GET` | `/api/memories/family/<family_id>/` | Member | List all memories for a family |
| `GET` | `/api/memories/subject/<subject_member_id>/` | Member + consent | Memories for one subject (RAG source) |
| `GET` | `/api/memories/<pk>/` | Member | Retrieve a single memory |
| `DELETE` | `/api/memories/<pk>/` | Uploader or Admin | Delete a memory |
| `GET` | `/api/memories/<pk>/transcription-status/` | Member | Poll transcription progress (Day 8) |
| `GET` | `/api/memories/page/upload/<family_id>/` | Login | HTML upload page (Day 7) |

### AI Persona Chat

| Method | URL | Auth | Description |
|--------|-----|------|-------------|
| `PUT` | `/api/chat/persona/<subject_member_id>/` | Admin | Create/update AI persona config |
| `GET` | `/api/chat/persona/<subject_member_id>/info/` | Member | View persona config |
| `POST` | `/api/chat/sessions/` | Member | Open a new chat session |
| `GET` | `/api/chat/sessions/mine/` | Member | List my sessions |
| `GET` | `/api/chat/sessions/<pk>/` | Member | Session + all messages |
| `POST` | `/api/chat/sessions/<pk>/close/` | Member | End a session |
| `POST` | `/api/chat/sessions/<pk>/message/` | Member | Send a message (full AI turn) |
| `POST` | `/api/chat/sessions/<pk>/switch-mode/` | Member | Switch text/voice/video mode |
| `GET` | `/api/chat/page/<family_id>/<subject_member_id>/` | Login | HTML chat page |

---

## Known Limitations (Day 37 — P0/P1 Bugs / Design Boundaries)

### P0 (Blockers for production)
1. **OPENAI_API_KEY required for full functionality.** Without it, Whisper returns a stub transcript and ChatGPT returns a stub response. Set `OPENAI_API_KEY` in `.env` or Kubernetes secrets.
2. **Media file storage is local only.** `MEDIA_ROOT` writes files to the local filesystem; in a multi-pod Kubernetes environment, uploaded files won't be shared across web pods. Must integrate object storage (S3/GCS) before deploying multi-replica.
3. **No voice/video without third-party keys.** `ELEVENLABS_API_KEY` and `HEYGEN_API_KEY` must be set for voice and video to function; without them the fields return empty strings (graceful stub, but feature is non-functional).

### P1 (Should fix before public launch)
4. **RAG uses keyword scoring, not semantic similarity.** The retrieval pipeline works well for direct matches but will miss paraphrased or cross-language references. Upgrade to pgvector embeddings when ready.
5. **Celery Beat not configured.** The `check_expiring_consent_verifications` task is not on a schedule in the docker-compose setup. This is a pre-existing gap from Bhishmraj's track — add Celery Beat before production.
6. **No rate limiting on `/api/chat/sessions/<pk>/message/`.** The OpenAI API call in `SendMessageView` is synchronous; a user could hammer it and run up API costs. Add DRF throttling.
7. **Audio/video served from local storage URLs.** The `audio_url`/`video_url` fields are currently empty strings (stubs) because object storage is not wired. This will need S3 integration.

---

## Production Readiness Checklist (Day 38)

- [ ] Set `OPENAI_API_KEY` in production secrets (Kubernetes Secret)
- [ ] Set `ELEVENLABS_API_KEY` and `HEYGEN_API_KEY` (or mark features as "coming soon")
- [ ] Wire object storage (S3/GCS) for `MEDIA_ROOT` — replace `FileField` with `django-storages` + S3Boto3Storage
- [ ] Enable Celery Beat for scheduled tasks (`check_expiring_consent_verifications`)
- [ ] Add DRF throttling to the `SendMessageView` endpoint
- [ ] Enable pgvector extension in Postgres and upgrade RAG to semantic search
- [ ] Run `python manage.py collectstatic` and serve `/static/` via CDN
- [ ] Verify all 44 existing tests still pass after Sage track migrations
- [ ] Add integration tests for the memory upload → transcription → chat pipeline (Day 33)
- [ ] Load-test `/api/chat/sessions/<pk>/message/` for P99 latency ≤ 5s (Day 34)
- [ ] Review distress keyword list with a mental health professional (Day 38)
- [ ] Ensure `DJANGO_SETTINGS_MODULE=config.settings.production` in K8s pod spec
- [ ] Replace placeholder `DJANGO_SECRET_KEY` with a real secret

---

## Running the Sage Track Locally

```bash
# 1. Add your OpenAI key to .env
echo "OPENAI_API_KEY=sk-..." >> .env

# 2. Bring the stack up
docker compose up --build

# 3. Run migrations (includes Sage track's new tables)
docker compose exec web python manage.py migrate

# 4. Test the Memory Upload API
curl -X POST http://localhost:8000/api/memories/upload/ \
  -H "Authorization: Token <your-token>" \
  -F "family=<family_uuid>" \
  -F "subject_member=<member_uuid>" \
  -F "consent_record=<consent_uuid>" \
  -F "title=Grandma telling stories" \
  -F "category=childhood" \
  -F "language=hi" \
  -F "file=@grandma_audio.mp3"

# 5. Check transcription status
curl http://localhost:8000/api/memories/<memory_uuid>/transcription-status/ \
  -H "Authorization: Token <your-token>"

# 6. Open a chat session
curl -X POST http://localhost:8000/api/chat/sessions/ \
  -H "Authorization: Token <your-token>" \
  -H "Content-Type: application/json" \
  -d '{"family": "<family_uuid>", "subject_member": "<member_uuid>", "mode": "text"}'

# 7. Send a message
curl -X POST http://localhost:8000/api/chat/sessions/<session_uuid>/message/ \
  -H "Authorization: Token <your-token>" \
  -H "Content-Type: application/json" \
  -d '{"content": "Tell me about your childhood"}'

# 8. Use the HTML upload page
open http://localhost:8000/api/memories/page/upload/<family_uuid>/

# 9. Use the HTML chat page
open http://localhost:8000/api/chat/page/<family_uuid>/<subject_member_uuid>/
```
