#!/usr/bin/env bash
# Builds both images, pushes them to ECR tagged with the git SHA, and points the eks overlay at them.
source "$(dirname "$0")/common.sh"
need aws docker git kubectl
cd "$(dirname "$0")/.."

ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
REGISTRY="$ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com"
TAG="${TAG:-$(git rev-parse --short HEAD)}"

for repo in placement-portal-api placement-portal-frontend; do
  aws ecr describe-repositories --repository-names "$repo" --region "$AWS_REGION" >/dev/null 2>&1 \
    || aws ecr create-repository --repository-name "$repo" --region "$AWS_REGION" \
         --image-scanning-configuration scanOnPush=true >/dev/null
done

aws ecr get-login-password --region "$AWS_REGION" | docker login --username AWS --password-stdin "$REGISTRY"

docker build -t "$REGISTRY/placement-portal-api:$TAG" .
docker build -t "$REGISTRY/placement-portal-frontend:$TAG" -f docker/frontend/Dockerfile .
docker push "$REGISTRY/placement-portal-api:$TAG"
docker push "$REGISTRY/placement-portal-frontend:$TAG"

(cd k8s/overlays/eks && kubectl kustomize . >/dev/null \
  && sed -i -E "s#newName: [^ ]*/placement-portal-api#newName: $REGISTRY/placement-portal-api#; \
               s#newName: [^ ]*/placement-portal-frontend#newName: $REGISTRY/placement-portal-frontend#; \
               s#newTag: [^ ]*#newTag: \"$TAG\"#g" kustomization.yaml)
log "Pushed tag $TAG to $REGISTRY"
