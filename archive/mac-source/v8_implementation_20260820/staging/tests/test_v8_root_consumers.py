import json
import sys
import tempfile
import unittest
from pathlib import Path


STAGING = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STAGING / "10_scripts"))
sys.path.insert(1, str(STAGING.parent / "preimage_readonly" / "10_scripts"))

import daily_report_v6
import self_operating_daemon
import v7_market_opportunity_engine


class RootConsumerCompatibilityTest(unittest.TestCase):
    def test_v8_keeps_task_owner_filter_active(self):
        with tempfile.TemporaryDirectory() as temp:
            pointer = Path(temp) / "current_root_package.json"
            pointer.write_text(
                json.dumps({
                    "current_root_package_version": "V8.0",
                    "path": "/tmp/root-v8.txt",
                    "sha256": "a" * 64,
                }),
                encoding="utf-8",
            )
            original = self_operating_daemon.CURRENT_ROOT_PACKAGE
            self_operating_daemon.CURRENT_ROOT_PACKAGE = pointer
            try:
                self.assertTrue(
                    self_operating_daemon.active_root_supports_task_owner_contract()
                )
            finally:
                self_operating_daemon.CURRENT_ROOT_PACKAGE = original

    def test_v8_keeps_market_opportunity_engine_active(self):
        with tempfile.TemporaryDirectory() as temp:
            pointer = Path(temp) / "current_root_package.json"
            pointer.write_text(
                json.dumps({"current_root_package_version": "V8.0"}),
                encoding="utf-8",
            )
            original = v7_market_opportunity_engine.ROOT_POINTER
            v7_market_opportunity_engine.ROOT_POINTER = pointer
            try:
                self.assertTrue(
                    v7_market_opportunity_engine.is_supported_root_active()
                )
            finally:
                v7_market_opportunity_engine.ROOT_POINTER = original

    def test_daily_report_labels_v8_without_v6_fallback(self):
        self.assertEqual("V8", daily_report_v6.root_report_generation("V8.0"))
        self.assertEqual("V7", daily_report_v6.root_report_generation("V7.0"))


if __name__ == "__main__":
    unittest.main()
