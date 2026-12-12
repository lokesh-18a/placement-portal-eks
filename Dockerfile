# syntax=docker/dockerfile:1
# One image for the API, the Celery worker and Celery beat; only the command differs.

# ---- build stage: compile wheels so the runtime image needs no compiler ----
FROM python:3.12-slim AS builder
WORKDIR /build
COPY requirements.txt .
RUN pip wheel --no-cache-dir --wheel-dir /wheels -r requirements.txt

# ---- runtime stage ----
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UPLOAD_DIR=/data/uploads \
    AUTO_INIT_DB=false
# Base images lag Debian security fixes; apply them at build time (Trivy gate in CI).
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --home-dir /app --shell /usr/sbin/nologin app
WORKDIR /app
COPY --from=builder /wheels /wheels
RUN pip install --no-cache-dir /wheels/* && rm -rf /wheels
COPY --chown=app:app . .
RUN mkdir -p /data/uploads && chown -R app:app /data
USER 10001
EXPOSE 8000
# Worker: celery -A celery_worker.celery worker --loglevel=info
# Beat:   celery -A celery_worker.celery beat --loglevel=info --schedule /tmp/celerybeat-schedule
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "--threads", "4", \
     "--timeout", "60", "--graceful-timeout", "20", "--access-logfile", "-", "app:app"]
