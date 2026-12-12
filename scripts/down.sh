#!/usr/bin/env bash
# Deletes everything that costs money: LoadBalancer Services first (their ELBs block VPC deletion),
# then the cluster, node group and VPC. ECR repos are kept unless DELETE_ECR=1.
source "$(dirname "$0")/common.sh"
need aws eksctl kubectl

if kubectl get ns "$NAMESPACE" >/dev/null 2>&1; then
  log "Deleting app namespace (releases load balancers and EBS volumes)"
  kubectl delete namespace "$NAMESPACE" --wait=true --timeout=300s || true
fi
kubectl delete ingress --all -A --wait=true --timeout=300s 2>/dev/null || true

log "Deleting EKS cluster $CLUSTER_NAME"
eksctl delete cluster --name "$CLUSTER_NAME" --region "$AWS_REGION" --wait

if [[ "${DELETE_ECR:-0}" == "1" ]]; then
  for repo in placement-portal-api placement-portal-frontend; do
    aws ecr delete-repository --repository-name "$repo" --region "$AWS_REGION" --force || true
  done
fi

log "Leftover check (should be empty)"
aws ec2 describe-volumes --region "$AWS_REGION" --filters Name=status,Values=available \
  --query 'Volumes[].VolumeId' --output text
aws elbv2 describe-load-balancers --region "$AWS_REGION" --query 'LoadBalancers[].LoadBalancerName' --output text
