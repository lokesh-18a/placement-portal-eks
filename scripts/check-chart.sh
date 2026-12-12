#!/usr/bin/env bash
# Renders the Helm chart for every environment (monitoring on and off) and fails on problems that
# `helm lint` misses, such as a container with an empty image (a misplaced values key once did that).
set -euo pipefail
cd "$(dirname "$0")/.."
chart=charts/placement-portal
helm lint "$chart" -f "$chart/values-eks.yaml" >/dev/null
for values in values-kind.yaml values-eks.yaml; do
  for monitoring in false true; do
    out="$(helm template check "$chart" -f "$chart/values.yaml" -f "$chart/values-$([[ $values == values-kind.yaml ]] && echo kind || echo eks).yaml" --set monitoring.enabled=$monitoring)"
    if grep -nE '^\s*(- )?image:\s*("")?\s*$' <<<"$out"; then
      echo "error: empty image in $values (monitoring=$monitoring)" >&2; exit 1
    fi
    echo "ok: $values monitoring=$monitoring ($(grep -c '^kind:' <<<"$out") objects)"
  done
done
