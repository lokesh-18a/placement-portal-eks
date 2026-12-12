{{- define "portal.labels" -}}
app.kubernetes.io/part-of: placement-portal
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
{{- end }}

{{- define "portal.apiImage" -}}
{{ .Values.image.api.repository }}:{{ .Values.image.api.tag }}
{{- end }}

{{- define "portal.env" -}}
envFrom:
  - configMapRef: { name: portal-config }
  - secretRef: { name: {{ .Values.existingSecret }} }
{{- end }}

{{/* Pods that mount the uploads volume share this label; with RWO volumes they must share a node. */}}
{{- define "portal.uploadsAffinity" -}}
{{- if .Values.uploads.colocate }}
affinity:
  podAffinity:
    requiredDuringSchedulingIgnoredDuringExecution:
      - topologyKey: kubernetes.io/hostname
        labelSelector:
          matchLabels: { portal.io/uploads: "true" }
{{- end }}
{{- end }}

{{- define "portal.uploadsVolume" -}}
- name: uploads
  persistentVolumeClaim: { claimName: uploads }
{{- end }}

{{- define "portal.waitFor" -}}
# -U is required: the pod runs as UID 10001, which has no /etc/passwd entry in the postgres image,
# so libpq can't pick a default user and pg_isready exits 3 ("no attempt") without connecting.
- name: wait-for-postgres
  image: {{ .Values.postgres.image }}
  command: ["sh", "-c", "until pg_isready -h postgres -p 5432 -U \"$POSTGRES_USER\"; do echo waiting for postgres; sleep 2; done"]
  envFrom:
    - configMapRef: { name: portal-config }
# Checks the URL the app will really use, not a hard-coded host.
- name: wait-for-redis
  image: {{ .Values.redis.image }}
  command: ["sh", "-c", "until redis-cli -u \"$REDIS_URL\" ping | grep -q PONG; do echo waiting for $REDIS_URL; sleep 2; done"]
  envFrom:
    - configMapRef: { name: portal-config }
{{- end }}
