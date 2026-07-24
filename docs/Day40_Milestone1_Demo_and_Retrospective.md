# Family Legacy Vault — Milestone 1 Delivery: Demo Prep & Retrospective

**Day 40** | Bhishmraj — Backend & Platform | 18 July 2026

---

## Milestone 1 Scope Recap

Original 40-day plan for the Backend & Platform track:
- **Month 1 (Day 1–10):** Foundation — Django/Docker setup, Account &
  Family Management
- **Month 2 (Day 11–40):** Consent Management, Admin Dashboards,
  Notifications, Kubernetes deployment, testing & hardening

**Both are complete.**

---

## Demo Script (suggested walkthrough order)

1. **Environment** — `docker compose up -d`, show all 4 services
   healthy via `docker compose ps` and the System Health dashboard.
2. **Account & Family** — create a family, invite a member, show the
   family tree API.
3. **Consent — the core safety feature** — walk through all four
   consent types live:
   - Living Subject: request → email link → self-verify → granted
   - Posthumous Family: request → 7-day objection window opens →
     either object (stops it) or auto-grant (simulate by backdating)
   - Voice / Video: same self-verification pattern, independently
     gated from each other and from memory use
   - Revoke a granted consent, show the feature gate close immediately
4. **Consent enforcement in practice** — hit the `demo-memory-upload`
   endpoint with and without consent granted, showing the `403` block
   live.
5. **Notifications** — show the notification list after each consent
   event above.
6. **Admin Dashboards** — Consent Ledger, Audit Trail (with filters),
   System Health — all live-updating.
7. **Data rights** — export a family's full data as JSON; delete a
   test family and show the consent audit trail survives, anonymized.
8. **Security & testing** — mention the 48/48 passing test suite, the
   Day 34 load test result (0 stale reads at 100 concurrent revokes),
   and the Day 35 security audit finding zero critical issues.
9. **Deployment readiness** — show the `k8s/` manifests exist and
   explain honestly that they're written but not yet applied to a
   real cluster (per Day 38's checklist).

## What to *not* overstate in the demo
- The `demo-memory-upload` and `demo-new-memory` endpoints are test
  scaffolding standing in for Sujal's not-yet-built Memory Upload
  module — say so plainly rather than presenting them as finished
  features.
- No real Kubernetes cluster has ever run this code — the manifests
  are reviewed and believed correct, but "written" and "proven in
  production" are different claims.
- Encryption at rest and database backups are explicitly not yet in
  place (Day 38) — this is infrastructure work, not something skipped
  carelessly.

---

## Retrospective

### What went well
- The consent state machine (Day 11) as the single enforcement point
  for all status transitions turned out to be the right foundational
  decision — every later feature (audit logging Day 16, notifications
  Day 28–29, gating Day 18) hooked into `transition_to()` instead of
  needing its own status-change logic, which kept behavior consistent
  by construction rather than by convention.
- Catching and fixing the Day 25 audit-log mislabeling bug via the
  *data export* feature (rather than a dedicated test) was a good
  reminder that building inspection/export tooling early surfaces real
  bugs that unit tests focused on individual functions can miss.
- The Day 26 "anonymize, don't destroy" decision for family deletion
  vs. consent audit trail was worth the extra design thought — a
  naive cascade-delete would have silently undermined the entire
  point of having an immutable audit log.

### What was harder than expected
- **File truncation during manual copy-paste was the single biggest
  recurring source of bugs** across this whole project (Days 9, 18,
  22, 27, 29 all hit variants of this). The eventual fix — verifying
  every non-trivial file with `ast.parse()` in a sandbox before
  handing it over as a direct download rather than an inline
  copy-paste block — should have been adopted from Day 1, not Day 18.
- Docker/container state issues (stopped containers, lost Redis cache
  after restart affecting the Day 35 throttle test) cost real
  debugging time that had nothing to do with application logic. A
  clearer mental model of "Redis has no persistent volume, so its
  state resets on every restart" earlier would have saved a full
  back-and-forth during Day 35.
- Testing `DELETE` requests with a body via DRF's browsable API is
  awkward (no auto-generated form); browser console `fetch()` calls
  became the practical workaround (Days 26, 29).

### What would be done differently next time
- Deliver every file as a verified, downloadable artifact from the
  start for anything longer than ~30 lines, rather than only switching
  to that approach after repeated truncation issues.
- Write the integration tests (Day 33) earlier, interleaved with
  feature work, rather than as a single dedicated day at the end —
  several of the cross-module behaviors they check (e.g. notification
  fan-out, audit trail survival after deletion) were things that could
  have been verified incrementally as each piece was built.

## Handoff Status

Ready for either: (a) continuation into Day 41+ of the original
40-day-per-track plan structure if one exists, or (b) the start of
Sujal's AI & Memory Pipeline track, which the Consent module was
deliberately built to support (`get_feature_gates`, `HasMemoryUseConsent`,
`HasVoiceChatConsent`, `HasVideoChatConsent` are ready to be dropped
into his Memory Upload and Persona Chat views without modification).
