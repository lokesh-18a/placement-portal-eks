import importlib

import pytest


def _make_client(monkeypatch, tmp_path, **env):
    base = {
        'DATABASE_URL': f"sqlite:///{tmp_path / 'test.db'}",
        'UPLOAD_DIR': str(tmp_path / 'uploads'),
        'REDIS_URL': 'redis://127.0.0.1:1/0',
        'CACHE_TYPE': 'SimpleCache',
        'AUTO_INIT_DB': 'true',
        'ADMIN_EMAIL': 'admin@institute.com',
        'ADMIN_PASSWORD': 'test-only-password',
        'ADMIN_ALLOWED_IPS': '',
        'TRUSTED_PROXY_HOPS': '0',
    }
    base.update(env)
    for k, v in base.items():
        if v is None:
            monkeypatch.delenv(k, raising=False)
        else:
            monkeypatch.setenv(k, v)
    import backend.config
    importlib.reload(backend.config)
    import app as app_module
    importlib.reload(app_module)
    flask_app = app_module.create_app()
    flask_app.config['TESTING'] = True
    return flask_app.test_client()


ADMIN = {'email': 'admin@institute.com', 'password': 'test-only-password'}


def test_admin_login_allowed_from_listed_ip(monkeypatch, tmp_path):
    c = _make_client(monkeypatch, tmp_path, ADMIN_ALLOWED_IPS='203.0.113.7/32', TRUSTED_PROXY_HOPS='1')
    r = c.post('/auth/login', json=ADMIN, headers={'X-Forwarded-For': '203.0.113.7'})
    assert r.status_code == 200, r.get_json()
    assert c.get('/admin/stats', headers={'X-Forwarded-For': '203.0.113.7'}).status_code == 200


def test_admin_login_refused_from_other_ip(monkeypatch, tmp_path):
    c = _make_client(monkeypatch, tmp_path, ADMIN_ALLOWED_IPS='203.0.113.7/32', TRUSTED_PROXY_HOPS='1')
    r = c.post('/auth/login', json=ADMIN, headers={'X-Forwarded-For': '198.51.100.9'})
    assert r.status_code == 403


def test_forged_forwarded_for_is_ignored(monkeypatch, tmp_path):
    # The client claims the allowed IP; the proxy appends the real one. Only the last hop counts.
    c = _make_client(monkeypatch, tmp_path, ADMIN_ALLOWED_IPS='203.0.113.7/32', TRUSTED_PROXY_HOPS='1')
    r = c.post('/auth/login', json=ADMIN, headers={'X-Forwarded-For': '203.0.113.7, 198.51.100.9'})
    assert r.status_code == 403


def test_admin_session_from_allowed_ip_cannot_be_used_elsewhere(monkeypatch, tmp_path):
    c = _make_client(monkeypatch, tmp_path, ADMIN_ALLOWED_IPS='203.0.113.7/32', TRUSTED_PROXY_HOPS='1')
    assert c.post('/auth/login', json=ADMIN, headers={'X-Forwarded-For': '203.0.113.7'}).status_code == 200
    assert c.get('/admin/stats', headers={'X-Forwarded-For': '198.51.100.9'}).status_code == 403


def test_no_admin_created_without_password(monkeypatch, tmp_path):
    # empty, not unset: python-dotenv would otherwise fill it in from a developer's .env
    c = _make_client(monkeypatch, tmp_path, ADMIN_PASSWORD='')
    from backend.models import User
    with c.application.app_context():
        assert User.query.filter_by(role='ADMIN').count() == 0
    # and the old default credentials do not work
    assert c.post('/auth/login', json={'email': 'admin@institute.com', 'password': 'admin'}).status_code == 401


def test_seed_is_idempotent_and_purge_only_removes_smoke_data(monkeypatch, tmp_path):
    c = _make_client(monkeypatch, tmp_path)
    app = c.application
    from backend.demo import purge_test_data, seed_demo_data
    from backend.models import Company, Placement, Student, User, db
    with app.app_context():
        first = seed_demo_data()
        assert first == {'companies': 4, 'students': 8, 'applications': 9}
        assert seed_demo_data() == {'companies': 0, 'students': 0, 'applications': 0}
        assert Placement.query.count() == 3
        # a smoke-test style account
        u = User(email='student-abc123@example.com', password_hash='x', role='STUDENT')
        db.session.add(u)
        db.session.add(Student(user=u, full_name='Smoke Student abc123', branch='CSE', cgpa=8, grad_year=2027,
                               phone='9000000001', skills='py', github_url='https://github.com/s',
                               linkedin_url='https://www.linkedin.com/in/s', resume_path='x'))
        db.session.commit()
        summary = purge_test_data()
        assert summary['users'] == 1
        assert Student.query.filter(Student.full_name.like('Smoke%')).count() == 0
        assert Company.query.count() == 4 and Student.query.count() == 8
        assert User.query.filter_by(role='ADMIN').count() == 1


@pytest.mark.parametrize('name', ['Northwind Payments', 'Asterix Cloud Systems', 'Lumen Analytics', 'Kestrel Logistics'])
def test_demo_names_have_no_random_suffixes(name):
    from backend.demo import COMPANIES
    assert name in [c['name'] for c in COMPANIES]
