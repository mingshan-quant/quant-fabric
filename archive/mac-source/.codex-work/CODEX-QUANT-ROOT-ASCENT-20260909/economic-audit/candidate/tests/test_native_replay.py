"""File-backed native absorber replay on synthetic evidence, never Hub files."""
from contextlib import ExitStack, redirect_stdout
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_successor import HERE, AUDIT, hub, producer, cash_fixture, module


class NativeReplayTests(unittest.TestCase):
    def test_frozen_v4_new_cashflow_consumed_once_through_native_absorber(self):
        binding = json.loads((HERE / "deployed_contract.json").read_text())
        self.assertEqual(binding["program_sha256"], "4356e6db9d3c04061bcf29375818f636e2162ba64673e6447484fa55340d0444")
        trial = binding["tasks"][0]
        params = deepcopy(trial["params"])
        frozen_before = deepcopy(params)
        _, summary, export = cash_fixture(count=40, with_export=True)
        strategy = export["strategy"].pop("Synthetic")
        export["strategy"][params["strategy_class"]] = strategy
        cash = producer.build_cashflow_evidence(export, params["strategy_class"], params)
        self.assertEqual(cash["status"], "VALID")
        summary.update(strategy=params["strategy_class"], pair=params["pair"],
                       timeframe=params["timeframe"], timerange=params["timerange"],
                       trade_cashflow_evidence=cash)
        task_id = "synthetic-replay-" + trial["task_id"]
        document = {"synthetic_fixture_only": True, "task_id": task_id, "node_id": "local-01",
            "evidence_id": "synthetic-native-cashflow-evidence", "status_ok": True,
            "result_status": "success", "created_at": "2026-09-09T07:04:00+00:00",
            "pair": params["pair"], "timeframe": params["timeframe"], "timerange": params["timerange"],
            "backtest_command": {"returncode": 0, "stdout": "", "stderr": ""},
            "structured_backtest_result": summary}
        with tempfile.TemporaryDirectory(prefix="native-replay-", dir=HERE) as raw_tmp:
            root = Path(raw_tmp)
            paths = {"ROOT": root, "LEDGERS": root / "14_ledgers", "REPORTS": root / "04_reports",
                     "INBOX": root / "03_evidence/inbox"}
            for name in ("EVIDENCE_INDEX", "TASKS", "STRUCTURED", "EQ", "MANIFEST", "SELF_AUDIT", "FAILURES"):
                paths[name] = paths["LEDGERS"] / getattr(hub, name).name
            paths["REPORT"] = paths["REPORTS"] / hub.REPORT.name
            paths["INBOX"].mkdir(parents=True)
            paths["LEDGERS"].mkdir()
            paths["REPORTS"].mkdir()
            evidence_path = paths["INBOX"] / "synthetic-cashflow.json"
            evidence_path.write_text(json.dumps(document, sort_keys=True) + "\n")
            evidence_hash = hashlib.sha256(evidence_path.read_bytes()).hexdigest()
            index = {"task_id": task_id, "node_id": "local-01", "evidence_id": document["evidence_id"],
                "evidence_type": "freqtrade_min_backtest", "stored_as": evidence_path.name,
                "content_sha256": evidence_hash, "timestamp": document["created_at"]}
            paths["EVIDENCE_INDEX"].write_text(json.dumps(index) + "\n")
            paths["TASKS"].write_text(json.dumps({"task_id": task_id, "task_type": trial["task_type"], "params": params}) + "\n")
            immutable = {p: p.read_bytes() for p in (evidence_path, paths["EVIDENCE_INDEX"], paths["TASKS"])}
            with ExitStack() as stack:
                for name, value in paths.items():
                    stack.enter_context(patch.object(hub, name, value))
                stack.enter_context(redirect_stdout(io.StringIO()))
                # No mocked loader, index reader, task reader, identity, gates,
                # record builder or append function: use the native path twice.
                self.assertEqual(hub.main(), 0)
                first = json.loads(paths["REPORT"].read_text())
                self.assertEqual(hub.main(), 0)
                second = json.loads(paths["REPORT"].read_text())
            self.assertEqual(first["absorbed_count"], 1)
            self.assertEqual(second["absorbed_count"], 0)
            self.assertEqual(second["duplicate_skips"], 1)
            records = [json.loads(line) for line in paths["STRUCTURED"].read_text().splitlines()]
            self.assertEqual(len(records), 1)
            self.assertEqual(len(paths["EQ"].read_text().splitlines()), 1)
            self.assertEqual(len(paths["MANIFEST"].read_text().splitlines()), 1)
            record = records[0]
            self.assertEqual(record["verdict"], "DEVELOPMENT_ONLY")
            self.assertFalse(record["independent_mechanism_increment"])
            self.assertEqual(record["evidence_id"], document["evidence_id"])
            self.assertEqual(record["profit_total_abs"], summary["profit_total_abs"])
            self.assertEqual(record["profit_total_pct"], summary["profit_total_pct"])
            consumed = record["development_economic_interpretation"]["cashflow"]
            self.assertEqual(consumed["totals"], cash["totals"])
            self.assertEqual(consumed["canonical_sha256"], cash["canonical_sha256"])
            canonical = module("replay_canonical", AUDIT / "source/canonical_research_evidence.py")
            projected = canonical.canonicalize_records(records)
            self.assertEqual(len(projected["records"]), 1)
            for path, before in immutable.items():
                self.assertEqual(path.read_bytes(), before)
            self.assertEqual(params, frozen_before)
            (HERE / "native_replay.json").write_text(json.dumps({
                "scope": "SYNTHETIC_BUILDER_REPLAY_NOT_PRODUCTION_EVIDENCE",
                "program_sha256": binding["program_sha256"], "frozen_task_contract_sha256": trial["sha256"],
                "first_pass_absorbed": 1, "second_pass_absorbed": 0, "second_pass_duplicate_skips": 1,
                "structured_rows": 1, "execution_quality_rows": 1, "manifest_receipts": 1,
                "canonical_execution_records": 1, "verdict": record["verdict"],
                "development_classification": record["development_classification"],
                "cashflow_status": consumed["status"], "cashflow_totals_retained": True,
                "native_profit_fields_and_evidence_id_retained": True, "input_history_unchanged": True,
                "frozen_task_parameters_unchanged": True, "independent_mechanism_increment": False,
                "raw_protected_outcomes_read": False, "remote_writes": False, "formal_acceptance": False
            }, indent=2) + "\n")


if __name__ == "__main__":
    unittest.main()
