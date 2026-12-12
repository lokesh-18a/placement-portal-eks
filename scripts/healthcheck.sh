#!/usr/bin/env bash
# Probe a URL until it answers 2xx, with exponential back-off. Exit 0 = healthy, 1 = gave up.
#   bash scripts/healthcheck.sh http://<alb>/readyz [attempts]
set -uo pipefail
url="${1:?usage: healthcheck.sh URL [attempts]}"
attempts="${2:-5}"
delay=1
for ((i = 1; i <= attempts; i++)); do
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$url")"
  if [[ "$code" =~ ^2 ]]; then
    echo "healthy: $url -> $code (attempt $i)"
    exit 0
  fi
  echo "attempt $i/$attempts: $url -> ${code:-no response}; retrying in ${delay}s" >&2
  sleep "$delay"
  delay=$((delay * 2))
done
echo "unhealthy: $url did not return 2xx after $attempts attempts" >&2
exit 1
