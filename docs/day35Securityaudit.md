# Family Legacy Vault — Day 35 Security Audit

**Track:** Bhishmraj — Backend & Platform
**Date:** 18 July 2026
**Scope:** Access control review across all endpoints (Day 4–34) + encryption posture update (follow-up to Day 20)

---

## 1. Access Control Review — Endpoint by Endpoint

Every view's `permission_classes` and object-level authorization logic
was reviewed for two failure modes: (a) missing authentication/
authorization entirely, (b) **IDOR** — Insecure Direct Object
Reference, where an authenticated user could access another family's
data by guessing/supplying a different UUID.

| Endpoint | Auth Required | Object-Level Check | Verdict |
|---|---|---|---|
| `POST /api/families/` | ✅ | N/A (creates new) | OK |
| `GET /api/families/mine/` | ✅ | Filtered to `request.user`'s own memberships | OK |
| `POST /api/families/invite/` | ✅ | Must be Admin of the target family | OK |
| `POST /api/families/invite/accept/` | ✅ | Token-based; see Finding 1 below | ⚠️ Documented tradeoff |
| `GET /api/families/<id>/members/` | ✅ | Must be a member of that family | OK |
| `PATCH/DELETE /api/families/members/<id>/` | ✅ | Must be Admin; last-Admin protection | OK |
| `POST /api/families/relationships/` | ✅ | Must be Admin | OK |
| `GET /api/families/<id>/tree/` | ✅ | Must be a member | OK |
| `POST /api/consent/` | ✅ | Must be Admin; subject must belong to given family | OK |
| `POST /api/consent/verify/` | ✅ | Must be `subject_member.user` themself | OK — see Finding 2 (throttling) |
| `POST /api/consent/object/` | ✅ | Must be a member of that family | OK |
| `POST /api/consent/revoke/` | ✅ | Must be the granter or an Admin | OK |
| `GET /api/consent/family/<id>/` | ✅ | Must be a member | OK |
| `GET /api/consent/subject/<id>/` | ✅ | Must be a member of the subject's family | OK |
| `GET /api/consent/subject/<id>/gates/` | ✅ | Must be a member | OK |
| `GET /api/consent/family/<id>/audit-log/` | ✅ | Must be Admin (stricter than the consent list itself — correct, this is a more sensitive who/what/when trail) | OK |
| `GET /api/notifications/` | ✅ | Filtered to `request.user` as recipient | OK |
| `POST /api/notifications/<id>/read/` | ✅ | Must be the recipient | OK |
| `GET /api/admin-tools/system-health/` | ✅ | `IsAdminUser` (Django staff) — correctly site-wide, not family-scoped, since this is infra info | OK |
| `GET /api/admin-tools/export/<id>/` | ✅ | Must be Admin of that family | OK |
| `DELETE /api/admin-tools/delete-family/<id>/` | ✅ | Must be Admin; requires exact family-name confirmation | OK |

### Finding 1 — `invite/accept/` doesn't verify the accepting user's email matches the invite's email
**Status: documented design tradeoff, not fixed.**
An `Invite` has an `email` field (where it was sent), but
`InviteAcceptView` only checks that the token is valid and unused — it
does not check `request.user.email == invite.email`. In practice this
means: whoever holds the token (i.e., whoever received or was forwarded
the email) can accept the invite as *whichever account they're logged
into*, not necessarily one matching that email address.

This is standard behavior for most invite-link systems (Slack, Notion,
etc. all work this way) and is not being changed, but it's worth
stating explicitly: **the security boundary here is "possession of the
7-day, single-use token," not "email address match."** If tighter
binding is ever wanted, the fix would be adding an email-match check
in `InviteAcceptView.post()`.

### Finding 2 — No rate limiting on token-guessing surfaces
**Status: fixed today.**
`consent-verify` and `invite-accept` both accept a UUID token with no
throttling. UUID4 tokens have 122 bits of entropy, making brute-force
guessing computationally infeasible on its own — but defense-in-depth
says a sensitive endpoint accepting a bearer-token-like value should
still be rate-limited, in case a token is ever leaked partially (e.g.
via a logging misconfiguration) or an attacker is targeting a small
known set of candidate tokens.

**Fix:** added `DEFAULT_THROTTLE_CLASSES` /
`DEFAULT_THROTTLE_RATES` to `REST_FRAMEWORK` settings, and a
`throttle_scope = "token_verify"` (10 requests/minute) on both
`ConsentVerifyView` and `InviteAcceptView`.

### Finding 3 — Demo/scaffolding endpoints should not ship to real production
`MemoryUploadGateCheckView` (Day 18) and `DemoNewMemoryNotificationView`
(Day 27) exist purely to prove the consent-gating and notification
mechanisms work correctly *ahead of* Sujal's real Memory Upload module
being built. They are properly permission-gated (no unauthorized
access), so there's no active vulnerability — but they're placeholder
scaffolding, not real features, and should be removed once
`apps/memories` has real views that call the same underlying
functions/permissions directly.

**Action:** noted here rather than removed now, since they're still
useful for testing until Sujal's module exists. Added to the Day 40
pre-launch checklist (see Next Steps).

### No IDOR vulnerabilities found
Every endpoint that accepts a UUID in the URL or body (family ID,
member ID, consent ID, subject ID) was checked, and each one runs an
explicit membership/ownership/admin check against the *authenticated
user*, not just "does this UUID exist." Guessing another family's UUID
does not leak or allow modification of that family's data anywhere in
the current codebase.

---

## 2. Encryption Posture — Update to Day 20's Audit

Day 20 covered this in detail; this section only notes what's changed
since (i.e., nothing structural — no new encryption-relevant surfaces
were added in Days 21–34) and re-confirms the still-outstanding items:

| Item | Status |
|---|---|
| Passwords (PBKDF2 hashing) | ✅ Unchanged, always safe |
| `production.py` HTTPS/HSTS/secure-cookie settings | ✅ Unchanged from Day 20, still correct |
| Real `DJANGO_SECRET_KEY` | ❌ Still a placeholder in `.env` — **must** be replaced with a real secret before any deployment (Day 31's `SECRETS_README.md` documents the correct `kubectl create secret` generation command for when that happens) |
| Database encryption at rest | ❌ Still an infra-level setting, not yet applicable (no real cluster/managed DB exists yet) |
| Redis auth/TLS | ❌ Still `requirepass`-less in dev; flagged again for before production |
| Consent/notification data (IP, user agent, messages) | Reviewed — nothing here is more sensitive than what's already covered; no new PII categories were introduced in Days 21–34 beyond what Day 20 already accounted for |

**No new encryption gaps were introduced by the Admin Dashboard,
Notifications, or Kubernetes work done since Day 20.**

---

## 3. Summary

| Category | Result |
|---|---|
| IDOR / unauthorized cross-family access | None found |
| Missing authentication | None found |
| Missing authorization (role checks) | None found |
| Rate limiting on sensitive endpoints | Gap found and fixed today |
| Encryption in transit (app-level config) | Already correct since Day 20 |
| Encryption at rest | Still pending real infrastructure (expected at this stage) |
| Scaffolding/demo code in the API surface | 2 endpoints flagged for pre-launch removal |

**Overall: no critical or high-severity findings.** The one concrete
fix made today (throttling) is a defense-in-depth hardening, not a
patch for an actively exploitable bug — token entropy already made
brute-forcing impractical, throttling just closes the gap formally.

---

## 4. Next Steps

| Day | Task |
|---|---|
| 36 | Fix any P0/P1 bugs found during integration testing (Day 33) — none currently open |
| 37 | Deployment runbook and developer onboarding guide |
| 38 | Production readiness checklist; staging deployment dry-run — **include removing/gating the Day 18 and Day 27 demo endpoints here** |
| 39 | Documentation review and sign-off |
| 40 | Milestone 1 delivery: demo preparation and retrospective notes |