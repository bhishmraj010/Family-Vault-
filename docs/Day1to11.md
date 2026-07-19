# Family Legacy Vault — Detailed Progress Report

**Track:** Bhishmraj — Backend & Platform
**Date:** 10 July 2026
**Days Covered:** Day 1 – Day 11 (Month 1: Foundation & Core Development)
**Overall Status:** Day 1–11 complete and verified working end-to-end. Day 12 next.

---

## Table of Contents
1. [Environment & Infrastructure (Day 1–3)](#1-environment--infrastructure-day-13)
2. [Account & Family Management Module (Day 4–10)](#2-account--family-management-module-day-410)
3. [Consent Management Module (Day 11)](#3-consent-management-module-day-11)
4. [All Issues Encountered & Resolutions](#4-all-issues-encountered--resolutions)
5. [Full Test Results](#5-full-test-results)
6. [Manual API Verification Log](#6-manual-api-verification-log)
7. [Next Steps](#7-next-steps)
8. [Environment Reference](#8-environment-reference)

---

## 1. Environment & Infrastructure (Day 1–3)

### 1.1 What was built

**Project structure (Day 1–2):**
```
flv_project/
├── config/
│   ├── settings/
│   │   ├── base.py        # shared settings
│   │   ├── local.py        # DEBUG=True, console email backend
│   │   └── production.py
│   ├── celery.py
│   ├── urls.py
│   ├── wsgi.py / asgi.py
├── apps/
│   ├── accounts/            # Bhishmraj track
│   ├── consent/              # Bhishmraj track
│   ├── notifications/        # Bhishmraj track
│   ├── admin_audit/           # Bhishmraj track
│   ├── memories/              # Sujal track (scaffolded only)
│   ├── persona_chat/          # Sujal track (scaffolded only)
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
├── .env
└── manage.py
```

**`docker-compose.yml` (Day 3):** four services —

| Service | Image / Build | Purpose | Healthcheck |
|---|---|---|---|
| `web` | built from `Dockerfile` | `runserver 0.0.0.0:8000` | depends on postgres + redis healthy |
| `worker` | built from `Dockerfile` | `celery -A config worker -l info` | depends on postgres + redis healthy |
| `postgres` | `postgres:16-alpine` | primary DB | `pg_isready` every 5s |
| `redis` | `redis:7-alpine` | Celery broker/backend + Django cache | `redis-cli ping` every 5s |

**`requirements.txt`:** Django 5.0, djangorestframework, celery[redis], redis, psycopg2-binary, gunicorn, python-dotenv — all lightweight, no heavy ML packages yet (those come with Sujal's AI track later).

### 1.2 Build process observed

First `docker compose up --build` took roughly 95 seconds total:
- Pulled `redis:7-alpine` (20s) and `postgres:16-alpine` (35s) in parallel
- Built the `web`/`worker` image from `python:3.11-slim`:
  - `apt-get install build-essential libpq-dev` (needed to compile `psycopg2-binary`) — ~44s
  - `pip install -r requirements.txt` — ~17s
- This is normal and expected; subsequent builds are cached and much faster.

### 1.3 Custom User model

```python
# apps/accounts/models.py
from django.contrib.auth.models import AbstractUser

class User(AbstractUser):
    pass
```//
Set as `AUTH_USER_MODEL = "accounts.User"` in `base.py` from the start, per Django best practice (swapping the user model later is painful), even though role/family fields were added afterward.

---

## 2. Account & Family Management Module (Day 4–10)

**SRS Reference:** Section 3.1, Functional Requirements FR-1.1 – FR-1.4

### Day 4–5 — Schema design + migrations

Three models were designed and implemented:

```python
class Family(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

class FamilyMember(models.Model):
    class Role(models.TextChoices):
        ADMIN = "admin", "Family Admin"
        MEMBER = "member", "Member"
        SUBJECT = "subject", "Subject (person being remembered)"
        CHILD = "child", "Child"

    family = models.ForeignKey(Family, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.MEMBER)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("family", "user")
```

Migration `accounts.0001_initial` created the `User` table; `accounts.0002_family_familymember` added `Family` and `FamilyMember`.

### Day 6 — Family workspace creation API (FR-1.1)

```python
class FamilyCreateView(generics.CreateAPIView):
    queryset = Family.objects.all()
    serializer_class = FamilySerializer
    permission_classes = [permissions.IsAuthenticated]

    def perform_create(self, serializer):
        family = serializer.save(created_by=self.request.user)
        FamilyMember.objects.create(family=family, user=self.request.user, role=FamilyMember.Role.ADMIN)
```

`POST /api/families/` — the creating user is atomically made that
family's Admin in the same request (FR-1.3 tie-in).

**Verified live:** created family "Trishika" → `201 Created`,
`created_by: 1`, and a `FamilyMember` row with `role: admin` confirmed
via `/api/families/mine/`.

### Day 7 — Invite-member flow via email/link (FR-1.2)

New model:
```python
class Invite(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        EXPIRED = "expired", "Expired"
        REVOKED = "revoked", "Revoked"

    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    family = models.ForeignKey(Family, on_delete=models.CASCADE, related_name="invites")
    email = models.EmailField()
    role = models.CharField(max_length=20, choices=FamilyMember.Role.choices, default=FamilyMember.Role.MEMBER)
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
```

Two endpoints:
- `POST /api/families/invite/` — Family Admin-only (enforced in
  `perform_create`, raises `PermissionDenied` otherwise). Creates an
  `Invite` with a 7-day expiry and sends an email (console backend in
  dev — `EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"`
  was added to `local.py`) containing a link with the token.
- `POST /api/families/invite/accept/` — any authenticated user submits
  the token; the view checks `status == PENDING` and
  `expires_at >= now()` before creating the `FamilyMember` and marking
  the invite `ACCEPTED`. Expired invites are auto-marked `EXPIRED` on
  the failed attempt.

**Verified live:** invite created for `v77406641@gmail.com` with role
`member` → `201 Created` with a token
(`2278dbb9-8c89-49e9-882c-fc47f7aa712b`). Accepting that token (logged
in as the same test user, since no second real user was available)
returned `200 OK`, `"Joined Trishika as member."`.

### Day 8 — Role-based access control (FR-1.3)

```python
class IsFamilyAdmin(permissions.BasePermission):
    def has_object_permission(self, request, view, obj):
        family = obj if hasattr(obj, "members") else getattr(obj, "family", None)
        if family is None:
            return False
        return FamilyMember.objects.filter(
            family=family, user=request.user, role=FamilyMember.Role.ADMIN
        ).exists()
```

Applied to:
- `FamilyMemberListView` — a manual membership check (not just
  `IsAuthenticated`) raises `PermissionDenied` for non-members
  (`GET /api/families/<id>/members/`).
- `FamilyMemberDetailView` (`PATCH`/`DELETE`) — requires
  `IsFamilyAdmin`. `perform_destroy` additionally blocks removing a
  family's **last remaining Admin**:
  ```python
  def perform_destroy(self, instance):
      if instance.role == FamilyMember.Role.ADMIN:
          other_admins = FamilyMember.objects.filter(
              family=instance.family, role=FamilyMember.Role.ADMIN
          ).exclude(pk=instance.pk)
          if not other_admins.exists():
              raise PermissionDenied("Cannot remove the last remaining Admin of a family.")
      instance.delete()
  ```

**Verified live:** `GET /api/families/<id>/members/` returned `200 OK`
with the member list for a family member (self); no negative-path
(non-member) test was performed manually, but is covered by an
automated test (see Day 10).

### Day 9 — Family tree model + visual tree API (FR-1.4)

```python
class FamilyRelationship(models.Model):
    class RelationType(models.TextChoices):
        PARENT_OF = "parent_of", "Parent of"
        SPOUSE_OF = "spouse_of", "Spouse of"
        SIBLING_OF = "sibling_of", "Sibling of"

    family = models.ForeignKey(Family, on_delete=models.CASCADE, related_name="relationships")
    from_member = models.ForeignKey(FamilyMember, on_delete=models.CASCADE, related_name="relationships_from")
    to_member = models.ForeignKey(FamilyMember, on_delete=models.CASCADE, related_name="relationships_to")
    relation_type = models.CharField(max_length=20, choices=RelationType.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("from_member", "to_member", "relation_type")
```

- `POST /api/families/relationships/` — Admin-only, adds a tree edge.
- `GET /api/families/<id>/tree/` — returns `{ "members": [...],
  "relationships": [...] }`, a graph-ready structure (nodes + edges)
  for a frontend to render. Membership-gated (403 for non-members).

**Verified live:** `GET /api/families/<id>/tree/` → `200 OK`,
`{"members": [...one admin...], "relationships": []}` — confirming the
serializer works with an empty relationship set before any edges are
manually added.

### Day 10 — Unit tests (15 total)

Test classes written in `apps/accounts/tests.py` using
`rest_framework.test.APITestCase`:

| Test class | Covers |
|---|---|
| `FamilyCreationTests` | creator becomes Admin; unauthenticated request rejected |
| `FamilyMemberListTests` | member can view list; non-member gets 403 |
| `InviteFlowTests` | admin can invite; non-admin cannot; accept joins family; expired/already-accepted/invalid-token invites are rejected |
| `MemberManagementTests` | admin can remove a member; non-admin cannot; last Admin cannot be removed |
| `FamilyTreeTests` | member can view tree; non-member gets 403 |

**Result:** `Ran 15 tests in 3.704s — OK` (all passing).

---

## 3. Consent Management Module (Day 11)

**SRS Reference:** Section 3.2, FR-2.1

Only the model + state machine were designed today (the API layer is
Day 12 onward).

```python
class ConsentRecord(models.Model):
    class ConsentType(models.TextChoices):
        LIVING_SUBJECT = "living_subject", "Living Subject Consent"
        POSTHUMOUS_FAMILY = "posthumous_family", "Posthumous Family Consensus"
        VOICE = "voice", "Voice Consent"
        VIDEO = "video", "Video Consent"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        GRANTED = "granted", "Granted"
        OBJECTED = "objected", "Objected"
        REVOKED = "revoked", "Revoked"
        EXPIRED = "expired", "Expired"

    ALLOWED_TRANSITIONS = {
        Status.PENDING: {Status.GRANTED, Status.OBJECTED, Status.EXPIRED},
        Status.GRANTED: {Status.REVOKED},
        Status.OBJECTED: set(),
        Status.REVOKED: set(),
        Status.EXPIRED: set(),
    }

    family = models.ForeignKey(Family, on_delete=models.CASCADE, related_name="consent_records")
    subject_member = models.ForeignKey(FamilyMember, on_delete=models.CASCADE, related_name="consent_records")
    consent_type = models.CharField(max_length=20, choices=ConsentType.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="consents_requested")
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="consents_granted")
    objection_window_ends_at = models.DateTimeField(null=True, blank=True)   # for Day 14 (FR-2.3)
    notes = models.TextField(blank=True)

    def transition_to(self, new_status, *, actor=None, save=True):
        allowed = self.ALLOWED_TRANSITIONS.get(self.status, set())
        if new_status not in allowed:
            raise ValidationError(f"Cannot transition ConsentRecord from '{self.status}' to '{new_status}'.")
        self.status = new_status
        self.responded_at = timezone.now()
        if actor is not None:
            self.granted_by = actor
        if save:
            self.save()
        return self
```

**Why a strict state machine matters here:** this is the single most
safety-critical model in the whole product — it gates whether a
person's memories can be used to build an AI persona of them at all.
Enforcing transitions in code (rather than leaving `status` as a free
`CharField` anyone could set to anything) means a `revoked` consent can
never accidentally be flipped back to `granted`, and a `pending`
consent can't skip straight to `revoked` without ever having been
granted. Any violation raises `ValidationError` immediately.

Migration `consent.0001_initial` applied cleanly.

---

## 4. All Issues Encountered & Resolutions

### Issue 1 — `ValueError: Dependency on app with no migrations: accounts`
- **When:** first `docker compose up --build`, `web` container.
- **Root cause:** `AUTH_USER_MODEL = "accounts.User"` was configured,
  but `accounts` had zero migration files. Django's built-in `auth`
  migrations declare a dependency on the custom user app's first
  migration; with none present, `MigrationLoader.add_external_dependencies`
  fails with this `ValueError`.
- **Fix:**
  ```
  docker compose exec web python manage.py makemigrations accounts
  docker compose exec web python manage.py migrate
  docker compose restart web
  ```
- **Outcome:** all 15 migrations (`contenttypes`, `auth`, `accounts`,
  `admin`, `sessions`) applied without further errors.

### Issue 2 — Custom `User` model missing from Django Admin
- **Root cause:** `apps/accounts/admin.py` was the untouched Django
  default stub (`# Register your models here.`), so nothing was
  registered with `admin.site`.
- **Fix:** `admin.site.register(User, UserAdmin)` (reusing Django's
  built-in `UserAdmin` for the familiar list/detail views).

### Issue 3 — Root URL `localhost:8000/` returns 404
- **Root cause:** not actually a bug — `config/urls.py` intentionally
  has no route for `/`; only `/admin/` and the `/api/...` prefixes are
  defined. Django's `DEBUG=True` technical 404 page lists every
  registered pattern it tried, which was surfaced and explained rather
  than "fixed."

### Issue 4 — `tests.py`: `SyntaxError: '(' was never closed`
- **Root cause:** manual copy-paste of a long file into the editor
  truncated content mid-statement (`Family.objects.create(name` cut
  off), twice, at the same line — indicating a clipboard/paste length
  issue rather than a code problem.
- **Fix:** the file was verified byte-for-byte with `ast.parse()` in a
  sandbox (confirmed syntactically valid) and delivered as a
  standalone downloadable `.py` file to eliminate copy-paste risk
  entirely.

### Issue 5 — Test failure: expected `401`, got `403`
- **Root cause:** the test `test_unauthenticated_user_cannot_create_family`
  assumed DRF returns `401 Unauthorized` for anonymous requests. DRF
  only returns `401` when an authenticator sets a `WWW-Authenticate`
  header (e.g. Basic Auth). With `SessionAuthentication` +
  `TokenAuthentication` configured (no Basic Auth), DRF's
  `NotAuthenticated` exception correctly maps to `403 Forbidden`
  instead.
- **Fix:** corrected the test's expected status code from `401` to
  `403`. No application code changed — the API behavior was already
  correct.

---

## 5. Full Test Results

```
Found 15 test(s).
Creating test database for alias 'default'...
System check identified no issues (0 silenced).
...............
----------------------------------------------------------------------
Ran 15 tests in 3.704s

OK
Destroying test database for alias 'default'...
```

All 15/15 tests passing as of the final run today.

---

## 6. Manual API Verification Log

| # | Action | Endpoint | Result |
|---|---|---|---|
| 1 | Docker Desktop shows engine running | — | Confirmed via UI screenshot |
| 2 | `docker compose ps` | — | All 4 services `Up`/`healthy` |
| 3 | Superuser login | `/admin/` | Logged in as `yogansh` |
| 4 | `User` registered in admin | `/admin/` | Confirmed visible |
| 5 | Create family "Trishika" | `POST /api/families/` | `201 Created` |
| 6 | List my families | `GET /api/families/mine/` | Confirmed family listed |
| 7 | Create invite | `POST /api/families/invite/` | `201 Created`, token issued |
| 8 | Accept invite (unauthenticated attempt) | `GET /api/families/invite/accept/` | `403` — expected, needed login |
| 9 | Accept invite (authenticated) | `POST /api/families/invite/accept/` | `200 OK`, "Joined Trishika as member." |
| 10 | List family members | `GET /api/families/<id>/members/` | `200 OK`, 1 member (self) |
| 11 | Fetch family tree | `GET /api/families/<id>/tree/` | `200 OK`, empty relationships as expected |
| 12 | `Family`/`FamilyMember`/`Invite`/`FamilyRelationship` registered in admin | `/admin/` | Confirmed |
| 13 | Migrations for `consent` app | CLI | `consent.0001_initial` applied cleanly |

---

## 7. Next Steps

| Day | Task | SRS Ref |
|---|---|---|
| 12 | Consent form capture API (before memory attribution) | FR-2.1 (cont.) |
| 13 | Living-subject consent verification flow via email/SMS | FR-2.2 |
| 14 | Posthumous objection-window logic, default 7 days | FR-2.3 |
| 15 | Consent revocation endpoint, immediate effect | FR-2.4 |
| 16 | Immutable consent audit log | FR-2.5 |
| 17 | Voice Consent & Video Consent as distinct types | FR-2.6, FR-2.7 |
| 18 | Enforce consent gating at API layer (middleware/permissions) | — |
| 19 | Unit + integration tests for consent module | — |
| 20 | Month 1 review: encryption pass, documentation | Sec. 5 |

---

## 8. Environment Reference

```bash
# start the full stack
docker compose up --build

# run migrations for a specific app
docker compose exec web python manage.py makemigrations <app>
docker compose exec web python manage.py migrate

# run tests for a specific app
docker compose exec web python manage.py test apps.<app>

# create an admin user
docker compose exec web python manage.py createsuperuser

# view logs without stopping containers
docker compose logs -f web
```

- Admin panel: `http://localhost:8000/admin/`
- API root: `http://localhost:8000/api/`
- Local Postgres: `localhost:5432` (`flv_db` / `flv_user` / `flv_pass`)
- Local Redis: `localhost:6379`