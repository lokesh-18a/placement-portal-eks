#!/usr/bin/env bash
# Resume after scripts/pause.sh: bring the 3 nodes back and wait until the portal answers.
# Everything else (Argo CD, the app, monitoring, data) starts by itself once nodes exist.
source "$(dirname "$0")/common.sh"
need eksctl kubectl aws curl
cd "$(dirname "$0")/.."
NODES="${NODES:-3}"

log "Scaling node group ng-1 to $NODES (takes ~3-5 min)"
eksctl scale nodegroup --cluster "$CLUSTER_NAME" --name ng-1 --nodes "$NODES" --nodes-min 1 --nodes-max 3 --region "$AWS_REGION"

log "Waiting for $NODES Ready nodes"
for _ in $(seq 1 60); do
  ready=$(kubectl get nodes --no-headers 2>/dev/null | awk '$2=="Ready"' | wc -l)
  (( ready >= NODES )) && break
  sleep 10
done
kubectl get nodes -L topology.kubernetes.io/zone

# EBS volumes live in one AZ. Postgres and uploads can only start on a node in their volume's zone.
node_zones="$(kubectl get nodes -o jsonpath='{.items[*].metadata.labels.topology\.kubernetes\.io/zone}')"
for pv in $(kubectl get pv -o jsonpath='{.items[*].metadata.name}'); do
  zone="$(kubectl get pv "$pv" -o jsonpath='{.spec.nodeAffinity.required.nodeSelectorTerms[0].matchExpressions[0].values[0]}')"
  claim="$(kubectl get pv "$pv" -o jsonpath='{.spec.claimRef.name}')"
  [[ " $node_zones " == *" $zone "* ]] || echo "warning: no node in $zone yet, so $claim can't attach; scale to 3 nodes or wait" >&2
done

log "Waiting for the portal (Argo CD brings up every workload)"
kubectl -n "$NAMESPACE" rollout status deploy/api --timeout=600s
kubectl -n "$NAMESPACE" rollout status deploy/worker --timeout=300s
kubectl -n argocd get application placement-portal -o jsonpath='Argo CD: {.status.sync.status}/{.status.health.status}{"\n"}' || true

host="$(kubectl -n "$NAMESPACE" get ingress portal -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')"
bash scripts/healthcheck.sh "http://$host/readyz" 8

# Admin sign-in only works from ADMIN_ALLOWED_IPS: warn if this machine's IP changed.
if [[ -f .env ]]; then
  allowed="$(grep -E '^ADMIN_ALLOWED_IPS=' .env | cut -d= -f2- | tr -d '\r')"
  me="$(curl -s --max-time 10 https://checkip.amazonaws.com | tr -d '\r\n ')"
  if [[ -n "$allowed" && -n "$me" && "$allowed" != *"$me"* ]]; then
    echo "note: your IP is now $me but ADMIN_ALLOWED_IPS=$allowed. Update .env, then run scripts/create-secret.sh" >&2
  fi
fi
log "Portal: http://$host"
