import os
import click
import redis
from werkzeug.security import generate_password_hash
from flask import Flask, jsonify, request, send_from_directory
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from backend.config import Config
from backend.models import User
from backend.models.database import db
from backend.extensions import mail, cache
from backend.celery_app import celery_init_app
from flask_compress import Compress
from werkzeug.middleware.proxy_fix import ProxyFix


INIT_DB_LOCK_ID = 727001  # any constant; identifies this app's schema-init lock in Postgres


def init_db(app):
    """Create tables and the first admin. Safe to run more than once, and concurrently.

    Every API pod runs this as an init container. On PostgreSQL a session-level advisory lock
    serialises them, so two replicas starting together can't both try CREATE TABLE or both
    insert an admin. SQLite has no such lock, so the admin insert also tolerates losing a race.
    """
    with app.app_context():
        is_postgres = db.engine.dialect.name == 'postgresql'
        with db.engine.connect() as lock_conn:
            if is_postgres:
                lock_conn.execute(text('SELECT pg_advisory_lock(:id)'), {'id': INIT_DB_LOCK_ID})
            try:
                db.create_all()
                if not User.query.filter_by(role='ADMIN').first():
                    if not app.config['ADMIN_PASSWORD']:
                        app.logger.warning('ADMIN_PASSWORD is not set: no admin account created')
                        return
                    admin = User()
                    admin.email = app.config['ADMIN_EMAIL']
                    admin.password_hash = generate_password_hash(app.config['ADMIN_PASSWORD'])
                    admin.role = 'ADMIN'
                    db.session.add(admin)
                    try:
                        db.session.commit()
                    except IntegrityError:
                        # Another process (e.g. a second gunicorn worker with AUTO_INIT_DB on SQLite,
                        # where there is no advisory lock) created it first. That's the outcome we want.
                        db.session.rollback()
            finally:
                if is_postgres:
                    lock_conn.execute(text('SELECT pg_advisory_unlock(:id)'), {'id': INIT_DB_LOCK_ID})


def create_app():
    app = Flask(__name__, static_folder='frontend', static_url_path='')
    app.config.from_object(Config)

    # Configure Celery dict mapping from config
    app.config.from_mapping(
        CELERY=dict(
            broker_url=app.config.get('CELERY_BROKER_URL'),
            result_backend=app.config.get('CELERY_RESULT_BACKEND'),
            task_ignore_result=False,
        ),
    )

    # Behind the ALB (or Nginx locally) the client address arrives in X-Forwarded-For.
    hops = app.config['TRUSTED_PROXY_HOPS']
    if hops:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=hops, x_proto=hops)

    # Prometheus metrics: only under gunicorn, whose config sets PROMETHEUS_MULTIPROC_DIR and serves
    # /metrics on a separate port (9100) that the public Ingress never routes to.
    if os.environ.get('PROMETHEUS_MULTIPROC_DIR'):
        from prometheus_flask_exporter.multiprocess import GunicornPrometheusMetrics
        GunicornPrometheusMetrics(app, group_by='url_rule', excluded_paths=['/healthz', '/readyz', '/uploads'])

    db.init_app(app)
    mail.init_app(app)
    cache.init_app(app)
    Compress(app)
    celery_init_app(app)

    @app.route('/')
    def index():
        return app.send_static_file('index.html')

    @app.route('/uploads/<path:filename>')
    def uploads(filename):
        return send_from_directory(app.config['UPLOAD_DIR'], filename)

    # Liveness: the process is up and can answer HTTP. No dependency checks here,
    # otherwise a Postgres blip would make Kubernetes restart every API pod.
    @app.route('/healthz')
    def healthz():
        return jsonify(status='ok'), 200

    # Readiness: only take traffic when the database and Redis are reachable.
    @app.route('/readyz')
    def readyz():
        checks = {}
        try:
            db.session.execute(text('SELECT 1'))
            checks['database'] = 'ok'
        except Exception as e:
            db.session.rollback()
            checks['database'] = f'error: {e.__class__.__name__}'
        try:
            redis.Redis.from_url(app.config['REDIS_URL'], socket_connect_timeout=2).ping()
            checks['redis'] = 'ok'
        except Exception as e:
            checks['redis'] = f'error: {e.__class__.__name__}'
        # Uploads volume must be mounted and writable (resumes, offer letters, exports).
        # Always read the path from config: a hard-coded path drifts from the real mount.
        upload_dir = app.config['UPLOAD_DIR']
        checks['uploads'] = 'ok' if os.path.isdir(upload_dir) and os.access(upload_dir, os.W_OK) \
            else 'error: not writable'
        ok = all(v == 'ok' for v in checks.values())
        return jsonify(status='ok' if ok else 'unavailable', checks=checks), (200 if ok else 503)

    from backend.routes import auth_bp, admin_bp, company_bp, student_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(company_bp)
    app.register_blueprint(student_bp)

    @app.after_request
    def add_cache_control(response):
        if request.path.startswith(('/auth', '/admin', '/company', '/student')):
            response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
            response.headers['Pragma'] = 'no-cache'
            response.headers['Expires'] = '0'
        return response

    @app.cli.command('init-db')
    def init_db_command():
        """Create tables and the admin user (run once per environment)."""
        init_db(app)
        click.echo('Database initialised.')

    @app.cli.command('set-admin-password')
    def set_admin_password_command():
        """Apply ADMIN_EMAIL / ADMIN_PASSWORD from the environment to the existing admin.

        init-db only creates the admin when none exists, so changing the password in .env
        has no effect on its own; scripts/create-secret.sh runs this after updating the secret.
        """
        if not app.config['ADMIN_PASSWORD']:
            raise click.ClickException('ADMIN_PASSWORD is not set')
        init_db(app)  # makes sure tables and an admin exist
        admin = User.query.filter_by(role='ADMIN').order_by(User.id).first()
        admin.email = app.config['ADMIN_EMAIL']
        admin.password_hash = generate_password_hash(app.config['ADMIN_PASSWORD'])
        db.session.commit()
        click.echo(f'Admin credentials updated for {admin.email}.')

    @app.cli.command('purge-test-data')
    def purge_test_data_command():
        """Delete accounts created by scripts/smoke_test.py, and their files."""
        from backend.demo import purge_test_data
        click.echo(f'Removed smoke-test data: {purge_test_data()}')

    @app.cli.command('seed-demo-data')
    def seed_demo_data_command():
        """Create the neatly named demo dataset (idempotent)."""
        from backend.demo import seed_demo_data
        click.echo(f'Demo data created: {seed_demo_data()}')

    if app.config['AUTO_INIT_DB']:
        init_db(app)

    return app


app = create_app()

if __name__ == '__main__':
    app.run(port=5000, host='0.0.0.0', debug=True)
