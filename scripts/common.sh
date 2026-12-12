#!/usr/bin/env bash
# Shared settings. Override any of them from the environment.
set -euo pipefail
export CLUSTER_NAME="${CLUSTER_NAME:-placement-portal}"
export AWS_REGION="${AWS_REGION:-ap-south-2}"
export NAMESPACE="${NAMESPACE:-placement-portal}"

need() {
  for cmd in "$@"; do
    command -v "$cmd" >/dev/null 2>&1 || { echo "error: '$cmd' is not installed or not on PATH" >&2; exit 1; }
  done
}

log() { printf '\n==> %s\n' "$*"; }
