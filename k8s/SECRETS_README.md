# Family Legacy Vault — Kubernetes Secrets

**Day 31 note:** the earlier `configmap-secrets-template.yaml` (Day 30)
combined the ConfigMap and a Secret in one file. Splitting them (this
file's process + `configmap.yaml`) is the correct pattern — Secrets
should never be generated from a checked-in YAML with real values, even
placeholder-looking ones, because it's too easy to accidentally commit
a real secret into that same file later.

## Generating the real Secret (run this, don't commit its output)

```bash
kubectl create secret generic flv-secrets \
  --namespace flv \
  --from-literal=DJANGO_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(50))')" \
  --from-literal=POSTGRES_DB='flv_db' \
  --from-literal=POSTGRES_USER='flv_user' \
  --from-literal=POSTGRES_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
```

This creates the Secret directly in the cluster — no YAML file with
real values ever touches disk or version control.

## Rotating a secret (e.g. after a suspected leak)

```bash
kubectl delete secret flv-secrets -n flv
# re-run the create command above with fresh values
kubectl rollout restart deployment/web -n flv
kubectl rollout restart deployment/worker -n flv
```

Restarting the deployments is required — pods don't pick up a changed
Secret automatically unless they're restarted (env vars are injected at
container start, not watched live).

## For teams with more than one person managing secrets

At this project's current size, the `kubectl create secret` command
above is enough. If the team grows, consider:
- **Sealed Secrets** (Bitnami) — lets you commit an *encrypted* version
  of the Secret to Git safely, decrypted only by the cluster's
  controller.
- **External Secrets Operator** — pulls secrets from an external vault
  (AWS Secrets Manager, HashiCorp Vault, etc.) instead of storing them
  in Kubernetes at all.

Neither is necessary yet — noting them here so the decision isn't
forgotten when it becomes relevant.