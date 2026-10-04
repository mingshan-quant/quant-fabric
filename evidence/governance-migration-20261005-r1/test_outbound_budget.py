import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from outbound_budget import BudgetGuard


def request(**change):
    values = {"model": "deepseek-flash", "max_tokens": 8192,
              "messages": [{"role": "user", "content": "test-marker"}]}
    values.update(change)
    return SimpleNamespace(method="POST", url=SimpleNamespace(
        host="api.deepseek.com", scheme="https", path="/chat/completions"),
        read=lambda: json.dumps(values).encode())


class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.guard = BudgetGuard(Path(self.temp.name), "test-marker")

    def test_primary_allowed_once_retry_summary_recovery_denied(self):
        self.guard.reserve(request())
        for _ in range(8):
            with self.assertRaises(RuntimeError):
                self.guard.reserve(request())
        self.assertEqual(self.guard.sent, 1)
        self.assertEqual(len((Path(self.temp.name)/"outbound.jsonl").read_text().splitlines()), 1)

    def test_unbound_aux(self):
        with self.assertRaises(RuntimeError):
            self.guard.reserve(request(messages=[{"role": "user", "content": "title"}]))
        self.assertEqual(self.guard.sent, 0)

    def test_wrong_provider(self):
        value = request()
        value.url.host = "other.example"
        with self.assertRaises(RuntimeError):
            self.guard.reserve(value)

    def test_wrong_model(self):
        with self.assertRaises(RuntimeError):
            self.guard.reserve(request(model="deepseek-v4-pro"))

    def test_missing_output_ceiling(self):
        with self.assertRaises(RuntimeError):
            self.guard.reserve(request(max_tokens=None))

    def test_tool_call_is_denied(self):
        with self.assertRaises(RuntimeError):
            self.guard.reserve(request(tools=[{"type": "function"}]))

    def test_oversized_body(self):
        with self.assertRaises(RuntimeError):
            self.guard.reserve(request(messages=[{"content": "test-marker"+"x"*140000}]))

    def test_unqualified_endpoint(self):
        value = request()
        value.url.path = "/user/balance"
        with self.assertRaises(RuntimeError):
            self.guard.reserve(value)


if __name__ == "__main__":
    unittest.main()
