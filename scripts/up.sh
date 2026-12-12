#!/usr/bin/env bash
# Creates the EKS cluster (~15-20 min). Costs money from here on: run scripts/down.sh when done.
source "$(dirname "$0")/common.sh"
need aws eksctl kubectl
cd "$(dirname "$0")/.."

aws sts get-caller-identity >/dev/null || { echo "AWS credentials not configured" >&2; exit 1; }

if eksctl get cluster --name "$CLUSTER_NAME" --region "$AWS_REGION" >/dev/null 2>&1; then
  log "Cluster $CLUSTER_NAME already exists"
else
  log "Creating EKS cluster $CLUSTER_NAME in $AWS_REGION"
  sed -e "s/CLUSTER_NAME/$CLUSTER_NAME/" -e "s/AWS_REGION/$AWS_REGION/" infra/eks-cluster.yaml > /tmp/eks-cluster.rendered.yaml
  eksctl create cluster -f /tmp/eks-cluster.rendered.yaml
fi

aws eks update-kubeconfig --name "$CLUSTER_NAME" --region "$AWS_REGION"
kubectl get nodes -o wide

log "Cluster storage: gp3 StorageClass (default)"
kubectl apply -f infra/storageclass-gp3.yaml
