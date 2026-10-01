"""Synthetic status observations only; no production launch or authority."""
import json
import unittest
from launch_review import classify


class LauncherStatus(unittest.TestCase):
    def row(self, content):
        return [{'id': 1, 'role': 'tool', 'tool_name': 'terminal', 'content': json.dumps(content)}]

    def test_native_timeout_process_zero_is_failure(self):
        self.assertEqual(classify(self.row({'status': 'blocked', 'error':
            'BLOCKED: Command timed out without user response.'}), 0)[:2], ('NATIVE_TIMEOUT', 124))

    def test_denied_not_success(self):
        self.assertEqual(classify(self.row({'status': 'denied'}), 0)[1], 77)

    def test_fast_final_tool_failure(self):
        self.assertEqual(classify(self.row({'exit_code': 2}), 0)[1], 70)

    def test_zero_without_receipt_not_accepted(self):
        self.assertEqual(classify(self.row({'exit_code': 0}), 0)[1], 65)

    def test_scanner_failure_not_approval(self):
        self.assertEqual(classify([], None, 'SCANNER_OPERATIONAL_FAILURE')[1], 70)

    def test_nonzero_exit_without_tools(self):
        self.assertEqual(classify([], 1)[1], 70)

    def test_model_pass_ignored(self):
        self.assertEqual(classify([{'id': 1, 'role': 'assistant', 'content': 'PASS'}], 0)[1], 65)


if __name__ == '__main__':
    unittest.main()
