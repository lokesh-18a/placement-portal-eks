import os
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
PROJECT_ROOT = os.path.dirname(BASE_DIR)


def _bool(name, default='false'):
    return os.environ.get(name, default).lower() in ('true', 'on', '1', 'yes')


class Config:
    # Every setting comes from the environment so the same image runs on a laptop,
    # in docker compose and in Kubernetes (ConfigMap + Secret).
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-only-change-me')

    # PostgreSQL in containers; SQLite stays as the zero-setup default for local runs.
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        'DATABASE_URL', 'sqlite:///' + os.path.join(BASE_DIR, 'placement_portal.db'))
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

    # First admin account, created by `flask init-db`
    ADMIN_EMAIL = os.environ.get('ADMIN_EMAIL', 'admin@institute.com')
    ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'admin')

    # Local dev convenience: create tables on start-up. Off in containers, where a
    # one-off init job does it so several replicas don't race on CREATE TABLE.
    AUTO_INIT_DB = _bool('AUTO_INIT_DB', 'true')

    # Payload Compression (Flask-Compress)
    COMPRESS_MIMETYPES = ['text/html', 'text/css', 'application/json', 'application/javascript']
    COMPRESS_LEVEL = 6
    COMPRESS_MIN_SIZE = 500
