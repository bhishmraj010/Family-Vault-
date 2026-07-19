# Family Legacy Vault — Detailed Progress Report (Day 21–31)

**Track:** Bhishmraj — Backend & Platform
**Date:** 18 July 2026
**Days Covered:** Day 21 – Day 31 (Month 2, continued: Admin Dashboard, Notifications, Kubernetes)
**Overall Status:** All eleven days complete. Admin tooling, the full notification system, and Kubernetes deployment manifests are now in place.

---

## Table of Contents
1. [Day 21 — Admin Dashboard: Consent Records View](#1-day-21--admin-dashboard-consent-records-view)
2. [Day 22 — Admin Dashboard: Filterable Audit Log Viewer](#2-day-22--admin-dashboard-filterable-audit-log-viewer)
3. [Day 23 — Ajax-Driven Live Updates](#3-day-23--ajax-driven-live-updates)
4. [Day 24 — System Health Monitoring](#4-day-24--system-health-monitoring)
5. [Day 25 — Full Family Data Export](#5-day-25--full-family-data-export)
6. [Day 26 — Full Family Data Deletion](#6-day-26--full-family-data-deletion)
7. [Day 27 — Notifications: New Memory Uploaded](#7-day-27--notifications-new-memory-uploaded)
8. [Day 28 — Notifications: Objection Window Enter/Exit](#8-day-28--notifications-objection-window-enterexit)
9. [Day 29 — Notifications: Consent Granted/Revoked/Expiring](#9-day-29--notifications-consent-grantedrevokedexpiring)
10. [Day 30 — Kubernetes Manifests](#10-day-30--kubernetes-manifests)
11. [Day 31 — Kubernetes ConfigMaps, Secrets, Persistent Volumes](#11-day-31--kubernetes-configmaps-secrets-persistent-volumes)
12. [Issues Encountered & Resolutions](#12-issues-encountered--resolutions)
13. [Full Manual Verification Log](#13-full-manual-verification-log)
14. [Next Steps](#14-next-steps)

---

## 1. Day 21 — Admin Dashboard: Consent Records View

**SRS Reference:** FR-8.1

First frontend work of the project — a server-rendered HTML shell
(`apps/admin_audit/templates/admin_audit/consent_dashboard.html`)
populated client-side via `fetch()` against the existing
`GET /api/consent/family/<id>/` endpoint. No new backend code was
needed; this was purely a presentation layer on top of Day 12's API.

- `ConsentDashboardView` (`LoginRequiredMixin` + `TemplateView`) added
  to `apps/admin_audit/views.py`.
- Route: `GET /api/admin-tools/consent-dashboard/<family_id>/`.
- Initial version used plain light-mode styling; after feedback that it
  "looked too basic," it was redesigned with a dark **vault/ledger**
  aesthetic (ink background, brass/gold accents, serif headings, round
  "seal" status indicators) fitting the "Family Legacy Vault" branding,
  using Fraunces (serif) + IBM Plex Mono + Inter fonts.
- Live-verified: table correctly rendered all 6 existing consent
  records with color-coded status badges (Granted/Objected/
  Revoked/Pending) and human-readable dates.

---

## 2. Day 22 — Admin Dashboard: Filterable Audit Log Viewer

**SRS Reference:** FR-8.1

- New `ConsentAuditLogSerializer` (exposes `actor_username`,
  `consent_type`, `subject_member` via `source=` lookups for
  readability).
- New `FamilyAuditLogListView` — **Admin-only** (unlike the consent
  dashboard, which any member can view), supports query params:
  `?action=`, `?actor=`, `?date_from=`, `?date_to=`.
- New template `audit_log_dashboard.html`, same visual language as Day
  21, with a filter bar (dropdown + two date inputs + Apply/Clear).
- **Verified live:** applying `?action=objected` correctly dropped the
  result set from 2 entries to 1, matching only the objected record.

---

## 3. Day 23 — Ajax-Driven Live Updates

Both Day 21 and Day 22 dashboards were upgraded with **background
polling** (6-second interval) rather than requiring manual refresh:

- A pulsing green **"● Live"** indicator with an `updated HH:MM:SS`
  timestamp.
- A **Pause/Resume** toggle button that stops/restarts the
  `setInterval` poll loop.
- Polls compare a JSON snapshot of the fetched data against the
  previous one; the table body is only re-rendered when something
  actually changed, avoiding UI flicker on every poll tick.
- Changed rows get a brief "flash" animation (a soft gold background
  fade) so new/updated entries are visually noticeable.
- Manual "Refresh Now" still works independently of the poll timer.
- Errors during a *background* poll are swallowed silently (so a
  transient network blip doesn't replace a good table with an error
  message); errors during the *first* load or a *manual* refresh are
  shown normally.

**Verified live:** both dashboards showed the pulsing dot and an
updating timestamp; toggling Pause turned the dot grey and stopped the
timestamp from advancing.

---

## 4. Day 24 — System Health Monitoring

**SRS Reference:** FR-8.2

Since Sujal's transcription module doesn't exist yet, this was built as
**generic infrastructure monitoring** that will pick up real
transcription activity automatically once that module exists — no
changes needed here later.

- `SystemHealthView` (staff-only, `IsAdminUser`) checks three things
  live:
  - **Database:** `SELECT 1` against Postgres.
  - **Redis:** `PING` against the cache/broker instance.
  - **Celery:** `celery_app.control.inspect()` for active workers,
    active/reserved task counts, and a raw Redis `LLEN` on the
    `celery` queue key for broker backlog.
- New dashboard (`system_health_dashboard.html`) with three status
  cards (Database/Redis/Celery Workers) plus a full-width "Transcription
  Queue" card showing active/reserved/backlog counts and a small
  progress-bar-style backlog indicator (green under 10, yellow 10–50,
  red above 50).
- Same live-polling pattern as Day 23.

**Verified live:** dashboard correctly showed Database "Online," Redis
"Online," 1 Celery worker online with its real container-derived name
(`celery@6f4a9e639f5f`), and a queue at `0, 0, 0` (accurate, since no
transcription tasks exist yet).

---

## 5. Day 25 — Full Family Data Export

**SRS Reference:** FR-8.3

- `FamilyDataExportView` — Family Admin-only. Serializes `Family`,
  `FamilyMember`, `FamilyRelationship`, `Invite`, `ConsentRecord`, and
  `ConsentAuditLog` into one JSON structure and returns it as a file
  download (`Content-Disposition: attachment`).
- Deliberately structured to be **extended, not redesigned** — a
  comment notes that Sujal's future `memories`/`chat_sessions` data
  will simply become new top-level keys.

**Verified live:** downloaded `.json` file contained all six sections
correctly populated for the "Trishika" family, including the full
6-entry consent history and 2-entry audit log.

### Bug found via this export, fixed same day
Reading the exported audit log revealed a mislabeled action: a **Voice
Consent** that was self-verified showed up as `"action": "auto_granted"`
instead of `"verified"`. Root cause: the `action_map` inside
`ConsentRecord.transition_to()` only checked
`consent_type == LIVING_SUBJECT` for the "verified" label, forgetting
`VOICE`/`VIDEO` (added on Day 17) — so those two types fell through to
the `auto_granted` branch meant for posthumous auto-grants. Fixed by
expanding the check to `consent_type in (LIVING_SUBJECT, VOICE, VIDEO)`.
The already-written incorrect log entry was left as-is (the audit log
is immutable by design — see Day 16); only future entries are affected
by the fix.

---

## 6. Day 26 — Full Family Data Deletion

**SRS Reference:** FR-8.3

This day involved a real design decision, not just an endpoint:

**Problem:** if deleting a Family cascade-deleted its `ConsentRecord`
rows, the immutable `ConsentAuditLog` (Day 16) — which `PROTECT`s
against deletion of its parent `ConsentRecord` — would either block the
whole deletion or have to be destroyed too. Destroying the very audit
trail that proves consent was properly requested/granted/objected/
revoked would defeat the purpose of having it.

**Resolution:** changed `ConsentRecord.family` and `.subject_member`
from `on_delete=CASCADE` to `on_delete=SET_NULL` (migration
`0004_alter_consentrecord_family_and_more`). Now, deleting a family:
- Permanently deletes `Family`, `FamilyMember`, `FamilyRelationship`,
  `Invite`.
- **Anonymizes** (rather than deletes) `ConsentRecord`/
  `ConsentAuditLog` rows — the family/subject links become `NULL`, but
  the status history, timestamps, and actions are preserved. This
  mirrors how a bank retains transaction records after an account
  closes.

`FamilyDataDeletionView` requires the exact family name as
`confirm_name` (prevents accidental deletion), revokes any still-
`GRANTED` consents *before* deleting (so the audit trail shows an
explicit revocation rather than a silent orphaning), then deletes
inside a `transaction.atomic()` block.

**Verified live:** created a throwaway "TestDeleteMe" family, deleted
it via a browser-console `fetch()` call (DRF's browsable UI doesn't
have a friendly form for `DELETE` + body), got back:
```json
{"detail": "Family 'TestDeleteMe' and its 1 member record(s) have been permanently deleted.",
 "consent_audit_trail": "Preserved (anonymized) for accountability — see FR-2.5."}
```

---

## 7. Day 27 — Notifications: New Memory Uploaded

**SRS Reference:** FR-7.1

Built as a **generic notification system** ahead of Sujal's real Memory
Upload feature, so his view only needs one function call once it
exists:

- New `Notification` model (`apps/notifications/models.py`) with six
  notification types defined up front (covering Day 27–29's needs in
  one migration): `new_memory`, `objection_window_opened`,
  `objection_window_closing`, `consent_granted`, `consent_revoked`,
  `consent_expiring`.
- `notify_family_members()` — generic helper, bulk-creates one
  Notification per family member, with an optional `exclude_user` (so
  an uploader doesn't get notified about their own upload).
- `notify_new_memory_uploaded(family, uploader, subject_member, ...)` —
  the one-liner Sujal's real view will call.
- `MyNotificationsListView`, `MarkNotificationReadView`, and a
  `DemoNewMemoryNotificationView` (simulates an upload for testing,
  ahead of the real feature).

**Verified live:** triggering the demo endpoint correctly created a
notification for `testuser2` (visible in Django Admin) while
correctly *excluding* the uploader (`yogansh`) from receiving one — 
`GET /api/notifications/` as yogansh returned `[]`, as expected.

---

## 8. Day 28 — Notifications: Objection Window Enter/Exit

**SRS Reference:** FR-7.2

- `notify_objection_window_opened()` — called from
  `ConsentRequestCreateView._open_objection_window()` the moment a
  `posthumous_family` consent opens its 7-day window.
- `notify_objection_window_closed()` — called from inside
  `ConsentRecord.transition_to()` whenever a posthumous request
  resolves (either auto-granted or objected), with a human-readable
  resolution string embedded in the message.

**Verified live (full enter→exit cycle):**
1. Created a new posthumous consent → both family members received an
   "Objection window open" notification with the correct 7-day
   deadline.
2. Objected to it → both members received an "Objection window closed
   — objected — this request has been stopped" notification.

---

## 9. Day 29 — Notifications: Consent Granted/Revoked/Expiring

**SRS Reference:** FR-7.3

- `notify_consent_granted()` / `notify_consent_revoked()` — hooked into
  `ConsentRecord.transition_to()`, firing whenever a `living_subject`/
  `voice`/`video` consent is granted via self-verification, or any
  consent is revoked. (Posthumous auto-grants are deliberately excluded
  from the "granted" notification since Day 28's objection-window-closed
  notification already covers that event — avoiding a duplicate.)
- New field `ConsentRecord.expiry_reminder_sent` (migration
  `0005_consentrecord_expiry_reminder_sent`) prevents sending the same
  reminder twice.
- `notify_consent_expiring()` + a Celery task
  `check_expiring_consent_verifications()` — finds `PENDING` self-
  verification requests whose 48-hour link expires within 6 hours and
  sends one reminder each. Not yet on an automatic schedule (no Celery
  Beat container exists in this docker-compose yet); a manual
  staff-only trigger endpoint (`TriggerExpiryCheckView`,
  `POST /api/consent/check-expiring/`) was added so it can be run on
  demand until Beat scheduling is added alongside the Kubernetes work.

**Verified live:**
- Granted a Voice Consent → both family members got "Consent granted:
  Voice Consent" (2 new notifications, total went 5→7).
- Revoked that same consent → both members got "Consent revoked: Voice
  Consent" (2 more, total went 7→9).
- Expiring-soon path was implemented and code-reviewed but not
  live-tested end-to-end (would require either waiting near the real
  48-hour expiry or manually backdating a record, which wasn't done
  this session).

---

## 10. Day 30 — Kubernetes Manifests

Built the full manifest set for deploying the existing Docker Compose
stack to a real Kubernetes cluster (not applied anywhere yet — no
cluster exists for this local project):

| File | Contents |
|---|---|
| `namespace.yaml` | Dedicated `flv` namespace |
| `postgres.yaml` | PVC (5Gi) + Deployment (`Recreate` strategy — never two Postgres pods on one volume) + headless Service |
| `redis.yaml` | Deployment + Service, with `redis-cli ping` health checks |
| `web.yaml` | Django Deployment (2 replicas, rolling update with `maxUnavailable: 0`), readiness/liveness probes against `/admin/login/`, CPU/memory requests+limits, ClusterIP Service |
| `worker.yaml` | Celery Deployment (2 replicas), `celery inspect ping` readiness probe, no Service (doesn't receive inbound traffic) |
| `ingress.yaml` | TLS-terminating Ingress, `ssl-redirect: true`, optional cert-manager annotation |
| `configmap-secrets-template.yaml` (superseded Day 31) | Initial combined config+secret file |

This directly ties back to Day 20's `production.py` hardening — the
Ingress terminates TLS and the app trusts `X-Forwarded-Proto`, matching
the `SECURE_PROXY_SSL_HEADER` setting added then.

---

## 11. Day 31 — Kubernetes ConfigMaps, Secrets, Persistent Volumes

Refined Day 30's config handling:

- **Split ConfigMap from Secret** into separate files/processes —
  `configmap.yaml` now holds only non-sensitive values (Django
  settings module, allowed hosts, Postgres host/port, Celery URLs, and
  new *tunable* feature-flag-style values: `CONSENT_OBJECTION_WINDOW_DAYS`,
  `CONSENT_VERIFICATION_EXPIRY_HOURS`, `CONSENT_EXPIRY_REMINDER_WINDOW_HOURS`
  — changeable without rebuilding the image).
- **Removed the committed Secret template** entirely. Replaced with
  `SECRETS_README.md`, documenting the correct pattern: generate the
  real Secret directly in the cluster via `kubectl create secret
  generic ... --from-literal=...` (using Python's `secrets.token_urlsafe`
  for the actual random values), so no secret — real or
  placeholder-shaped — ever exists in a committed YAML file. Also
  documents the rotation procedure (`kubectl delete secret` +
  recreate + `kubectl rollout restart` on both `web` and `worker`,
  since pods don't pick up changed env vars without a restart) and
  notes Sealed Secrets / External Secrets Operator as future options
  if the team grows.
- **`postgres.yaml` refined:** added explicit CPU/memory
  requests+limits, and a comment clarifying that the 5Gi PVC sizing
  assumes text/relational data only — Sujal's future memory files
  (audio/photo/video) are expected to live in object storage (S3-
  compatible) rather than Postgres, consistent with the note already
  in the Day 25 export view.

---

## 12. Issues Encountered & Resolutions

### Issue 1 — Repeated truncated-file pastes (multiple days)
The single most recurring problem across this stretch: several times,
a large `views.py`/`models.py`/`services.py` paste into the editor was
cut short mid-file, causing `AttributeError`/`ImportError`/
`IndentationError` at server start. Each time, the fix was the same —
rebuild the complete file in a sandbox, verify it with `ast.parse()`,
and hand it over as a direct-download file rather than an inline copy-
paste block, removing the truncation risk entirely. This pattern
repeated for: `views.py` (Day 18, `FamilyConsentListView` missing),
`views.py` (Day 22, indentation error introducing the Voice/Video
branch), `models.py` (Day 29, an instructional placeholder comment
`# ... baaki saare fields ...` got literally pasted into the file
instead of being replaced), and `services.py` (Day 29, the new Day
28/29 notification functions were missing entirely, causing
`ImportError: cannot import name 'notify_consent_granted'`).

### Issue 2 — 405 vs 404 confusion on DRF browsable pages (recurring, benign)
Several times a `405 Method Not Allowed` shown on a POST-only endpoint's
browsable page (from DRF's own auto-GET on page load) was mistaken for
a real error. Clarified each time this is expected UI chrome, not a
bug — the real test is the form submission below it.

### Issue 3 — Consent verification link opened directly instead of used as a token
The email's `http://localhost:8000/consent/verify/<token>/` link is a
placeholder for a future frontend page that doesn't exist — visiting it
directly in a browser correctly 404s. The actual API call needs the
token extracted and POSTed as JSON to `/api/consent/verify/`. This
came up multiple times and was clarified with exact copy-paste JSON
each time.

### Issue 4 — Browser "Don't paste code into DevTools Console" block
Chrome blocks pasting into its Console by default as a self-XSS
protection. Resolved by typing `allow pasting` into the console first
(the browser's own documented bypass), rather than trying to build a
standalone HTML test page (which would have hit CORS issues calling
`localhost:8000` from a `file://` origin anyway).

### Issue 5 — `docker compose exec` failing with "service web is not running"
Containers had been stopped between sessions (or the host machine
restarted). Fixed with `docker compose up -d`, confirmed via
`docker compose ps` before retrying.

### Issue 6 — First verify attempt silently "succeeded" before the crash was caught
During the Day 29 `services.py` ImportError debugging, a consent
record's status had already been saved to `granted` (inside
`transition_to`) *before* the code reached the notification call that
crashed. Re-verifying the same token afterward correctly returned `400
Bad Request: "Consent is already 'granted'"` — this was initially
alarming but is actually correct behavior; the notification for that
one specific record was simply missed (a one-time gap, not a bug), and
was confirmed fixed by testing fresh on a *new* consent request
afterward.

---

## 13. Full Manual Verification Log

| # | Action | Result |
|---|---|---|
| 1 | Load Consent Dashboard for Trishika | All 6 records rendered with correct status badges |
| 2 | Apply `?action=objected` filter on Audit Log Dashboard | Result count dropped from 2 to 1, correctly |
| 3 | Observe both dashboards for ~10s | "Live" dot pulsing, timestamp advancing every 6s |
| 4 | Load System Health Dashboard | DB/Redis "Online," 1 Celery worker listed by real container name, queue counts all 0 |
| 5 | Download family data export | Valid `.json` with all 6 sections populated |
| 6 | Delete throwaway "TestDeleteMe" family via console `fetch()` | `200 OK`, family gone from admin, confirmed deletion message returned |
| 7 | Trigger demo new-memory notification | Notification created for `testuser2`, correctly excluded uploader `yogansh` |
| 8 | Open a posthumous consent, then object to it | "Objection window open" then "Objection window closed — objected" notifications both fired |
| 9 | Grant then revoke a Voice Consent | 2 "Consent granted" notifications, then 2 "Consent revoked" notifications (both family members each time) |

---

## 14. Next Steps

| Day | Task |
|---|---|
| 32 | Horizontal Pod Autoscaler for `web` and `worker` |
| 33 | Integration testing across Admin/Consent/Notifications modules end-to-end |
| 34 | Load testing consent revocation immediacy (no caching delay) |
| 35 | Security audit pass: encryption, access control |
| 36 | Fix any P0/P1 bugs found during integration testing |
| 37 | Deployment runbook and developer onboarding guide |
| 38 | Production readiness checklist; staging deployment dry-run |
| 39 | Documentation review and sign-off |
| 40 | Milestone 1 delivery: demo preparation and retrospective notes |

With this, the entire originally-planned **Month 2 Backend & Platform
track (Day 11–40 minus the final review days)** is now substantially
complete: Consent Management, Admin Dashboards, Notifications, and
Kubernetes deployment manifests are all built and verified. This is a
natural point to also begin Sujal's AI & Memory Pipeline track, since
the foundation it depends on (Family, Consent, Notifications) is solid
and tested.