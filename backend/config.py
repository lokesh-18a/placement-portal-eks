import os
from urllib.parse import quote_plus
from dotenv import load_dotenv

# Tests set SKIP_DOTENV=1 so a developer's real .env can never change test behaviour.
if os.environ.get('SKIP_DOTENV') != '1':
    load_dotenv()

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
PROJECT_ROOT = os.path.dirname(BASE_DIR)


def _bool(name, default='false'):
    return os.environ.get(name, default).lower() in ('true', 'on', '1', 'yes')


def _database_url():
    """DATABASE_URL wins if set. Otherwise build a PostgreSQL URL from the POSTGRES_* settings
    (POSTGRES_HOST is set by docker compose / the Kubernetes ConfigMap), URL-encoding the
    credentials so passwords with @ : / etc. work. With neither, fall back to local SQLite."""
    if os.environ.get('DATABASE_URL'):
        return os.environ['DATABASE_URL']
    host = os.environ.get('POSTGRES_HOST')
    if host:
        user = quote_plus(os.environ.get('POSTGRES_USER', 'portal'))
        password = quote_plus(os.environ.get('POSTGRES_PASSWORD', ''))
        port = os.environ.get('POSTGRES_PORT', '5432')
        db = os.environ.get('POSTGRES_DB', 'portal')
        return f'postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}'
    return 'sqlite:///' + os.path.join(BASE_DIR, 'placement_portal.db')


class Config:
    # Every setting comes from the environment so the same image runs on a laptop,
    # in docker compose and in Kubernetes (ConfigMap + Secret).
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-only-change-me')

    # PostgreSQL in containers; SQLite stays as the zero-setup default for local runs.
    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # Drop dead connections (e.g. after a Postgres pod restart) instead of failing a request.
    SQLALCHEMY_ENGINE_OPTIONS = {'pool_pre_ping': True}

    # Mail
    MAIL_SERVER = os.environ.get('MAIL_SERVER', 'localhost')
    MAIL_PORT = int(os.environ.get('MAIL_PORT', '25'))
    MAIL_USE_TLS = _bool('MAIL_USE_TLS')
    MAIL_USERNAME = os.environ.get('MAIL_USERNAME')
    MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD')
    MAIL_DEFAULT_SENDER = os.environ.get('MAIL_DEFAULT_SENDER', 'noreply@placement-portal.local')

    # Redis: Celery broker, result backend and Flask-Caching
    REDIS_URL = os.environ.get('REDIS_URL', 'redis://localhost:6379/0')
    CELERY_BROKER_URL = REDIS_URL
    CELERY_RESULT_BACKEND = REDIS_URL
    CACHE_TYPE = os.environ.get("CACHE_TYPE", "RedisCache")  # SimpleCache in unit tests
    CACHE_REDIS_URL = REDIS_URL

    # Uploaded resumes, generated offer letters, CSV exports and reports.
    # In Kubernetes this is a shared volume mounted by the API and the worker.
    UPLOAD_DIR = os.environ.get('UPLOAD_DIR', os.path.join(PROJECT_ROOT, 'frontend', 'uploads'))

    # First admin account, created by `flask init-db`. No default password on purpose: without
    # ADMIN_PASSWORD no admin is created, so a fresh deployment never has guessable credentials.
    ADMIN_EMAIL = os.environ.get('ADMIN_EMAIL', 'admin@institute.com')
    ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD') or None
    # Admin sign-in only from these IPs/CIDRs (comma-separated); empty = no restriction.
    ADMIN_ALLOWED_IPS = os.environ.get('ADMIN_ALLOWED_IPS', '')
    # Reverse proxies in front of the API that append X-Forwarded-For (ALB or Nginx = 1).
    TRUSTED_PROXY_HOPS = int(os.environ.get('TRUSTED_PROXY_HOPS', '0'))

    # Local dev convenience: create tables on start-up. Off in containers, where a
    # one-off init job does it so several replicas don't race on CREATE TABLE.
    AUTO_INIT_DB = _bool('AUTO_INIT_DB', 'true')

    # Payload Compression (Flask-Compress)
    COMPRESS_MIMETYPES = ['text/html', 'text/css', 'application/json', 'application/javascript']
    COMPRESS_LEVEL = 6
    COMPRESS_MIN_SIZE = 500
