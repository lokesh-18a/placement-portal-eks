"""Demo data management: remove smoke-test records and seed a small, neatly named dataset.

Run inside an API pod (or locally):
    flask --app app purge-test-data     # deletes accounts created by scripts/smoke_test.py
    flask --app app seed-demo-data      # idempotent: skips anything that already exists

Demo company and student accounts get random throwaway passwords that are never stored or
printed, so they cannot be used to sign in. The admin account is the only usable login.
"""
import glob
import os
import secrets
from datetime import datetime, timedelta

import pytz
from flask import current_app
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
from werkzeug.security import generate_password_hash

from backend.extensions import cache
from backend.models import Application, Company, Drive, Interview, Placement, Position, Student, User, db
from backend.storage import upload_path

IST = pytz.timezone('Asia/Kolkata')

# Patterns used by scripts/smoke_test.py
SMOKE_EMAIL_PATTERNS = ('hr-%@example.com', 'student-%@example.com')

COMPANIES = [
    {'key': 'northwind', 'name': 'Northwind Payments', 'industry': 'Fintech', 'location': 'Bengaluru',
     'description': 'Card issuing and payment processing platform for banks.',
     'drive': ('Campus Hiring 2027', 'Engineering roles for the 2027 graduating batch.'),
     'positions': [('Site Reliability Engineer', 'Keep payment services fast and available.', 7.5,
                    'CSE, IT', 1600000, 'Linux, Python, Kubernetes, AWS', 'Bengaluru', 'Onsite'),
                   ('Backend Engineer', 'Build APIs for card and ledger services.', 7.0,
                    'CSE, IT, ECE', 1400000, 'Python, SQL, REST APIs', 'Bengaluru', 'Hybrid')]},
    {'key': 'asterix', 'name': 'Asterix Cloud Systems', 'industry': 'Cloud Infrastructure', 'location': 'Hyderabad',
     'description': 'Managed Kubernetes and observability for mid-size companies.',
     'drive': ('Graduate Engineer Program', 'Cloud and platform engineering roles.'),
     'positions': [('Cloud Support Engineer', 'Help customers run workloads on Kubernetes.', 7.0,
                    'CSE, IT, ECE', 1100000, 'Linux, Networking, Docker', 'Hyderabad', 'Onsite')]},
    {'key': 'lumen', 'name': 'Lumen Analytics', 'industry': 'Data and AI', 'location': 'Pune',
     'description': 'Analytics platform for retail demand forecasting.',
     'drive': ('Data Roles 2027', 'Analytics and data engineering openings.'),
     'positions': [('Data Analyst', 'Turn sales data into weekly forecasts.', 7.5,
                    'CSE, IT', 900000, 'SQL, Python, Statistics', 'Pune', 'Hybrid')]},
    {'key': 'kestrel', 'name': 'Kestrel Logistics', 'industry': 'Supply Chain Tech', 'location': 'Chennai',
     'description': 'Route planning and fleet tracking software.',
     'drive': ('Software Engineer Hiring', 'Full-stack roles on the fleet platform.'),
     'positions': [('Software Engineer', 'Build fleet tracking features end to end.', 6.5,
                    'CSE, IT, ECE', 1000000, 'JavaScript, Python, SQL', 'Chennai', 'Onsite')]},
]

STUDENTS = [  # (first, last, branch, cgpa, skills, experience)
    ('Ishita', 'Gupta', 'CSE', 9.3, 'Python, Kubernetes, AWS, Linux', 'SRE intern at a fintech startup'),
    ('Diya', 'Patel', 'IT', 9.1, 'Linux, Docker, Networking', 'Cloud club lead'),
    ('Aarav', 'Sharma', 'CSE', 8.9, 'Python, Linux, Kubernetes', 'Built a Kubernetes homelab'),
    ('Meera', 'Nair', 'IT', 8.7, 'SQL, Python, Statistics', 'Data analytics project for a retail chain'),
    ('Ananya', 'Reddy', 'CSE', 8.4, 'SQL, Python, Tableau', ''),
    ('Arjun', 'Verma', 'ECE', 8.1, 'JavaScript, Python, SQL', 'Hackathon finalist'),
    ('Rohan', 'Iyer', 'ECE', 7.8, 'JavaScript, React, SQL', ''),
    ('Kabir', 'Mehta', 'CSE', 7.5, 'Java, Linux', ''),
]

# (student first name, company key, position index, final status)
APPLICATIONS = [
    ('Ishita', 'northwind', 0, 'PLACED'),
    ('Diya', 'asterix', 0, 'PLACED'),
    ('Meera', 'lumen', 0, 'PLACED'),
    ('Aarav', 'northwind', 0, 'INTERVIEW'),
    ('Ananya', 'lumen', 0, 'SHORTLISTED'),
    ('Arjun', 'kestrel', 0, 'APPLIED'),
    ('Rohan', 'kestrel', 0, 'APPLIED'),
    ('Kabir', 'asterix', 0, 'REJECTED'),
    ('Aarav', 'northwind', 1, 'APPLIED'),
]


def _throwaway_password_hash():
    return generate_password_hash(secrets.token_urlsafe(24))


def _write_resume_pdf(path, student):
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(path, pagesize=A4)
    story = [Paragraph(student.full_name, styles['Title']),
             Paragraph(f'B.Tech {student.branch}, class of {student.grad_year} | CGPA {student.cgpa}', styles['Normal']),
             Spacer(1, 12),
             Paragraph(f'<b>Skills:</b> {student.skills}', styles['Normal'])]
    if student.experience:
        story.append(Paragraph(f'<b>Experience:</b> {student.experience}', styles['Normal']))
    doc.build(story)


def purge_test_data():
    """Delete smoke-test accounts (cascades to companies, drives, applications, placements)
    and the files they created. Returns a summary dict."""
    users = User.query.filter(db.or_(*[User.email.like(p) for p in SMOKE_EMAIL_PATTERNS]),
                              User.role != 'ADMIN').all()
    files = []
    for u in users:
        if u.student:
            files.append(os.path.join(upload_path('resumes'), f'resume_student_{u.student.id}.pdf'))
            for a in u.student.applications:
                files.append(os.path.join(upload_path('offers'), f'offer_letter_app_{a.id}.pdf'))
        files.extend(glob.glob(os.path.join(upload_path('exports'), f'export_*_{u.id}_*.csv')))
    summary = {'users': len(users),
               'companies': sum(1 for u in users if u.company),
               'students': sum(1 for u in users if u.student)}
    for u in users:
        db.session.delete(u)
    db.session.commit()
    removed = 0
    for f in files:
        if os.path.exists(f):
            os.remove(f)
            removed += 1
    summary['files'] = removed
    cache.clear()
    return summary


def seed_demo_data():
    """Create the demo dataset. Idempotent: existing companies/students are reused."""
    from backend.routes.company import generate_offer_letter_pdf
    from backend.routes.student import calculate_ats

    now = datetime.now(IST)
    created = {'companies': 0, 'students': 0, 'applications': 0}

    positions = {}
    for c in COMPANIES:
        company = Company.query.filter_by(company_name=c['name']).first()
        if not company:
            domain = f"{c['key']}.example.com"
            user = User(email=f'careers@{domain}', password_hash=_throwaway_password_hash(), role='COMPANY')
            company = Company(user=user, company_name=c['name'], industry=c['industry'], location=c['location'],
                              website=f'https://{domain}', description=c['description'],
                              hr_contact=f'hr@{domain}', approval_status='APPROVED')
            drive = Drive(company=company, drive_name=c['drive'][0], description=c['drive'][1],
                          deadline=now + timedelta(days=45), eligible_year=2027, status='APPROVED')
            for (name, desc, cgpa, branches, salary, skills, loc, mode) in c['positions']:
                Position(drive=drive, position_name=name, description=desc, min_cgpa=cgpa, branches=branches,
                         salary=salary, skills=skills, location=loc, mode=mode)
            db.session.add(user)
            db.session.flush()
            created['companies'] += 1
        drive = company.drives[0]
        for i, p in enumerate(drive.positions):
            positions[(c['key'], i)] = (company, p)

    students = {}
    for i, (first, last, branch, cgpa, skills, experience) in enumerate(STUDENTS, start=1):
        email = f'{first.lower()}.{last.lower()}@students.example.edu'
        user = User.query.filter_by(email=email).first()
        if not user:
            handle = f'{first.lower()}-{last.lower()}'
            user = User(email=email, password_hash=_throwaway_password_hash(), role='STUDENT')
            student = Student(user=user, full_name=f'{first} {last}', branch=branch, cgpa=cgpa, grad_year=2027,
                              phone=f'98765{i:05d}', skills=skills, experience=experience,
                              github_url=f'https://github.com/{handle}',
                              linkedin_url=f'https://www.linkedin.com/in/{handle}',
                              resume_path='pending')
            db.session.add(user)
            db.session.flush()
            filename = f'resume_student_{student.id}.pdf'
            _write_resume_pdf(os.path.join(upload_path('resumes'), filename), student)
            student.resume_path = f'/uploads/resumes/{filename}'
            created['students'] += 1
        students[first] = user.student

    for first, company_key, pos_index, status in APPLICATIONS:
        student = students[first]
        company, position = positions[(company_key, pos_index)]
        if Application.query.filter_by(student_id=student.id, position_id=position.id).first():
            continue
        app_row = Application(student_id=student.id, position_id=position.id, status=status,
                              ats_score=calculate_ats(position.skills, student.skills, student.experience),
                              applied_at=now - timedelta(days=6))
        if status == 'REJECTED':
            app_row.feedback = 'Strong fundamentals; we need more hands-on cloud experience for this role.'
        db.session.add(app_row)
        db.session.flush()
        if status == 'INTERVIEW':
            db.session.add(Interview(application_id=app_row.id, start_time=(now + timedelta(days=3)).replace(
                hour=10, minute=30, second=0, microsecond=0), duration=45, location='Online (Google Meet)',
                meeting_link='https://meet.example.com/northwind-sre-interview', status='PENDING'))
        if status == 'PLACED':
            deadline = (now + timedelta(days=10)).replace(hour=18, minute=0, second=0, microsecond=0)
            joining = IST.localize(datetime(now.year + 1, 7, 1, 9, 30))
            filename = f'offer_letter_app_{app_row.id}.pdf'
            generate_offer_letter_pdf(os.path.join(upload_path('offers'), filename), student, company, position,
                                      joining, deadline)
            placement = Placement(application_id=app_row.id, offer_letter_path=f'/uploads/offers/{filename}',
                                  status='PENDING')
            placement.acceptance_deadline = deadline   # set before joining_date (validator compares them)
            placement.joining_date = joining
            db.session.add(placement)
        created['applications'] += 1

    db.session.commit()
    cache.clear()
    try:  # refresh the landing-page numbers straight away instead of waiting for beat
        from backend.tasks import refresh_public_stats
        refresh_public_stats()
    except Exception:
        current_app.logger.exception('Could not refresh public stats after seeding')
    return created
