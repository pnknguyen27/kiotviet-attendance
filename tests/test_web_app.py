import base64
import re
import time
import unittest
from datetime import date
from threading import Event

from web_app import create_app, months_between, select_dates


class WebReportTests(unittest.TestCase):
    def setUp(self):
        self.gate = Event()
        self.received = None

        def fake_generate(credentials, start, end, update):
            self.received = (credentials, start, end)
            update("Testing")
            self.gate.wait(3)
            return b"test-workbook", "Chi nhánh A: 1 ca"

        self.app = create_app("web-test-password", fake_generate)
        self.client = self.app.test_client()
        self.auth = {"Authorization": "Basic " + base64.b64encode(
            b"admin:web-test-password").decode()}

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
        self.assertEqual(self.client.get("/").status_code, 401)
        self.assertEqual(self.client.get("/api/reports/current").status_code, 401)
        page = self.client.get("/", headers=self.auth)
        self.assertEqual(page.status_code, 200)
        self.assertIn("no-store", page.headers["Cache-Control"])
        token = re.search(r'name="csrf-token" content="([^"]+)"', page.get_data(as_text=True))[1]
        headers = dict(self.auth, **{"X-CSRF-Token": token})
        payload = {"retailer": "example", "username": "tester", "password": "test-secret", "mode": "manual"}
        self.assertEqual(self.client.post("/api/reports", json=payload, headers=self.auth).status_code, 403)
        self.assertEqual(self.client.post("/api/reports", json=dict(payload, retailer="https://bad.example"),
                                          headers=headers).status_code, 400)
        response = self.client.post("/api/reports", json=payload, headers=headers)
        self.assertEqual(response.status_code, 202)
        job = response.json["id"]
        self.assertEqual(self.client.post("/api/reports", json=payload, headers=headers).status_code, 409)
        self.assertEqual(self.client.get(f"/api/reports/{job}/download").status_code, 401)
        self.gate.set()
        for _ in range(50):
            status = self.client.get(f"/api/reports/{job}", headers=self.auth)
            if status.json["state"] == "done":
                break
            time.sleep(.02)
        self.assertEqual(status.json["state"], "done")
        self.assertNotIn("test-secret", status.get_data(as_text=True))
        self.assertNotIn("content", status.json)
        self.assertEqual(self.client.get("/api/reports/current", headers=self.auth).json["id"], job)
        download = self.client.get(f"/api/reports/{job}/download", headers=self.auth)
        self.assertEqual(download.data, b"test-workbook")
        self.assertIn("attachment", download.headers["Content-Disposition"])
