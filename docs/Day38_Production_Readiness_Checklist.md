# Family Legacy Vault — Production Readiness Checklist

**Day 38** | Bhishmraj — Backend & Platform

**Honesty note:** this project has no real staging/production
infrastructure yet (local Docker Compose only). This checklist is
what must be true before a real deployment — items are marked ✅ Done,
⚠️ Partial, or ❌ Not yet, reflecting actual current state, not
aspirational status.

---

## Application

| Item | Status |
|---|---|
| All planned Month 1–2 features built (Account/Family, Consent, Notifications, Admin dashboards) | ✅ Done |
| Automated test suite passing | ✅ 48/48 (Day 36) |
| Integration tests covering cross-module flows | ✅ Done (Day 33) |
| Security audit completed | ✅ Done (Day 35) — no critical/high findings |
| Load test on critical path (consent revocation) | ✅ Done (Day 34) — 0 stale reads at 100 concurrent |
| Demo/scaffolding endpoints removed or gated | ❌ Not yet — `MemoryUploadGateCheckView` (Day 18) and `DemoNewMemoryNotificationView` (Day 27) still present; safe (properly permission-gated) but should be removed once Sujal's real modules exist |

## Configuration & Secrets

| Item | Status |
|---|---|
| Real `DJANGO_SECRET_KEY` generated (not the `.env` placeholder) | ❌ Not yet — must happen at actual deploy time |
| `DJANGO_SETTINGS_MODULE=config.settings.production` used in prod | ✅ Ready — file exists and is hardened (Day 20) |
| `DJANGO_ALLOWED_HOSTS` set to real domain | ❌ Not yet — currently a placeholder in `k8s/configmap.yaml` |
| Secrets generated via `kubectl create secret`, never committed | ✅ Documented (Day 31) |
| HTTPS/HSTS/secure-cookie settings | ✅ Done (Day 20) |

## Infrastructure

| Item | Status |
|---|---|
| Kubernetes manifests written | ✅ Done (Day 30–32): namespace, postgres, redis, web, worker, ingress, configmap, HPA |
| Manifests actually applied to a cluster | ❌ Not yet — no cluster provisioned |
| Database encryption at rest | ❌ Pending — infra-level setting, not yet applicable |
| Redis auth + TLS | ❌ Pending — currently unauthenticated, acceptable only because it holds no sensitive data yet |
| TLS certificate / Ingress | ❌ Pending — manifest ready, cert-manager not yet installed anywhere |
| Autoscaling (HPA) | ✅ Manifest ready (Day 32); untested against real load since no cluster exists |

## Observability

| Item | Status |
|---|---|
| System health dashboard (DB/Redis/Celery) | ✅ Done (Day 24) |
| Consent audit trail (who/what/when/device/IP) | ✅ Done (Day 16) |
| Structured application logging beyond Django defaults | ❌ Not yet — relying on `runserver`/gunicorn stdout only |
| Alerting (e.g. on queue backlog, worker down) | ❌ Not yet — dashboard is pull-based (someone has to look), no push alerts configured |

## Data Safety

| Item | Status |
|---|---|
| Full family data export (FR-8.3) | ✅ Done (Day 25) |
| Full family data deletion, audit trail preserved | ✅ Done (Day 26) |
| Database backup strategy | ❌ Not yet — no backup/restore procedure defined; this is a real gap that must be closed before real family data is ever stored |
| Consent state machine enforced at the model layer | ✅ Done (Day 11) |

## Staging Dry-Run

**Cannot be performed** — there is no staging environment or cluster
available for this project at its current stage. What a dry-run
*would* involve, once a cluster exists:

1. Deploy to a staging namespace using the Day 37 runbook, with a
   staging domain and a real (but non-production) database.
2. Run the full migration set from empty.
3. Create a test family end-to-end through the UI/API (not just via
   Django shell) — signup, invite, consent, notification, dashboard.
4. Run the Day 33 integration test suite against the staging API
   (would require adapting them to hit real HTTP endpoints rather
   than Django's in-process test client).
5. Run the Day 34 load test command against staging to confirm
   revocation immediacy holds under real network conditions, not just
   in-process.
6. Verify HTTPS, HSTS, and secure cookies are actually active (not
   just configured) by inspecting response headers with `curl -I`.

**This is flagged as outstanding work**, not silently skipped — the
project is not yet at the infrastructure stage where this step is
possible to complete.

---

## Summary: Go/No-Go for Real Production

**No-Go** — and that's expected and fine at this stage. The
*application layer* (all Bhishmraj-track features, tests, security
review) is genuinely production-quality. What's missing is entirely
*infrastructure provisioning* — an actual cluster, real secrets, a
real domain, and a backup strategy. None of that can be completed from
inside this local development environment; it requires an actual
target environment to exist first.
