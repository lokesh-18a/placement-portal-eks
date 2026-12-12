#!/usr/bin/env bash
# Creates .env from .env.example and fills SECRET_KEY and POSTGRES_PASSWORD with random values.
# Never overwrites an existing .env; never prints the secrets.
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ -f .env ]]; then
  echo ".env already exists; not touching it. Delete or rename it first to start over." >&2
  exit 1
fi
command -v openssl >/dev/null || { echo "openssl is required" >&2; exit 1; }

cp .env.example .env
sed -i -e "s/^SECRET_KEY=$/SECRET_KEY=$(openssl rand -hex 32)/" \
       -e "s/^POSTGRES_PASSWORD=$/POSTGRES_PASSWORD=$(openssl rand -hex 24)/" \
       -e "s/^GRAFANA_ADMIN_PASSWORD=$/GRAFANA_ADMIN_PASSWORD=$(openssl rand -hex 16)/" .env
chmod 600 .env 2>/dev/null || true

echo "Created .env with a random SECRET_KEY, POSTGRES_PASSWORD and GRAFANA_ADMIN_PASSWORD."
echo "Now open .env and set ADMIN_PASSWORD and ADMIN_ALLOWED_IPS (and real SMTP settings if you want real email)."
