import json
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app import identity
from app.main import create_app


class Stage02Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmp.name) / 'stage02.sqlite3')
        self.app = create_app(self.db_path, cert_secret='stage02-secret-' + 'x' * 48, open_registration=True)
        self.client = TestClient(self.app)

    def tearDown(self):
        self.tmp.cleanup()

    def register(self, username='student01', password='password123', display='طالب الاختبار'):
        response = self.client.post('/api/auth/register', json={'username': username, 'password': password, 'display_name': display})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def auth(self, token):
        return {'Authorization': f'Bearer {token}'}

    def test_health_and_public_view_hide_answer_keys(self):
        health = self.client.get('/api/health')
        self.assertEqual(health.status_code, 200)
        self.assertTrue(health.json()['database']['ok'])
        self.assertEqual(health.json()['database']['engine'], 'sqlite')
        course = self.client.get('/api/courses/cybersecurity')
        self.assertEqual(course.status_code, 200)
        self.assertNotIn('questions', json.dumps(course.json(), ensure_ascii=False))
        self.assertNotIn('correct_index', json.dumps(course.json(), ensure_ascii=False))

    def test_auth_401_password_hash_and_session_revocation(self):
        self.assertEqual(self.client.get('/api/state').status_code, 401)
        created = self.register()
        wrong = self.client.post('/api/auth/login', json={'username': 'student01', 'password': 'wrong-password'})
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual(wrong.json()['detail'], 'INVALID_CREDENTIALS')
        changed = self.client.put('/api/auth/password', headers=self.auth(created['token']), json={'password': 'password456'})
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(self.client.get('/api/state', headers=self.auth(created['token'])).status_code, 401)
        new_login = self.client.post('/api/auth/login', json={'username': 'student01', 'password': 'password456'})
        self.assertEqual(new_login.status_code, 200)
        with self.app.state.db._connect() as conn:
            row = conn.execute('SELECT password_hash, password_salt FROM users WHERE username=?', ('student01',)).fetchone()
        self.assertNotEqual(row['password_hash'], 'password456')
        self.assertTrue(row['password_salt'])

    def test_rate_limit_returns_429_and_retry_after(self):
        for _ in range(10):
            response = self.client.post('/api/auth/login', json={'username': 'nobody', 'password': 'bad-password'})
            self.assertEqual(response.status_code, 401)
        limited = self.client.post('/api/auth/login', json={'username': 'nobody', 'password': 'bad-password'})
        self.assertEqual(limited.status_code, 429)
        self.assertEqual(limited.json()['detail'], 'RATE_LIMITED')
        self.assertTrue(int(limited.headers['retry-after']) > 0)

    def test_admin_route_forbidden_to_student_and_available_to_admin(self):
        student = self.register()
        forbidden = self.client.get('/api/admin/users', headers=self.auth(student['token']))
        self.assertEqual(forbidden.status_code, 403)
        admin_db = self.app.state.db
        identity.bootstrap_admin(admin_db, 'admin01', 'admin-password')
        admin = self.client.post('/api/auth/login', json={'username': 'admin01', 'password': 'admin-password'})
        self.assertEqual(admin.status_code, 200)
        allowed = self.client.get('/api/admin/users', headers=self.auth(admin.json()['token']))
        self.assertEqual(allowed.status_code, 200)
        self.assertGreaterEqual(len(allowed.json()['users']), 2)

    def test_server_graded_progress_and_signed_certificate(self):
        student = self.register('learner01', 'password123', 'متعلم التقييم')
        headers = self.auth(student['token'])
        track = self.app.state.curriculum['cybersecurity']
        for module in track['modules']:
            for lesson in module['lessons']:
                started = self.client.post(f"/api/courses/cybersecurity/lessons/{lesson['id']}/attempts", headers=headers)
                self.assertEqual(started.status_code, 200, started.text)
                attempt = started.json()
                answers = []
                for shown in attempt['questions']:
                    original = next(q for q in lesson['questions'] if q['q'] == shown['q'])
                    right_text = original['options'][original['answer']]
                    answers.append(shown['options'].index(right_text))
                submitted = self.client.post(f"/api/attempts/{attempt['attempt_id']}/submit", headers=headers, json={'answers': answers})
                self.assertEqual(submitted.status_code, 200, submitted.text)
                self.assertTrue(submitted.json()['passed'])
        progress = self.client.get('/api/courses/cybersecurity/progress', headers=headers)
        self.assertEqual(progress.status_code, 200)
        self.assertTrue(progress.json()['completed'])
        self.assertTrue(progress.json()['certificate_available'])
        certificate = self.client.get('/api/courses/cybersecurity/certificate', headers=headers)
        self.assertEqual(certificate.status_code, 200)
        self.assertTrue(certificate.json()['signature'])
        verified = self.client.post('/api/course-certificates/verify', json=certificate.json())
        self.assertEqual(verified.status_code, 200)
        self.assertTrue(verified.json()['valid'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
