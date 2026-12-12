#!/usr/bin/env python3
"""End-to-end smoke test for a running portal (compose, kind or EKS).

Walks the real business flow through the public URL, so it exercises Nginx -> API -> Postgres,
the Celery worker (CSV export + emails through Redis) and the shared uploads volume:

  company registers -> admin approves -> company creates drive -> admin approves drive
  -> student registers with a resume -> applies -> shortlisted -> interview -> completed
  -> selected (offer-letter PDF) -> student exports history (Celery task) -> files downloadable

Usage: python scripts/smoke_test.py --url http://localhost:8080   (admin login read from .env)
Exit code 0 = every step passed.
"""
import argparse
import http.cookiejar
import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta


class Client:
    def __init__(self, base):
        self.base = base.rstrip('/')
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def request(self, method, path, body=None, headers=None, raw=False):
        headers = dict(headers or {})
        data = None
        if body is not None and not isinstance(body, bytes):
            data = json.dumps(body).encode()
            headers['Content-Type'] = 'application/json'
        elif isinstance(body, bytes):
            data = body
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with self.opener.open(req, timeout=30) as r:
                payload = r.read()
                return r.status, (payload if raw else _json(payload))
        except urllib.error.HTTPError as e:
            return e.code, _json(e.read())

    def multipart(self, path, fields, files):
        boundary = uuid.uuid4().hex
        parts = []
        for k, v in fields.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
        for k, (filename, content, ctype) in files.items():
            parts.append((f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; filename="{filename}"\r\n'
                          f'Content-Type: {ctype}\r\n\r\n').encode() + content + b'\r\n')
        parts.append(f'--{boundary}--\r\n'.encode())
        return self.request('POST', path, b''.join(parts),
                            {'Content-Type': f'multipart/form-data; boundary={boundary}'})


def _json(b):
    try:
        return json.loads(b)
    except Exception:
        return b[:200]


STEP = 0


def check(name, cond, detail=''):
    global STEP
    STEP += 1
    print(f"[{'PASS' if cond else 'FAIL'}] {STEP:02d} {name}" + (f"  -> {detail}" if not cond else ''))
    if not cond:
        sys.exit(1)


def _from_env_file(key, path='.env'):
    """Read KEY from the environment or .env, so passwords stay off the command line."""
    import os
    if os.environ.get(key):
        return os.environ[key]
    try:
        with open(path, encoding='utf-8') as f:
            for line in f:
                k, sep, v = line.strip().partition('=')
                if sep and k == key:
                    value = v
        return value
    except (OSError, NameError):
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', default='http://localhost:8080')
    ap.add_argument('--admin-email', default=_from_env_file('ADMIN_EMAIL') or 'admin@institute.com')
    ap.add_argument('--admin-password', default=_from_env_file('ADMIN_PASSWORD'),
                    help='default: ADMIN_PASSWORD from the environment or .env')
    args = ap.parse_args()
    if not args.admin_password:
        ap.error('no admin password: set ADMIN_PASSWORD in .env or pass --admin-password')

    run = uuid.uuid4().hex[:6]
    now = datetime.now()
    print(f"Smoke test run {run} against {args.url}")

    probe = Client(args.url)
    s, b = probe.request('GET', '/readyz')
    check('readiness: database and redis reachable', s == 200, b)
    s, b = probe.request('GET', '/', raw=True)
    check('frontend index served by nginx', s == 200 and b'id="app"' in b, s)

    # --- company registers, admin approves ---
    company = Client(args.url)
    c_email = f'hr-{run}@example.com'
    s, b = company.request('POST', '/auth/register/company', {
        'email': c_email, 'password': 'Passw0rd!', 'company_name': f'Smoke Corp {run}',
        'industry': 'Fintech', 'location': 'Bengaluru', 'website': f'https://smoke-{run}.example.com',
        'description': 'Smoke test company', 'hr_contact': f'hr-contact-{run}@example.com'})
    check('company registers', s == 201, b)

    admin = Client(args.url)
    s, b = admin.request('POST', '/auth/login', {'email': args.admin_email, 'password': args.admin_password})
    check('admin logs in', s == 200, b)
    s, b = admin.request('GET', f'/admin/companies?search=Smoke%20Corp%20{run}')
    companies = b if isinstance(b, list) else b.get('companies', [])
    company_id = next((c['id'] for c in companies if c.get('company_name') == f'Smoke Corp {run}'), None)
    check('admin finds the pending company', company_id is not None, b)
    s, b = admin.request('PUT', f'/admin/companies/{company_id}/status', {'approval_status': 'APPROVED'})
    check('admin approves company', s == 200, b)

    # --- company creates a drive, admin approves it ---
    s, b = company.request('POST', '/auth/login', {'email': c_email, 'password': 'Passw0rd!'})
    check('company logs in', s == 200, b)
    s, b = company.request('POST', '/company/drives', {
        'drive_name': f'SRE Drive {run}', 'description': 'Smoke drive',
        'deadline': (now + timedelta(days=7)).strftime('%Y-%m-%d %H:%M'), 'eligible_year': 2027,
        'positions': [{'position_name': 'SRE Intern', 'description': 'Keep things up', 'min_cgpa': 6.0,
                       'branches': 'CSE', 'salary': 1200000, 'skills': 'Linux, Python',
                       'location': 'Bengaluru', 'mode': 'Onsite'}]})
    check('company creates drive', s in (200, 201), b)
    s, b = admin.request('GET', '/admin/drives')
    drives = b if isinstance(b, list) else b.get('drives', [])
    drive = next((d for d in drives if d.get('drive_name') == f'SRE Drive {run}'), None)
    check('admin sees the drive', drive is not None, b)
    s, b = admin.request('PUT', f"/admin/drives/{drive['id']}/status", {'status': 'APPROVED'})
    check('admin approves drive', s == 200, b)

    # --- student registers with a resume and applies ---
    student = Client(args.url)
    st_email = f'student-{run}@example.com'
    phone = str(9000000000 + int(run, 16) % 999999999)[:10]
    s, b = student.multipart('/auth/register/student', {
        'email': st_email, 'password': 'Passw0rd!', 'full_name': f'Smoke Student {run}', 'branch': 'CSE',
        'cgpa': '8.5', 'grad_year': '2027', 'phone': phone, 'skills': 'Python, Kubernetes',
        'github_url': f'https://github.com/smoke-{run}', 'linkedin_url': f'https://www.linkedin.com/in/smoke-{run}'},
        {'resume': ('resume.pdf', b'%PDF-1.4\n% smoke test resume\n', 'application/pdf')})
    check('student registers with resume upload', s == 201, b)
    s, b = student.request('POST', '/auth/login', {'email': st_email, 'password': 'Passw0rd!'})
    check('student logs in', s == 200, b)
    s, b = student.request('GET', '/student/drives')
    drives = b if isinstance(b, list) else b.get('drives', [])
    my_drive = next((d for d in drives if d.get('drive_name') == f'SRE Drive {run}'), None)
    check('student sees approved drive', my_drive is not None, f'{len(drives)} drives listed')
    position_id = my_drive['positions'][0]['id']
    s, b = student.request('POST', '/student/apply', {'position_id': position_id})
    check('student applies', s in (200, 201), b)

    # --- company shortlists, interviews, selects (offer letter PDF) ---
    s, b = company.request('GET', '/company/applications')
    apps = b if isinstance(b, list) else b.get('applications', [])
    app = next((a for a in apps if a['student']['full_name'] == f'Smoke Student {run}'), None)
    check('company sees the application', app is not None, b)
    s, b = company.request('PUT', f"/company/applications/{app['id']}/status", {'status': 'SHORTLISTED'})
    check('company shortlists (status email queued)', s == 200, b)
    s, b = company.request('POST', '/company/interviews', {
        'application_id': app['id'], 'start_time': (now + timedelta(days=1)).strftime('%Y-%m-%d %H:%M'),
        'duration': 30, 'location': 'Campus Room 101'})
    check('company schedules interview', s in (200, 201), b)
    s, b = company.request('GET', '/company/interviews')
    ivs = b if isinstance(b, list) else b.get('interviews', [])
    iv = next((i for i in ivs if i.get('application_id') == app['id']), ivs[-1] if ivs else None)
    check('interview listed', iv is not None, b)
    s, b = company.request('POST', f"/company/interviews/{iv['id']}/complete", {})
    check('company completes interview', s == 200, b)
    s, b = company.request('POST', f"/company/applications/{app['id']}/select", {
        'joining_date': (now + timedelta(days=60)).strftime('%Y-%m-%d'),
        'acceptance_deadline': (now + timedelta(days=5)).strftime('%Y-%m-%d %H:%M')})
    check('company selects candidate (offer PDF generated)', s in (200, 201), b)

    s, b = student.request('GET', '/student/placements')
    placements = b if isinstance(b, list) else b.get('placements', [])
    offer_path = placements[0].get('offer_letter_path') if placements else None
    check('student has a placement with an offer letter', bool(offer_path), b)
    s, pdf = student.request('GET', offer_path, raw=True)
    check('offer letter PDF downloadable via /uploads', s == 200 and pdf[:4] == b'%PDF', s)

    # --- Celery: async CSV export ---
    s, b = student.request('POST', '/student/export')
    check('export task queued', s == 200 and 'task_id' in b, b)
    task_id, status, result = b['task_id'], None, None
    for _ in range(30):
        s, t = student.request('GET', f'/auth/tasks/{task_id}/status')
        status, result = t.get('task_status'), t.get('task_result')
        if status in ('SUCCESS', 'FAILURE'):
            break
        time.sleep(2)
    check('celery worker completed export', status == 'SUCCESS', f'{status}: {result}')
    check('export task returned a file path', isinstance(result, str) and result.startswith('/uploads/'), result)
    s, csv = student.request('GET', result, raw=True)
    check('CSV written by worker is served by API (shared volume)', s == 200 and b'Company' in csv, s)

    print(f'\nAll {STEP} checks passed.')


if __name__ == '__main__':
    main()
