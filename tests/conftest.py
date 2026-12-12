import os
import sys
import pytest

# Before anything imports backend.config: never load the developer's .env during tests.
os.environ['SKIP_DOTENV'] = '1'

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('DATABASE_URL', f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv('UPLOAD_DIR', str(tmp_path / 'uploads'))
    # Nothing listens here, so Redis checks fail fast.
    monkeypatch.setenv('REDIS_URL', 'redis://127.0.0.1:1/0')
    monkeypatch.setenv('AUTO_INIT_DB', 'true')
    monkeypatch.setenv('CACHE_TYPE', 'SimpleCache')  # in-process; /readyz still checks real Redis
    # Pin values that a developer's .env (loaded by python-dotenv) would otherwise override.
    monkeypatch.setenv('ADMIN_EMAIL', 'admin@institute.com')
    monkeypatch.setenv('ADMIN_PASSWORD', 'admin')
    import importlib
    import backend.config
    importlib.reload(backend.config)
    import app as app_module
    importlib.reload(app_module)
    flask_app = app_module.create_app()
    flask_app.config['TESTING'] = True
    with flask_app.test_client() as c:
        yield c
