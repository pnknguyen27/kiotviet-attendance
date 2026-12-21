import re
import time
import unittest
from datetime import date
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch
from urllib.parse import urlsplit

from web_app import create_app, months_between, select_dates


class WebReportTests(unittest.TestCase):
    def setUp(self):
        self.gate = Event()
        self.received = None
        self.reset_links = []
        self.report_emails = []
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state_dir = folder.name
        environment = patch.dict("os.environ", {"KIOTVIET_RETAILER": "example",
                                                "KIOTVIET_USERNAME": "tester",
                                                "KIOTVIET_PASSWORD": "test-secret"})
        environment.start()
        self.addCleanup(environment.stop)

        def fake_generate(credentials, start, end, update):
            self.received = (credentials, start, end)
            update("Testing")
            self.gate.wait(3)
            return b"test-workbook", "Chi nhánh A: 1 ca"

        self.app = create_app("web-test-password", fake_generate, state_dir=self.state_dir,
                              reset_sender=self.reset_links.append,
                              report_sender=lambda *args: self.report_emails.append(args),
                              base_url="http://127.0.0.1:8000")
        self.client = self.app.test_client()

    def form_csrf(self, path, client=None):
        page = (client or self.client).get(path)
        return re.search(r'name="csrf" value="([^"]+)"', page.get_data(as_text=True))[1]

    def login(self, client=None, password="web-test-password"):
        client = client or self.client
        return client.post("/login", data={"csrf": self.form_csrf("/login", client),
                                           "username": "admin", "password": password})

    def test_date_modes(self):
        today = date(2026, 12, 20)
        self.assertEqual(select_dates({"mode": "today"}, today), (today, today))
        self.assertEqual(select_dates({"mode": "manual"}, today), (date(2026, 12, 1), today))
        self.assertEqual(select_dates({"mode": "custom", "start": "2026-11-29", "end": "2026-12-01"}, today),
                         (date(2026, 11, 29), date(2026, 12, 1)))
        self.assertEqual(list(months_between(date(2026, 12, 31), date(2027, 2, 1))),
                         [date(2026, 12, 1), date(2027, 1, 1), date(2027, 2, 1)])
        with self.assertRaises(ValueError):
            select_dates({"mode": "custom", "start": "2026-12-21", "end": "2026-12-22"}, today)

    def test_auth_csrf_job_and_download(self):
        self.assertEqual(self.client.get("/").status_code, 302)
        self.assertEqual(self.client.get("/api/reports/current").status_code, 401)
        self.assertEqual(self.login().status_code, 302)
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("no-store", page.headers["Cache-Control"])
        self.assertNotIn("test-secret", page.get_data(as_text=True))
        self.assertIn('name="retailer"', page.get_data(as_text=True))
        token = re.search(r'name="csrf-token" content="([^"]+)"', page.get_data(as_text=True))[1]
        headers = {"X-CSRF-Token": token}
        payload = {"mode": "manual", "retailer": "submitted", "username": "web-user", "password": "web-secret"}
        self.assertEqual(self.client.post("/api/reports", json=payload).status_code, 403)
        self.assertEqual(self.client.post("/api/reports", json={"mode": "invalid"}, headers=headers).status_code, 400)
        self.assertEqual(self.client.post("/api/reports", json={"mode": "manual"}, headers=headers).status_code, 400)
        self.assertEqual(self.client.post("/api/reports", json=dict(payload, retailer="https://bad.example"), headers=headers).status_code, 400)
        response = self.client.post("/api/reports", json=payload, headers=headers)
        self.assertEqual(response.status_code, 202)
        job = response.json["id"]
        self.assertEqual(self.client.post("/api/reports", json=payload, headers=headers).status_code, 409)
        anonymous = self.app.test_client()
        self.assertEqual(anonymous.get(f"/api/reports/{job}/download").status_code, 401)
        self.assertEqual(self.login(anonymous).status_code, 302)
        self.assertIsNone(anonymous.get("/api/reports/current").json["id"])
        self.assertEqual(anonymous.get(f"/api/reports/{job}/download").status_code, 404)
        self.gate.set()
        for _ in range(50):
            status = self.client.get(f"/api/reports/{job}")
            if status.json["state"] == "done":
                break
            time.sleep(.02)
        self.assertEqual(status.json["state"], "done")
        self.assertNotIn("test-secret", status.get_data(as_text=True))
        self.assertNotIn("web-secret", status.get_data(as_text=True))
        self.assertNotIn("content", status.json)
        self.assertEqual(self.received[0].password, "web-secret")
        self.assertEqual(self.received[0].retailer, "submitted")
        self.assertEqual(self.client.get("/api/reports/current").json["id"], job)
        download = self.client.get(f"/api/reports/{job}/download")
        self.assertEqual(download.data, b"test-workbook")
        self.assertIn("attachment", download.headers["Content-Disposition"])
        email_url = f"/api/reports/{job}/email"
        self.assertEqual(self.client.post(email_url, json={"email": "receiver@example.com"}).status_code, 403)
        self.assertEqual(self.client.post(email_url, json={"email": "one@example.com,two@example.com"}, headers=headers).status_code, 400)
        self.assertEqual(self.client.post(email_url, json={"email": "receiver@example.com"}, headers=headers).status_code, 200)
        self.assertEqual(self.report_emails[0][0], b"test-workbook")
        self.assertEqual(self.report_emails[0][-1], "receiver@example.com")
        other_page = anonymous.get("/")
        other_token = re.search(r'name="csrf-token" content="([^"]+)"', other_page.get_data(as_text=True))[1]
        self.assertEqual(anonymous.post(email_url, json={"email": "other@example.com"},
                                       headers={"X-CSRF-Token": other_token}).status_code, 404)
        self.assertEqual(len(self.report_emails), 1)
        self.assertEqual(self.client.post("/logout", data={"csrf": token}).status_code, 302)
        self.assertEqual(self.login().status_code, 302)
        self.assertIsNone(self.client.get("/api/reports/current").json["id"])
        self.assertEqual(self.client.get(f"/api/reports/{job}/download").status_code, 404)

    def test_reset_revokes_old_password_and_sessions(self):
        self.assertEqual(self.login().status_code, 302)
        visitor = self.app.test_client()
        csrf = self.form_csrf("/forgot", visitor)
        self.assertEqual(visitor.post("/forgot", data={"csrf": csrf}).status_code, 200)
        self.assertEqual(len(self.reset_links), 1)
        self.assertEqual(visitor.post("/forgot", data={"csrf": csrf}).status_code, 429)
        link = urlsplit(self.reset_links[0])
        path = link.path + "?" + link.query
        page = visitor.get(path)
        self.assertEqual(page.status_code, 200)
        body = page.get_data(as_text=True)
        token = re.search(r'name="token" value="([^"]+)"', body)[1]
        csrf = re.search(r'name="csrf" value="([^"]+)"', body)[1]
        self.assertEqual(visitor.post("/reset", data={"token": token, "csrf": csrf,
                                                        "password": "short", "confirm": "short"}).status_code, 400)
        new_password = "new-web-password"
        self.assertEqual(visitor.post("/reset", data={"token": token, "csrf": csrf,
                                                        "password": new_password, "confirm": new_password}).status_code, 200)
        self.assertEqual(visitor.get(path).status_code, 400)
        self.assertEqual(self.client.get("/api/reports/current").status_code, 401)
        self.assertEqual(self.login(visitor).status_code, 401)
        self.assertEqual(self.login(visitor, new_password).status_code, 302)
        restarted = create_app("web-test-password", state_dir=self.state_dir,
                               base_url="http://127.0.0.1:8000").test_client()
        self.assertEqual(self.login(restarted, new_password).status_code, 302)
