import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


BASE = Path(__file__).resolve().parents[1]


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TaskLedgerSingleOwnerTest(unittest.TestCase):
    def test_ingestion_writes_only_canonical_ledger(self):
        module = load_module(
            "safe_task_ingestion_v7_test",
            BASE / "working/scripts/safe_task_ingestion.py",
        )
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            module.TASKS = root / "14_ledgers/tasks.jsonl"
            module.LEGACY = root / "02_tasks/tasks.jsonl"
            module.MANIFEST = root / "14_ledgers/manifest.jsonl"
            module.EVID = root / "03_evidence/inbox"
            module.HOT = root / "14_ledgers/hot.json"
            raw = {
                "task_id": "v7-single-owner-smoke",
                "task_type": "freqtrade_download_sample_data",
                "target_node": "local-02",
                "params": {"pair": "BTC/USDT:USDT", "check_only": True},
            }
            result = module.ingest_tasks([raw], source="unit", write_evidence=False)

            rows = [json.loads(line) for line in module.TASKS.read_text().splitlines()]
            self.assertEqual([row["task_id"] for row in rows], [raw["task_id"]])
            self.assertFalse(module.LEGACY.exists())
            confirmation = result["manifest"]["post_write_confirmations"][0]
            self.assertTrue(confirmation["ok"])
            self.assertEqual(confirmation["legacy_write"], "disabled_cold_audit_only")
            self.assertEqual(rows[0]["ingested_by"], "safe_task_ingestion_v7")

    def test_api_legacy_reads_are_opt_in(self):
        source = (BASE / "working/services/cloud-hub-api_main.py").read_text()
        self.assertIn('CLOUD_HUB_READ_LEGACY_TASKS", "0"', source)
        self.assertIn("for record in task_ledger_records():", source)
        self.assertNotIn("task_ledger_records(include_legacy=True)", source)

    def test_daemon_legacy_reads_are_opt_in(self):
        source = (BASE / "working/scripts/self_operating_daemon.py").read_text()
        self.assertIn('QF_READ_LEGACY_TASKS", "0"', source)
        self.assertIn("if READ_LEGACY_TASKS and LEGACY_TASKS.exists():", source)

    def test_idle_workers_do_not_trigger_ungoverned_tasks(self):
        source = (BASE / "working/scripts/hub_cognitive_observer.py").read_text()
        self.assertNotIn("def auto_inject_tasks_if_idle", source)
        self.assertNotIn("auto-local-02-profit-backtest", source)
        self.assertNotIn("'pair':'ETH/USDT'", source)
        self.assertIn("V7 FACTORY REFRESH: canonical multi-asset state consumed", source)

    def test_v7_coverage_declares_coverage_evidence(self):
        source = (BASE / "working/scripts/observer_candidate_bridge.py").read_text()
        self.assertIn("elif candidate_key == 'v7_asset_data_coverage':", source)
        self.assertIn("'coverage_fingerprint'", source)
        self.assertIn("'no_trading_started'", source)


if __name__ == "__main__":
    unittest.main()
