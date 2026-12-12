#!/usr/bin/env bash
# Local cluster: build images, load them into kind, deploy. Portal at http://localhost:8080
source "$(dirname "$0")/common.sh"
need docker kind kubectl
cd "$(dirname "$0")/.."
[[ -f .env ]] || { echo "error: no .env; run: bash scripts/init-env.sh" >&2; exit 1; }

if ! kind get clusters | grep -qx portal; then
  log "Creating kind cluster"
  kind create cluster --config k8s/overlays/kind/kind-cluster.yaml
fi

log "Building images"
docker build -t placement-portal-api:local .
docker build -t placement-portal-frontend:local -f docker/frontend/Dockerfile .

log "Loading images into kind (no registry needed)"
kind load docker-image placement-portal-api:local placement-portal-frontend:local --name portal

log "Deploying"
kubectl config use-context kind-portal
bash scripts/create-secret.sh
kubectl apply -k k8s/overlays/kind
kubectl -n "$NAMESPACE" wait --for=condition=complete job/init-db --timeout=180s
kubectl -n "$NAMESPACE" rollout status deploy/api --timeout=180s
kubectl -n "$NAMESPACE" rollout status deploy/frontend --timeout=120s
log "Portal: http://localhost:8080"
