import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import app
from gym_sensor.data import csv_bytes, generate_demo


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.path = Path(cls.folder.name) / "sample.csv"
        cls.path.write_bytes(csv_bytes(generate_demo("2026-12-02", "2026-12-03")))
        cls.state = app.AppState(cls.path)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), app.handler_class(cls.state))
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
        cls.old_report_dir = app.REPORT_DIR
        app.REPORT_DIR = Path(cls.folder.name) / "reports"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        app.REPORT_DIR = cls.old_report_dir
        cls.folder.cleanup()

    def request(self, path, data=None, custom=True):
        headers = {"X-Gym-Request": "1"} if custom else {}
        body = json.dumps(data).encode() if data is not None else None
        request = urllib.request.Request(self.base + path, data=body, headers=headers)
        with urllib.request.urlopen(request) as response:
            return response.status, response.read(), response.headers

    def test_health_meta_and_static(self):
        self.assertEqual(json.loads(self.request("/api/health")[1]), {"ok": True})
        meta = json.loads(self.request("/api/meta")[1])
        self.assertEqual(meta["count"], 1440)
        self.assertNotIn("DEEPSEEK_API_KEY", meta)
        self.assertIn("Gym Sensor", self.request("/")[1].decode())

    def test_filter_and_export(self):
        query = "?start=2026-12-02T07:00&end=2026-12-02T08:00"
        summary = json.loads(self.request("/api/query" + query)[1])["summary"]
        self.assertEqual(summary["sample_count"], 60)
        self.assertEqual(self.request("/api/partition.zip" + query)[1][:2], b"PK")
        self.assertIn("attachment", self.request("/api/export.csv" + query)[2]["Content-Disposition"])

    def test_reports_are_cached_and_downloadable(self):
        self.state.cache.clear()
        body = {"start": "2026-12-02", "end": "2026-12-03", "use_ai": False}
        a = json.loads(self.request("/api/report", body)[1])
        b = json.loads(self.request("/api/report", body)[1])
        self.assertEqual(a["id"], b["id"])
        self.assertTrue(b["cached"])
        self.assertIn("模擬", self.request("/api/reports/" + a["id"] + ".md")[1].decode())

    def test_requests_reject_invalid_origin_and_paths(self):
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.request("/api/report", {"start": "2026-12-02", "end": "2026-12-03"}, custom=False)
        self.assertEqual(error.exception.code, 403)
        for path in ["/.env", "/api/reports/../../.env", "/../app.py"]:
            with self.assertRaises(urllib.error.HTTPError) as error:
                self.request(path)
            self.assertEqual(error.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
