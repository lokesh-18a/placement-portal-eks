#!/usr/bin/env bash
# Installs kube-prometheus-stack into the "monitoring" namespace. Idempotent.
# Afterwards set monitoring.enabled=true in charts/placement-portal/values-eks.yaml and push:
# Argo CD then adds the app's ServiceMonitors, SLO/alert rules and Grafana dashboard.
source "$(dirname "$0")/common.sh"
need kubectl helm
cd "$(dirname "$0")/.."
ENV_FILE="${ENV_FILE:-.env}"
STACK_VERSION="${STACK_VERSION:-96.2.1}"

GRAFANA_PW="$(grep -E '^GRAFANA_ADMIN_PASSWORD=' "$ENV_FILE" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '\r')"
[[ -n "$GRAFANA_PW" ]] || { echo "error: set GRAFANA_ADMIN_PASSWORD in $ENV_FILE" >&2; exit 1; }

kubectl get namespace monitoring >/dev/null 2>&1 || kubectl create namespace monitoring
kubectl -n monitoring create secret generic grafana-admin \
  --from-literal=admin-user=admin --from-literal=admin-password="$GRAFANA_PW" \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null

helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null
helm repo update prometheus-community >/dev/null
log "Installing kube-prometheus-stack $STACK_VERSION"
helm upgrade --install kube-prometheus-stack prometheus-community/kube-prometheus-stack \
  -n monitoring --version "$STACK_VERSION" -f monitoring/kube-prometheus-stack.yaml --wait --timeout 10m

log "Done. Open the UIs with port-forwards (nothing is exposed publicly):"
echo "  Grafana:      kubectl -n monitoring port-forward svc/kube-prometheus-stack-grafana 3000:80        (user admin, GRAFANA_ADMIN_PASSWORD)"
echo "  Prometheus:   kubectl -n monitoring port-forward svc/kube-prometheus-stack-prometheus 9090"
echo "  Alertmanager: kubectl -n monitoring port-forward svc/kube-prometheus-stack-alertmanager 9093"
echo "  Alert emails: kubectl -n placement-portal port-forward svc/mailpit 8025"
