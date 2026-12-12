#!/usr/bin/env bash
# Pushes .env into the cluster as the `portal-secret` Secret, then makes the running app use it.
#   ENV_FILE=path/to/.env bash scripts/create-secret.sh   (default: ./.env)
#
# Steps:
#   1. validate .env (required keys present, no placeholders)
#   2. render the Secret (nothing is changed if this fails)
#   3. if POSTGRES_PASSWORD changed and Postgres is already running: ALTER USER, then apply the Secret
#      (the postgres image only reads POSTGRES_PASSWORD when it creates a fresh database)
#   4. restart api / worker / beat so they load it (env vars are read at container start)
#   5. apply ADMIN_EMAIL / ADMIN_PASSWORD to the existing admin account
# No secret value is printed.
source "$(dirname "$0")/common.sh"
need kubectl
cd "$(dirname "$0")/.."
ENV_FILE="${ENV_FILE:-.env}"
[[ -f "$ENV_FILE" ]] || { echo "error: $ENV_FILE not found. Run: bash scripts/init-env.sh" >&2; exit 1; }

# KEY=value lines only, Windows line endings stripped, last definition wins.
TMP_ENV="$(mktemp)"; trap 'rm -f "$TMP_ENV"' EXIT
grep -E '^[A-Za-z_][A-Za-z0-9_]*=' "$ENV_FILE" | tr -d '\r' | grep -v -E '^(DATABASE_URL|GRAFANA_[A-Z_]*)=' > "$TMP_ENV"   # Grafana's lives in its own namespace
get() { grep -E "^$1=" "$TMP_ENV" | tail -1 | cut -d= -f2-; }

missing=()
for key in SECRET_KEY POSTGRES_USER POSTGRES_DB POSTGRES_PASSWORD ADMIN_EMAIL ADMIN_PASSWORD MAIL_SERVER MAIL_PORT; do
  val="$(get "$key")"
  if [[ -z "$val" || "$val" == "change-me" ]]; then missing+=("$key"); fi
done
if (( ${#missing[@]} )); then
  echo "error: set these in $ENV_FILE first: ${missing[*]}" >&2; exit 1
fi
if [[ "$(get POSTGRES_USER)" != "portal" || "$(get POSTGRES_DB)" != "portal" ]]; then
  echo "error: POSTGRES_USER and POSTGRES_DB must stay 'portal' (the chart and compose use that name)" >&2; exit 1
fi

kubectl get namespace "$NAMESPACE" >/dev/null 2>&1 || kubectl create namespace "$NAMESPACE"

# --- 2. render the Secret first, so nothing changes if this step fails ---
# Also store a ready-made DATABASE_URL (credentials URL-encoded) so any app version can use it.
NEW_PG="$(get POSTGRES_PASSWORD)"
PY="$(command -v python3 || command -v python || true)"
[[ -n "$PY" ]] || { echo "error: python is needed to URL-encode the database password" >&2; exit 1; }
DB_URL="$("$PY" -c 'import sys,urllib.parse as u; print("postgresql+psycopg2://portal:%s@postgres:5432/portal" % u.quote_plus(sys.argv[1]))' "$NEW_PG")"
echo "DATABASE_URL=$DB_URL" >> "$TMP_ENV"
MANIFEST="$(mktemp)"; trap 'rm -f "$TMP_ENV" "$MANIFEST"' EXIT
ENV_ARG="$TMP_ENV"; command -v cygpath >/dev/null && ENV_ARG="$(cygpath -m "$TMP_ENV")"   # Git Bash -> kubectl.exe
kubectl -n "$NAMESPACE" create secret generic portal-secret --from-env-file="$ENV_ARG" \
  --dry-run=client -o yaml > "$MANIFEST"
[[ -s "$MANIFEST" ]] || { echo "error: could not render the Secret from $ENV_FILE" >&2; exit 1; }

# --- 3. password rotation on a live database, then the Secret ---
OLD_PG="$(kubectl -n "$NAMESPACE" get secret portal-secret -o jsonpath='{.data.POSTGRES_PASSWORD}' 2>/dev/null | base64 -d 2>/dev/null || true)"
if [[ -n "$OLD_PG" && "$OLD_PG" != "$NEW_PG" ]] && kubectl -n "$NAMESPACE" get pod postgres-0 >/dev/null 2>&1; then
  log "POSTGRES_PASSWORD changed: updating the database user first"
  escaped="${NEW_PG//\'/\'\'}"   # SQL-escape single quotes; sent over stdin, not the command line
  printf "ALTER USER portal WITH PASSWORD '%s';\n" "$escaped" \
    | kubectl -n "$NAMESPACE" exec -i postgres-0 -- psql -U portal -d portal -v ON_ERROR_STOP=1 -q
fi
log "Applying secret/portal-secret from $ENV_FILE"
MANIFEST_ARG="$MANIFEST"; command -v cygpath >/dev/null && MANIFEST_ARG="$(cygpath -m "$MANIFEST")"
kubectl apply -f "$MANIFEST_ARG" >/dev/null

# --- 4. restart consumers (skip on a fresh namespace) ---
if kubectl -n "$NAMESPACE" get deploy api >/dev/null 2>&1; then
  log "Restarting api, worker and beat to load the new values"
  kubectl -n "$NAMESPACE" rollout restart deploy/api deploy/worker deploy/beat >/dev/null
  kubectl -n "$NAMESPACE" rollout status deploy/api --timeout=300s
  kubectl -n "$NAMESPACE" rollout status deploy/worker --timeout=300s

  # --- 5. admin credentials ---
  log "Applying ADMIN_EMAIL / ADMIN_PASSWORD to the admin account"
  kubectl -n "$NAMESPACE" exec deploy/api -c api -- flask --app app set-admin-password
fi
log "Done. Log in as $(get ADMIN_EMAIL) with the ADMIN_PASSWORD from $ENV_FILE."
