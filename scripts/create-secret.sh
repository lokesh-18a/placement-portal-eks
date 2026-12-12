#!/usr/bin/env bash
# Creates the portal-secret in the current kube context. Values come from the environment
# or are generated; nothing secret is ever written to the repo.
source "$(dirname "$0")/common.sh"
need kubectl openssl

POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-$(openssl rand -hex 16)}"
SECRET_KEY="${SECRET_KEY:-$(openssl rand -hex 32)}"
ADMIN_EMAIL="${ADMIN_EMAIL:-admin@institute.com}"
ADMIN_PASSWORD="${ADMIN_PASSWORD:-$(openssl rand -hex 8)}"

kubectl get namespace "$NAMESPACE" >/dev/null 2>&1 || kubectl create namespace "$NAMESPACE"
kubectl -n "$NAMESPACE" create secret generic portal-secret \
  --from-literal=SECRET_KEY="$SECRET_KEY" \
  --from-literal=POSTGRES_PASSWORD="$POSTGRES_PASSWORD" \
  --from-literal=DATABASE_URL="postgresql+psycopg2://portal:${POSTGRES_PASSWORD}@postgres:5432/portal" \
  --from-literal=ADMIN_EMAIL="$ADMIN_EMAIL" \
  --from-literal=ADMIN_PASSWORD="$ADMIN_PASSWORD" \
  --dry-run=client -o yaml | kubectl apply -f -

echo "portal-secret ready. Admin login: $ADMIN_EMAIL (password: kubectl -n $NAMESPACE get secret portal-secret -o jsonpath='{.data.ADMIN_PASSWORD}' | base64 -d)"
