#!/usr/bin/env bash
# Pause the EKS deployment: scale the node group to 0. Every pod stops, but the cluster, Argo CD,
# the monitoring stack, the Helm release and the database/uploads EBS volumes are all kept.
# Resume with scripts/resume.sh. Still billed while paused: the EKS control plane, the ALB and the
# small EBS volumes (about $3/day). To stop all charges, use scripts/down.sh instead (deletes everything).
source "$(dirname "$0")/common.sh"
need eksctl kubectl aws

log "Scaling node group ng-1 to 0"
eksctl scale nodegroup --cluster "$CLUSTER_NAME" --name ng-1 --nodes 0 --nodes-min 0 --region "$AWS_REGION"

# EKS drains nodes and honours PodDisruptionBudgets. CoreDNS, the EBS CSI controller and
# metrics-server each have a PDB that forbids evicting their last copy, so the last node would wait
# out a lifecycle timeout. Deleting those pods directly is safe: their Deployments recreate them on resume.
sleep 60
for node in $(kubectl get nodes -o jsonpath='{.items[*].metadata.name}' 2>/dev/null); do
  kubectl get pods -A --field-selector "spec.nodeName=$node" \
    -o jsonpath='{range .items[?(@.metadata.ownerReferences[0].kind!="DaemonSet")]}{.metadata.namespace} {.metadata.name}{"\n"}{end}' |
  while read -r ns pod; do
    [[ -n "$pod" ]] && kubectl -n "$ns" delete pod "$pod" --wait=false
  done
done

log "Waiting for the EC2 instances to terminate"
for _ in $(seq 1 40); do
  running="$(aws ec2 describe-instances --region "$AWS_REGION" \
    --filters "Name=tag:eks:cluster-name,Values=$CLUSTER_NAME" "Name=instance-state-name,Values=pending,running,stopping,shutting-down" \
    --query 'Reservations[].Instances[].InstanceId' --output text)"
  [[ -z "$running" ]] && break
  sleep 15
done
[[ -z "$running" ]] && log "Paused: no nodes running." || echo "warning: still running: $running" >&2

# Local kind cluster too, if it exists (docker start portal-control-plane brings it back).
if command -v docker >/dev/null 2>&1 && docker ps -q --filter name=portal-control-plane | grep -q .; then
  docker stop portal-control-plane >/dev/null && log "Stopped the local kind cluster"
fi
