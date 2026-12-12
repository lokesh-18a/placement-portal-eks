import os


def test_healthz_is_always_ok(client):
    r = client.get('/healthz')
    assert r.status_code == 200
    assert r.get_json() == {'status': 'ok'}


def test_readyz_reports_redis_down(client):
    r = client.get('/readyz')
    body = r.get_json()
    assert r.status_code == 503
    assert body['checks']['database'] == 'ok'
    assert body['checks']['redis'].startswith('error')


def test_index_served(client):
    r = client.get('/')
    assert r.status_code == 200
    assert b'<div id="app">' in r.data


def test_uploads_served_from_upload_dir(client):
    upload_dir = client.application.config['UPLOAD_DIR']
    os.makedirs(os.path.join(upload_dir, 'offers'), exist_ok=True)
    with open(os.path.join(upload_dir, 'offers', 'x.txt'), 'w') as f:
        f.write('hello')
    r = client.get('/uploads/offers/x.txt')
    assert r.status_code == 200
    assert r.data == b'hello'


def test_admin_seeded_and_login_works(client):
    r = client.post('/auth/login', json={'email': 'admin@institute.com', 'password': 'admin'})
    assert r.status_code == 200, r.get_json()


def _register_student(client, n):
    from io import BytesIO
    return client.post('/auth/register/student', content_type='multipart/form-data', data={
        'email': f's{n}@example.com', 'password': 'x', 'full_name': f'S {n}', 'branch': 'CSE',
        'cgpa': '8', 'grad_year': '2027', 'phone': f'90000000{n:02d}', 'skills': 'py',
        'github_url': f'https://github.com/s{n}', 'linkedin_url': f'https://www.linkedin.com/in/s{n}',
        'resume': (BytesIO(b'%PDF-1.4'), 'r.pdf')})


def test_two_students_without_portfolio_can_register(client):
    # Regression: portfolio_url is optional but UNIQUE; '' for both used to collide.
    r1, r2 = _register_student(client, 1), _register_student(client, 2)
    assert r1.status_code == 201, r1.get_json()
    assert r2.status_code == 201, r2.get_json()
