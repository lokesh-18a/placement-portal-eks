# Placement Portal on AWS EKS

A Flask + Vue placement portal (students, companies, admins) with Celery workers, Redis and
PostgreSQL, deployed on **Amazon EKS** with a custom **Helm** chart, an **ALB Ingress**, a
**GitHub Actions** pipeline (tests, Trivy scan, ECR push) and **Argo CD** GitOps.

The app itself comes from my [placement-portal](https://github.com/24f1001129/placement-portal)
course project. This repo is about running it in production-like conditions: containers, Kubernetes,
CI/CD and the problems that came up along the way.

## Results

| What | Outcome |
| --- | --- |
| End-to-end smoke test (26 checks) | Passes on compose, kind, EKS LoadBalancer and EKS ALB Ingress |
| GitOps release | Push → CI → ECR → tag commit → Argo CD → running pods in ~3.5 min, no `kubectl` |
| Rollback rehearsal | Bad readiness check shipped on purpose: rollout stalled, **0 user impact** (smoke test 26/26 during it), `git revert` → healthy in **2 min** |
| Deliberate outage drill | Wrong Redis hostname found via logs → env → CoreDNS lookups; fixed in 2 min, then hardened so the same mistake now stalls instead of shipping |
| Postgres pod deleted | Back in 7 s on the same EBS gp3 volume, data identical, API pods only went unready (0 restarts) |
| HPA under CPU load | 2 → 5 replicas in 30 s. Probe timeouts tuned after the first test: errors **227 → 0**, liveness kills **1 → 0**, p95 steadied at ~3 s |
| Image scanning | Trivy gate on fixable HIGH/CRITICAL; both images at 0 after moving Nginx to mainline + OS upgrades at build |
| Real bugs found in the original app | Duplicate empty `portfolio_url` broke every second registration; 37 `except` blocks swallowed errors without logging; concurrent `create_all()` crashed 3 of 6 pods |

## Architecture

```mermaid
flowchart LR
  push["Merge to main"] --> gha["GitHub Actions<br/>ruff, pytest, build, Trivy"]
  gha -->|"push image (OIDC role)"| ecr["Amazon ECR<br/>tag = commit SHA"]
  gha -->|commit new tag| git["values-eks.yaml in Git"]
  git -->|watched by| argo
  users["Browser"] --> alb
  subgraph eks["Amazon EKS (Helm chart)"]
    argo["Argo CD"]
    alb["ALB Ingress"] -->|"/auth /admin /company /student /uploads"| api["Flask API (gunicorn)<br/>probes, HPA"]
    alb -->|"/"| fe["Nginx + Vue"]
    api --> pg["PostgreSQL<br/>StatefulSet"]
    api -->|enqueue| redis["Redis"]
    redis --> worker["Celery worker"]
    beat["Celery beat"] --> redis
    worker --> pg
    api & worker --> up["uploads PVC"]
    pg --> ebs["EBS gp3 (CSI)"]
  end
```

GitHub Actions never talks to the cluster: it pushes images and commits the new tag; Argo CD pulls.

## What's here

| Path | What |
| --- | --- |
| `Dockerfile` | API/worker/beat image: multi-stage, non-root (UID 10001), OS patches at build time |
| `docker/frontend/` | Nginx (unprivileged, mainline) serving the Vue app and proxying API paths |
| `docker-compose.yml` | Full local stack incl. Mailpit (catches outgoing email) |
| `k8s/` | Stage 1 plain manifests (kustomize base + kind/EKS overlays) |
| `charts/placement-portal/` | Helm chart; `values-kind.yaml`, `values-eks.yaml` |
| `infra/` | eksctl cluster config, gp3 StorageClass, GitHub OIDC role (CloudFormation) |
| `deploy/argocd/` | Argo CD Application |
| `.github/workflows/` | `ci.yml` (PRs), `deploy.yml` (main → ECR → Git tag bump) |
| `monitoring/` | kube-prometheus-stack values (Prometheus, Alertmanager → Mailpit, Grafana) |
| `scripts/` | `up.sh`, `down.sh`, `push-ecr.sh`, `install-addons.sh`, `install-monitoring.sh`, `pause.sh`, `resume.sh`, `init-env.sh`, `create-secret.sh`, `kind-up.sh`, `smoke_test.py`, `load_test.py`, `healthcheck.sh` |

## Design decisions (short version)

- **Liveness vs readiness:** `/healthz` checks nothing but the process; `/readyz` checks Postgres
  and Redis. A database blip takes pods out of rotation instead of restarting all of them.
- **Schema init:** every API pod runs `flask init-db` as an init container, serialised with a
  Postgres advisory lock (a real race I reproduced: 3 of 6 concurrent runs failed without it).
- **Celery worker health:** an exec probe pings the worker over the broker, because "Running" ≠
  "consuming" (I hit exactly that on the first kind deploy).
- **Beat:** exactly one replica, `Recreate` strategy, so scheduled emails are never sent twice.
- **Uploads:** one `UPLOAD_DIR` volume shared by API and worker. On EBS (ReadWriteOnce) they're
  co-located by pod affinity. The load test showed the cost: all API replicas share one node, so
  scaling out adds pods but not CPU. Moving files to S3 (or EFS) is the first production change.
- **Probes sized for load:** readiness 3 s timeout, liveness 5 s × 6. With 1 s defaults, the probes
  pulled healthy-but-busy pods out of rotation and restarted one mid-load test.
- **Supply chain:** images tagged by commit SHA, scanned with Trivy (fixable HIGH/CRITICAL blocks the
  release), pushed through a GitHub OIDC role restricted to `main` of this repo, with no stored AWS keys.
- **Cost:** 2 × t3.medium, no NAT gateway, gp3 volumes, everything torn down by `scripts/down.sh`.

## Configuration

All secrets and per-environment settings live in one git-ignored `.env` file
(template: [.env.example](.env.example)). The same file drives local compose and the Kubernetes
Secret, so there is one source of truth and nothing secret is ever committed.

```bash
bash scripts/init-env.sh     # creates .env with a random SECRET_KEY and POSTGRES_PASSWORD
# then edit .env: set ADMIN_PASSWORD, and real SMTP settings if you want real email
```

`scripts/create-secret.sh` turns `.env` into the `portal-secret` Secret. It is safe to re-run after
any change: it rotates the live Postgres password (`ALTER USER`) when `POSTGRES_PASSWORD` changes,
restarts the pods that read the Secret, and applies `ADMIN_EMAIL`/`ADMIN_PASSWORD` to the existing
admin (`flask set-admin-password`).

**Admin access:** there is no default admin password in the code; without `ADMIN_PASSWORD` no admin
account is created. `ADMIN_ALLOWED_IPS` limits admin sign-in *and* every admin endpoint to listed
IPs/CIDRs. The client IP is taken from `X-Forwarded-For` after exactly `TRUSTED_PROXY_HOPS` proxies
(1: the ALB appends the real address), so a forged header is ignored.

## Demo data

```bash
kubectl -n placement-portal exec deploy/api -c api -- flask --app app seed-demo-data    # idempotent
kubectl -n placement-portal exec deploy/api -c api -- flask --app app purge-test-data   # after smoke tests
```

The seed creates four fictional companies, their drives and eight students with applications at every
stage (applied, shortlisted, interview, placed with an offer-letter PDF, rejected). Demo accounts get
random, unstored passwords, so the admin is the only account anyone can sign in with.

## Monitoring

| Signal | Source | Alert |
| --- | --- | --- |
| Request rate, 5xx ratio, latency by route | `prometheus-flask-exporter` on a separate port (9100, never routed by the Ingress) | Error-budget burn: fast (14.4× over 1h and 5m) and slow (6× over 6h and 30m) for a 99% SLO; p95 > 2.5 s |
| Celery backlog | `redis_exporter` sidecar: length of the `celery` list | > 20 queued tasks for 5 min |
| Worker / API availability, restarts | kube-state-metrics, `up` | No worker for 3 min; no API target for 3 min; > 2 restarts in 15 min |
| CPU and memory per pod, nodes | cAdvisor, node-exporter | kube-prometheus-stack defaults |

Alerts go from Alertmanager to the in-cluster Mailpit inbox. The Grafana dashboard (`Placement Portal`)
is shipped in the Helm chart, so Argo CD deploys it with the app.

## Run it

**Local (compose):**
```bash
docker compose up -d --build
python scripts/smoke_test.py --url http://localhost:8080   # admin login read from .env
# Mail inbox (Mailpit): http://localhost:8025
```

**Local Kubernetes (kind):** `bash scripts/kind-up.sh` → http://localhost:8080

**EKS:**
```bash
bash scripts/up.sh                 # cluster, ~20 min
bash scripts/install-addons.sh     # ALB controller + Argo CD
bash scripts/create-secret.sh      # .env -> portal-secret
kubectl apply -f deploy/argocd/application.yaml
```

**Monitoring:**
```bash
bash scripts/install-monitoring.sh   # kube-prometheus-stack in the "monitoring" namespace
# then set monitoring.enabled: true in charts/placement-portal/values-eks.yaml and push
kubectl -n monitoring port-forward svc/kube-prometheus-stack-grafana 3000:80   # dashboard "Placement Portal"
```

**Health check from anywhere:** `bash scripts/healthcheck.sh http://<alb>/readyz` (retries with back-off,
exit code 1 if it never turns healthy).

**Pause and resume (keeps everything):** `bash scripts/pause.sh` scales the nodes to 0 (only the
control plane, ALB and small volumes keep billing); `bash scripts/resume.sh` brings 3 nodes back and
waits until the portal answers. Argo CD restores every workload on its own.

**Teardown (stops all charges):** `bash scripts/down.sh`

**Tests:** `pip install -r requirements.txt && pytest -q && ruff check .`

## What I'd change for production

1. Uploads to S3 (presigned URLs), so API pods can spread across nodes and AZs; then add a cluster autoscaler.
2. Managed Postgres (RDS Multi-AZ) and ElastiCache instead of single in-cluster pods.
3. HTTPS: ACM certificate on the ALB, HTTP → HTTPS redirect.
4. Private subnets + NAT for nodes; Argo CD webhook instead of 3-minute polling.
5. Real alert routing (PagerDuty or Slack) instead of a Mailpit inbox; Prometheus on a persistent volume.

## Smoke test

`scripts/smoke_test.py` walks the full flow through the public URL in 26 checks: company registers →
admin approves → drive → student registers with a resume → applies → shortlisted → interview →
offer-letter PDF → Celery CSV export → files downloaded through the shared volume.

It creates uniquely named test accounts, so run `flask --app app purge-test-data` (see Demo data) afterwards to keep the portal tidy.
