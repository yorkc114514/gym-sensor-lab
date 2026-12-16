import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from gym_sensor.data import generate_demo, summarize
from gym_sensor.reports import AIError, build_report, render_html, request_deepseek, save_report


class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows = generate_demo("2026-12-02", "2026-12-03")
        cls.summary = summarize(rows, "2026-12-02", "2026-12-03", ["gym-01"])

    def test_offline_report_and_missing_key_make_no_request(self):
        with patch("urllib.request.urlopen") as request:
            offline = build_report(self.summary)
            fallback = build_report(self.summary, use_ai=True, api_key="")
        request.assert_not_called()
        self.assertEqual(offline["mode"], "offline")
        self.assertIn("模擬", offline["markdown"])
        self.assertIn("DEEPSEEK_API_KEY", fallback["warning"])

    def test_success_sends_aggregates_and_not_key_in_content(self):
        response = {"choices": [{"message": {"content": "## 觀察到的現象\n這是模擬數據的分析。"}, "finish_reason": "stop"}],
                    "model": "deepseek-flash", "usage": {"total_tokens": 123}}
        with patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps(response).encode())) as request:
            report = build_report(self.summary, use_ai=True, api_key="secret-test-key")
        self.assertEqual(report["mode"], "deepseek")
        payload = json.loads(request.call_args.args[0].data)
        self.assertNotIn("secret-test-key", json.dumps(payload))
        self.assertNotIn('"series"', payload["messages"][1]["content"])
        self.assertNotIn("gym-01", payload["messages"][1]["content"])
        self.assertEqual(payload["thinking"]["type"], "disabled")
        self.assertEqual(report["usage"]["total_tokens"], 123)

    def test_http_errors_have_safe_fallback(self):
        for code in [400, 401, 402, 429, 500]:
            with self.subTest(code=code):
                error = urllib.error.HTTPError("https://api.deepseek.com", code, "sensitive raw error", {}, None)
                with patch("urllib.request.urlopen", side_effect=error):
                    report = build_report(self.summary, use_ai=True, api_key="private-key")
                self.assertEqual(report["mode"], "offline")
                self.assertIn(str(code), report["warning"])
                self.assertNotIn("private-key", report["markdown"])
                self.assertNotIn("sensitive raw error", report["markdown"])

    def test_timeout_and_malformed_response(self):
        cases = [TimeoutError(), urllib.error.URLError("connection failed")]
        for error in cases:
            with patch("urllib.request.urlopen", side_effect=error):
                self.assertEqual(build_report(self.summary, True, api_key="key")["mode"], "offline")
        for content in [b"not json", b"{}", b'{"choices":[]}', b'{"choices":[{"message":{"content":" "}}]}']:
            with patch("urllib.request.urlopen", return_value=io.BytesIO(content)):
                self.assertEqual(build_report(self.summary, True, api_key="key")["mode"], "offline")

    def test_truncated_response_falls_back(self):
        response = {"choices": [{"message": {"content": "unfinished"}, "finish_reason": "length"}]}
        with patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps(response).encode())):
            result = build_report(self.summary, True, api_key="key")
        self.assertEqual(result["mode"], "offline")
        self.assertIn("長度上限", result["warning"])

    def test_empty_selection_never_calls_ai(self):
        summary = {**self.summary, "sample_count": 0}
        with patch("urllib.request.urlopen") as request, self.assertRaises(ValueError):
            build_report(summary, True, api_key="key")
        request.assert_not_called()

    def test_html_is_escaped_and_report_persists(self):
        self.assertIn("&lt;script&gt;", render_html("# <script>alert(1)</script>"))
        self.assertNotIn("<script>", render_html("# <script>alert(1)</script>"))
        with tempfile.TemporaryDirectory() as folder:
            report = build_report(self.summary)
            save_report(report, Path(folder))
            self.assertEqual((Path(folder) / (report["id"] + ".md")).read_text(encoding="utf-8"), report["markdown"])
            self.assertTrue((Path(folder) / (report["id"] + ".html")).exists())


if __name__ == "__main__":
    unittest.main()
