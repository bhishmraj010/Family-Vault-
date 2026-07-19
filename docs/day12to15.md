# Family Legacy Vault — Detailed Progress Report (Day 12–15)

**Track:** Bhishmraj — Backend & Platform
**Date:** 12 July 2026
**Days Covered:** Day 12 – Day 15 (Month 2: Consent Management, continued)
**Module:** Consent Management (SRS Section 3.2)
**Overall Status:** All four days complete and verified end-to-end via live API testing.

---

## Table of Contents
1. [Day 12 — Consent Form Capture API (FR-2.1)](#1-day-12--consent-form-capture-api-fr-21)
2. [Day 13 — Living-Subject Verification via Email (FR-2.2)](#2-day-13--living-subject-verification-via-email-fr-22)
3. [Day 14 — Posthumous Objection Window (FR-2.3)](#3-day-14--posthumous-objection-window-fr-23)
4. [Day 15 — Consent Revocation, Immediate Effect (FR-2.4)](#4-day-15--consent-revocation-immediate-effect-fr-24)
5. [All Issues Encountered & Resolutions](#5-all-issues-encountered--resolutions)
6. [Full Manual Verification Log](#6-full-manual-verification-log)
7. [Consent State Machine — Final Picture](#7-consent-state-machine--final-picture)
8. [Next Steps](#8-next-steps)

---

## 1. Day 12 — Consent Form Capture API (FR-2.1)

**Goal:** before any memory can be attributed to a subject, a consent
record must exist. This day built the API to create and list those
records.

### What was built
- `ConsentRecordCreateSerializer` / `ConsentRecordSerializer` in
  `apps/consent/serializers.py`.
- `ConsentRequestCreateView` (`POST /api/consent/`) — Family Admin-only
  (checked manually in `perform_create`, same pattern as
  `InviteCreateView` from Day 7). Validates `subject_member` belongs to
  the given `family`.
- `FamilyConsentListView` (`GET /api/consent/family/<family_id>/`) —
  members-only.
- `SubjectConsentStatusView` (`GET /api/consent/subject/<subject_member_id>/`)
  — lists all consent records for one subject; intended for the future
  Memory Upload module (Sujal's track) to check gating before allowing
  attribution.

No new model fields were needed — `ConsentRecord` from Day 11 already
had everything required. No migration.

### Verified live
```
POST /api/consent/  → 201 Created
{
  "id": "28c52af9-3f2f-49a9-8f5c-48b07adc38d3",
  "family": "cac4625d-ad64-4b7f-8a1f-80936622859e",
  "subject_member": "d8661b43-2950-4de0-b359-0f22bbde26d4",
  "consent_type": "posthumous_family",
  "status": "pending",
  ...
}
```
Listing via `GET /api/consent/family/<id>/` correctly returned the new
record.

---

## 2. Day 13 — Living-Subject Verification via Email (FR-2.2)

**Goal:** when `consent_type = living_subject`, the subject themself
must click an emailed link to move the record from `pending` to
`granted` — no one else can do it on their behalf.

### What was built
- Three new fields on `ConsentRecord`: `verification_token` (UUID),
  `verification_sent_at`, `verification_expires_at`.
- `ConsentRequestCreateView._send_verification()` — fires
  automatically inside `perform_create` when `consent_type ==
  LIVING_SUBJECT`. Sets a 48-hour expiry and sends an email (via the
  console backend in dev) containing a verification link built from
  `verification_token`.
- `ConsentVerifyView` (`POST /api/consent/verify/`) — accepts
  `{"token": "<uuid>"}`. Checks:
  1. the record's `consent_type` is `living_subject`,
  2. the requesting user **is** `subject_member.user` (only the
     subject can verify their own consent — no one else, not even the
     Family Admin who requested it),
  3. status is still `pending`,
  4. the 48-hour window hasn't expired (auto-marks `EXPIRED` if it has).
  On success, calls `consent.transition_to(GRANTED, actor=request.user)`.

### Verified live
Console log captured the actual email:
```
Subject: Please confirm: your memories are being added to Family Legacy Vault
To: yogansh37@gmail.com
Confirm you consent to this by visiting:
http://localhost:8000/consent/verify/1d6d1f18-d16e-4c0b-b652-4202a312e62d/
This link expires in 48 hours.
```
```
POST /api/consent/verify/  {"token": "1d6d1f18-..."}  → 200 OK
{"detail": "Consent verified and granted."}
```
Confirmed via list endpoint: `status: "granted"`, `granted_by: 1`,
`responded_at` populated.

---

## 3. Day 14 — Posthumous Objection Window (FR-2.3)

**Goal:** when `consent_type = posthumous_family`, open a 7-day window
during which any family member can object. If nobody objects before
the window closes, the record is auto-granted.

### What was built
- `ConsentRequestCreateView._open_objection_window()` — fires when
  `consent_type == POSTHUMOUS_FAMILY`. Sets
  `objection_window_ends_at = now + 7 days` and emails every family
  member (console backend) announcing the window and its deadline.
- `ConsentObjectionSerializer` + `ConsentObjectionView`
  (`POST /api/consent/object/`) — any member of the family (not
  Admin-only, since this is meant to be a family-wide check) can
  submit `{"consent_id": ..., "reason": ...}` while the window is
  still open. Transitions the record to `OBJECTED` (a terminal state —
  the family must create an entirely new consent request to retry).
  If the window has *already* closed by the time someone tries to
  object, the view auto-grants the record instead and returns a 400
  explaining the window is closed.
- `_finalize_expired_objection_windows()` helper — a **lazy
  finalization** pattern: every time `FamilyConsentListView` or
  `SubjectConsentStatusView` is read, any `pending` posthumous record
  whose window has passed gets auto-transitioned to `granted` on the
  spot. This avoids needing a Celery Beat schedule for local dev while
  still guaranteeing correctness whenever the data is actually looked
  at. (A periodic Celery task doing the same sweep is a drop-in
  addition for production, noted in the code comment.)

### Verified live
1. Created a `posthumous_family` record → confirmed
   `objection_window_ends_at: "2026-07-19T10:16:38Z"` (exactly 7 days
   after `created_at: "2026-07-12T10:16:38Z"`).
2. **Objection path:** `POST /api/consent/object/` with that
   `consent_id` → `200 OK`, `"Objection recorded. This consent request
   has been stopped."` — confirmed `status: "objected"` afterward,
   with the reason appended to `notes`.
3. **Auto-grant path:** manually backdated a *different* pending
   record's `objection_window_ends_at` to `2026-07-01` via Django
   Admin (simulating a window that has already closed, since waiting
   7 real days wasn't practical for testing). Re-fetched the family's
   consent list and confirmed that record flipped to `status:
   "granted"` automatically, with `responded_at` set to the moment of
   the GET request — proving the lazy-finalize sweep works correctly.

---

## 4. Day 15 — Consent Revocation, Immediate Effect (FR-2.4)

**Goal:** a `granted` consent can be revoked at any time, and the
revocation must take effect immediately — no caching layer should
delay it.

### What was built
- `ConsentRevokeSerializer` + `ConsentRevokeView`
  (`POST /api/consent/revoke/`) — accepts
  `{"consent_id": ..., "reason": ...}`. Permission: either the user
  who originally granted the consent (`consent.granted_by`) **or**
  that family's Admin may revoke — covering both "I changed my mind"
  (the subject) and "we need to pull this back" (family governance)
  cases. Requires the record currently be `granted`; transitions it to
  `REVOKED` (terminal — a new consent request is needed to re-grant).
- No caching layer sits in front of consent reads in this project (no
  Redis cache-aside for `ConsentRecord` yet), so "immediate effect" is
  naturally satisfied — the change is live for every subsequent
  request the instant the `save()` inside `transition_to()` commits.
  This is documented directly in the code as a comment so future work
  (e.g. if a cache is added later) doesn't silently break this
  guarantee.

### Verified live
```
POST /api/consent/revoke/
{"consent_id": "e2aeef92-5df4-4500-abd2-0bedb809fdc0", "reason": "Changed my mind"}
→ 200 OK
{"detail": "Consent revoked. This takes effect immediately."}
```
Confirmed via list endpoint immediately after: `status: "revoked"`,
`notes: "Revoked by user 1: Changed my mind"`.

---

## 5. All Issues Encountered & Resolutions

### Issue 1 — Literal `<family_id>` / `<token>` pasted into URLs
- **What happened:** several times, URLs like
  `/api/families/<family_id>/members/` or the emailed
  `/consent/verify/<token>/` link were opened exactly as written,
  producing `404 Page not found` (Django even URL-encodes the angle
  brackets: `%3Cfamily_id%3E`).
- **Not a code bug.** Resolution each time was substituting the actual
  UUID copied from a prior response.

### Issue 2 — Confusion about the emailed verification link vs. the API endpoint
- **Cause:** the link inside the verification email
  (`http://localhost:8000/consent/verify/<token>/`) is a **placeholder
  for a future frontend page** that doesn't exist yet — it's not a
  Django URL. Opening it directly gave a `404`.
- **Fix:** explained that the token needs to be extracted and POSTed
  to the actual API endpoint, `/api/consent/verify/`, as JSON —
  `{"token": "<uuid>"}` — not visited as a GET link.

### Issue 3 — DRF browsable API shows a raw "Content" box instead of a form
- **Cause:** `ConsentVerifyView`, `ConsentObjectionView`, and
  `ConsentRevokeView` use a plain `rest_framework.serializers.Serializer`
  (not a `ModelSerializer`), so DRF's browsable UI can't auto-generate
  labeled input fields the way it does for `ModelSerializer`-backed
  views (like the "Family" / "Subject member" dropdowns seen on the
  consent-create page). It falls back to a raw JSON textarea.
- **Fix:** explained this is expected, and gave the exact JSON to type
  into the "Content" box for each endpoint.

### Issue 4 — `makemigrations consent` reported "No changes detected"
- **Cause:** the three new Day 13 fields
  (`verification_token`, `verification_sent_at`,
  `verification_expires_at`) had not actually been saved into
  `apps/consent/models.py` — likely another partial copy-paste, since
  the exact same "no changes" result occurred twice in a row.
- **Fix:** the complete `models.py` file was provided as a full
  overwrite (rather than a patch instruction) to remove any risk of a
  partial paste. `makemigrations` then correctly detected and created
  migration `consent.0002_consentrecord_verification_expires_at_and_more`.

### Issue 5 — Docker Desktop engine not running
- **Symptom:** `docker compose up -d` failed with
  `failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine`.
- **Cause:** Docker Desktop application itself wasn't open/running —
  the CLI can't reach a daemon that isn't started.
- **Fix:** launched the Docker Desktop app from the Windows Start
  menu, waited for "Engine running" in the bottom-left status, then
  re-ran `docker compose up -d` successfully (all 4 containers came up
  healthy).

### Issue 6 — "Can we just request all consent types together?"
- Not a bug — a design question. Answered that `living_subject`,
  `posthumous_family`, `voice`, and `video` are **intentionally kept
  separate** (SRS FR-2.6/FR-2.7) so a family can, for example, permit
  text-memory use but withhold voice-cloning consent specifically.
  Bulk "accept everything" was deliberately not implemented as a
  safety/privacy choice.

---

## 6. Full Manual Verification Log

| # | Action | Endpoint | Result |
|---|---|---|---|
| 1 | Create `posthumous_family` consent | `POST /api/consent/` | `201`, `status: pending` |
| 2 | List family consent records | `GET /api/consent/family/<id>/` | `200`, record present |
| 3 | Create `living_subject` consent | `POST /api/consent/` | `201`, verification email sent |
| 4 | Verify living-subject consent via token | `POST /api/consent/verify/` | `200`, `"Consent verified and granted."` → `status: granted` |
| 5 | Create another `posthumous_family` consent | `POST /api/consent/` | `201`, `objection_window_ends_at` = created_at + 7 days |
| 6 | Object to that consent | `POST /api/consent/object/` | `200`, `"Objection recorded..."` → `status: objected` |
| 7 | Backdate a different pending record's window (Admin panel) | — | `objection_window_ends_at` set to a past date |
| 8 | Re-fetch family consent list (triggers lazy finalize) | `GET /api/consent/family/<id>/` | that record auto-flipped to `status: granted` |
| 9 | Revoke the granted living-subject consent | `POST /api/consent/revoke/` | `200`, `"Consent revoked. This takes effect immediately."` → `status: revoked` |
| 10 | Confirm revocation reflected instantly | `GET /api/consent/family/<id>/` | `status: revoked`, reason logged in `notes` |

---

## 7. Consent State Machine — Final Picture

```
PENDING ──(living_subject: subject verifies token)──────────► GRANTED
   │
   ├──(posthumous_family: any member objects in-window)─────► OBJECTED   (terminal)
   │
   ├──(posthumous_family: 7-day window closes, no objection)─► GRANTED   (auto, lazy-evaluated)
   │
   └──(48h verification link expires, unused)─────────────────► EXPIRED (terminal)

GRANTED ──(granter or Family Admin revokes)──────────────────► REVOKED  (terminal)
```

Every transition is routed through the single `transition_to()` method
on `ConsentRecord`, which is the only place `status` is ever changed —
this is what makes the state machine actually enforceable rather than
just documented.

---

## 8. Next Steps

| Day | Task | SRS Ref |
|---|---|---|
| 16 | Immutable consent audit log | FR-2.5 |
| 17 | Voice Consent & Video Consent as distinct types | FR-2.6, FR-2.7 |
| 18 | Enforce consent gating at API layer (middleware/permissions) | — |
| 19 | Unit + integration tests for consent module | — |
| 20 | Month 1 review: encryption pass, documentation | Sec. 5 |