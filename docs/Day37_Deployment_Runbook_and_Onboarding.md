# Family Legacy Vault — Deployment Runbook & Developer Onboarding

**Day 37** | Bhishmraj — Backend & Platform

---

## Part 1: Developer Onboarding (Local Setup)

### Prerequisites
- Docker Desktop installed and running
- Git
- A code editor (VS Code recommended)

### First-time setup
```bash
git clone <repo-url>
cd flv_project
docker compose up --build
```
First build takes ~2-5 minutes (pulling images, installing dependencies).
Subsequent runs are fast (`docker compose up -d`).

### Apply migrations and create a superuser
```bash
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
```

### Daily workflow
```bash
docker compose up -d              # start everything in the background
docker compose ps                 # confirm all 4 services are healthy
# ... do your work, edit files — the dev server auto-reloads ...
docker compose logs -f web        # tail logs if debugging
docker compose down                # stop everything at end of day (data persists)
```

### Running tests
```bash
docker compose exec web python manage.py test apps.accounts
docker compose exec web python manage.py test apps.consent
docker compose exec web python manage.py test apps.consent.tests_integration
# or all at once:
docker compose exec web python manage.py test apps.accounts apps.consent apps.consent.tests_integration
```

### Making model changes
```bash
docker compose exec web python manage.py makemigrations <app_name>
docker compose exec web python manage.py migrate
```

### Key URLs (local)
| URL | Purpose |
|---|---|
| `http://localhost:8000/admin/` | Django admin |
| `http://localhost:8000/api/families/` | Family/account APIs |
| `http://localhost:8000/api/consent/` | Consent APIs |
| `http://localhost:8000/api/notifications/` | Notification APIs |
| `http://localhost:8000/api/admin-tools/consent-dashboard/<family_id>/` | Consent Ledger dashboard |
| `http://localhost:8000/api/admin-tools/audit-log/<family_id>/` | Audit Trail dashboard |
| `http://localhost:8000/api/admin-tools/system-health/dashboard/` | System Health dashboard (staff only) |

### Project layout
```
flv_project/
├── config/                  # Django project settings, urls, celery config
├── apps/
│   ├── accounts/            # Family, FamilyMember, Invite, FamilyRelationship
│   ├── consent/             # ConsentRecord, ConsentAuditLog, state machine, gating
│   ├── notifications/       # Notification model + services
│   ├── admin_audit/         # Admin dashboards, data export/deletion, system health
│   ├── memories/            # (Sujal's track — scaffolded)
│   └── persona_chat/        # (Sujal's track — scaffolded)
├── k8s/                     # Kubernetes manifests (not yet applied anywhere)
├── docs/                    # Progress reports, security audit, this runbook
└── docker-compose.yml
```

---

## Part 2: Production Deployment Runbook

**Status note:** no real Kubernetes cluster exists yet for this project.
This runbook describes the *procedure* to follow when one is
provisioned — it has not been executed against a live cluster.

### Step 1 — Provision the cluster
Any managed Kubernetes (EKS, GKE, AKS) or self-hosted cluster with:
- `metrics-server` installed (required for the Day 32 HPAs to function)
- An Ingress controller (e.g. nginx-ingress)
- `cert-manager` installed if using the Let's Encrypt annotation in `ingress.yaml`

### Step 2 — Build and push images
```bash
docker build -t <registry>/flv-web:1.0.0 .
docker push <registry>/flv-web:1.0.0
```
Update `image:` in `k8s/web.yaml` and `k8s/worker.yaml` to match.

### Step 3 — Create the namespace and secrets
```bash
kubectl apply -f k8s/namespace.yaml
```
Generate the real Secret (see `k8s/SECRETS_README.md` — never commit
real values):
```bash
kubectl create secret generic flv-secrets -n flv \
  --from-literal=DJANGO_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(50))')" \
  --from-literal=POSTGRES_DB='flv_db' \
  --from-literal=POSTGRES_USER='flv_user' \
  --from-literal=POSTGRES_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
```

### Step 4 — Apply the ConfigMap and infrastructure
```bash
kubectl apply -f k8s/configmap.yaml
kubectl apply -f k8s/postgres.yaml
kubectl apply -f k8s/redis.yaml
```
Wait for both to report `Running` and `Ready`:
```bash
kubectl get pods -n flv -w
```

### Step 5 — Run migrations against the new database
```bash
kubectl run flv-migrate --rm -it --restart=Never -n flv \
  --image=<registry>/flv-web:1.0.0 \
  --env-from=configmap/flv-config --env-from=secret/flv-secrets \
  -- python manage.py migrate
```

### Step 6 — Deploy the application
```bash
kubectl apply -f k8s/web.yaml
kubectl apply -f k8s/worker.yaml
kubectl apply -f k8s/hpa.yaml
kubectl apply -f k8s/ingress.yaml
```

### Step 7 — Verify
```bash
kubectl get pods -n flv
kubectl get ingress -n flv
curl -I https://<your-domain>/admin/login/
```

### Rollback procedure
```bash
kubectl rollout undo deployment/web -n flv
kubectl rollout undo deployment/worker -n flv
kubectl rollout status deployment/web -n flv
```

### Rotating secrets
See `k8s/SECRETS_README.md` — delete + recreate the Secret, then:
```bash
kubectl rollout restart deployment/web -n flv
kubectl rollout restart deployment/worker -n flv
```
