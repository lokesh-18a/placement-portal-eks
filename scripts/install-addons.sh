#!/usr/bin/env bash
# Cluster add-ons for stages 2-3: AWS Load Balancer Controller (ALB Ingress) and Argo CD.
# Idempotent: safe to re-run.
source "$(dirname "$0")/common.sh"
need aws eksctl kubectl helm curl
cd "$(dirname "$0")/.."

ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
VPC_ID="$(aws eks describe-cluster --name "$CLUSTER_NAME" --region "$AWS_REGION" \
  --query cluster.resourcesVpcConfig.vpcId --output text)"

helm repo add eks https://aws.github.io/eks-charts >/dev/null
helm repo add argo https://argoproj.github.io/argo-helm >/dev/null
helm repo update >/dev/null

# ---------- AWS Load Balancer Controller ----------
log "AWS Load Balancer Controller"
LBC_VERSION="$(helm show chart eks/aws-load-balancer-controller | awk '/^appVersion:/ {print $2}')"
POLICY_NAME="AWSLoadBalancerControllerIAMPolicy-${LBC_VERSION}"
POLICY_ARN="arn:aws:iam::${ACCOUNT_ID}:policy/${POLICY_NAME}"
if ! aws iam get-policy --policy-arn "$POLICY_ARN" >/dev/null 2>&1; then
  # The policy is published per controller release; take the one matching the chart's appVersion.
  POLICY_FILE="$(mktemp)"
  curl -fsSL -o "$POLICY_FILE" \
    "https://raw.githubusercontent.com/kubernetes-sigs/aws-load-balancer-controller/${LBC_VERSION}/docs/install/iam_policy.json"
  # On Git Bash, aws.exe is a Windows program and won't translate /tmp inside a file:// URI.
  command -v cygpath >/dev/null && POLICY_FILE="$(cygpath -m "$POLICY_FILE")"
  aws iam create-policy --policy-name "$POLICY_NAME" --policy-document "file://$POLICY_FILE" >/dev/null
fi

# IRSA: a Kubernetes ServiceAccount bound to an IAM role through the cluster's OIDC provider.
eksctl create iamserviceaccount --cluster "$CLUSTER_NAME" --region "$AWS_REGION" \
  --namespace kube-system --name aws-load-balancer-controller \
  --role-name "${CLUSTER_NAME}-lbc" --attach-policy-arn "$POLICY_ARN" \
  --override-existing-serviceaccounts --approve

helm upgrade --install aws-load-balancer-controller eks/aws-load-balancer-controller -n kube-system \
  --set clusterName="$CLUSTER_NAME" --set region="$AWS_REGION" --set vpcId="$VPC_ID" \
  --set serviceAccount.create=false --set serviceAccount.name=aws-load-balancer-controller \
  --set replicaCount=1 --wait

# ---------- Argo CD ----------
log "Argo CD"
helm upgrade --install argocd argo/argo-cd -n argocd --create-namespace \
  --set configs.params."server\.insecure"=true \
  --set dex.enabled=false --set notifications.enabled=false \
  --set applicationSet.replicas=0 \
  --wait

log "Done. Argo CD admin password:"
echo "kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d"
