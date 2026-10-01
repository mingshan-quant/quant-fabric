"""Builder regressions for Boole F2/F3; synthetic local data only."""
from contextlib import ExitStack, redirect_stdout
from copy import deepcopy
from decimal import Decimal, localcontext
import ast
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
MISSION = HERE.parents[2]
AUDIT = MISSION / "economic-audit"
sys.path.insert(0, str(AUDIT / "source"))
sys.path.insert(0, str(MISSION / "candidate"))
import development_economic_interpretation as dev
import evidence_index_bnb_min_backtest_absorber as hub


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


old_dev = module("pre_f2_f3_interpretation", HERE / "preimage/development_economic_interpretation.py")
with patch.dict(sys.modules, development_economic_interpretation=old_dev):
    old_hub = module("pre_f2_f3_absorber", HERE / "preimage/evidence_index_bnb_min_backtest_absorber.py")
producer = module("current_builder_cashflow", MISSION / "worker-candidate/qf_research_cashflow.py")
INPUTS = json.loads((MISSION / "independent-cashflow-check/synthetic_inputs.json").read_text())
RUNTIME = {"version": "1.1.23.104", "source_hash": "s" * 64,
           "package_hash": "p" * 64, "manifest_identity_hash": "m" * 64}


def fixture(kind="short"):
    params = deepcopy(INPUTS["params"])
    params.update(candidate_id="synthetic", task_family="asset_strategy_family_artifact_v1",
        pair="BNB/USDT:USDT", timeframe="1h", require_cashflow_worker_identity=RUNTIME,
        success_gates={"minimum_trades": 1, "minimum_slippage_stress_net": "19.5"})
    export = deepcopy(INPUTS[kind])
    native = export["strategy"]["SyntheticAccounting"]
    cash = producer.build_cashflow_evidence(export, "SyntheticAccounting", params)
    assert cash["status"] == "VALID", cash
    structured = {"strategy": "SyntheticAccounting", "pair": params["pair"], "timeframe": "1h",
        "result_file": "synthetic-backtest.zip", "profit_total_abs": str(native["profit_total_abs"]),
        "profit_total_pct": "1.23", "native_profit_fields": {"profit_total_abs": str(native["profit_total_abs"]),
            "profit_total": "0.0123", "profit_total_pct": "1.23"},
        "total_trades": native["total_trades"], "profit_factor": 2, "max_drawdown": 0.01,
        "unknown_ratio": 0, "fee_estimate": 0.1, "fee_ratio": 0.005, "fee_to_profit_ratio": 0.005,
        "trade_cashflow_evidence": cash}
    document = {"task_id": "synthetic-task", "node_id": "local-01", "evidence_id": "native-worker-id",
        "created_at": "2026-09-09T08:20:00+00:00", "pair": params["pair"], "timeframe": "1h",
        "status_ok": True, "result_status": "success", "structured_backtest_result": structured,
        "backtest_command": {"returncode": 0, "stderr": "", "stdout": ""}}
    raw = (json.dumps(document, sort_keys=True) + "\n").encode()
    index = {"task_id": document["task_id"], "node_id": document["node_id"],
        "evidence_id": "indexed-ed1-id", "evidence_type": "freqtrade_min_backtest", "stored_as": "sample.json",
        "content_sha256": hashlib.sha256(raw).hexdigest(), "timestamp": document["created_at"], "kernel_commit_seq": 11,
        "producer_attestation": {"attestation_status": "VERIFIED", "runtime_identity_match": True,
            "authenticated_scope": "node_bound", "conflicts": [],
            "lineage": {"task_id": document["task_id"], "claim_id": "claim-one", "evidence_id": "indexed-ed1-id"},
            "runtime_identity": {**{k: v for k, v in RUNTIME.items() if k != "version"}, "worker_version": RUNTIME["version"]}}}
    task = {"task_id": document["task_id"], "target_node": document["node_id"], "task_type": "freqtrade_min_backtest",
            "params": params, "claim_id": "claim-one", "_v8_commit_seq": 10, "status": "claimed"}
    return params, structured, document, raw, index, task


def records(kind="short", change=None, target=hub):
    params, structured, document, raw, index, task = fixture(kind)
    if change:
        change(params, structured)
    with patch.object(target, "research_identity", return_value={}), \
         patch.object(target, "data_continuity_evaluation", return_value={"passed": True}), \
         patch.object(target, "now_iso", return_value="2026-09-09T08:30:00+00:00"):
        return target.build_records(index, document, structured, "key", task), structured


class CustodyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.p, self.s, self.document, self.raw, self.index, self.task = fixture()
        self.path = self.root / self.index["stored_as"]
        self.path.write_bytes(self.raw)

    def load(self, index=None, task=None):
        with patch.object(hub, "INBOX", self.root):
            return hub.load_evidence(index or self.index, task or self.task)

    def test_valid_ed1_extra_lineage_fields_and_native_id_are_preserved(self):
        path, document, structured = self.load()
        self.assertEqual(structured, self.s)
        self.assertEqual(document["evidence_id"], "native-worker-id")
        self.assertEqual(document["_absorber_received_custody"]["evidence_id"], "indexed-ed1-id")
        self.assertEqual(document["_absorber_received_custody"]["attestation"], "VERIFIED_UPSTREAM_BINDING")

    def test_boole_wrong_hash_and_body_task_are_rejected(self):
        row = deepcopy(self.index); row["content_sha256"] = "0" * 64
        with patch.object(hub, "engine_execution_evaluation", side_effect=AssertionError("custody must precede interpretation")), \
             self.assertRaisesRegex(ValueError, "hash_mismatch"):
            self.load(row)
        for key in ("task_id", "node_id"):
            document = deepcopy(self.document); document[key] = "other"
            raw = json.dumps(document).encode(); self.path.write_bytes(raw)
            row = deepcopy(self.index); row["content_sha256"] = hashlib.sha256(raw).hexdigest()
            with self.assertRaisesRegex(ValueError, "lineage_mismatch"):
                self.load(row)

    def test_paths_symlinks_and_nonregular_files_rejected(self):
        for path in ("../sample.json", str(self.path), "..\\sample.json", "a/sample.json", "..", "."):
            row = dict(self.index, stored_as=path)
            with self.assertRaisesRegex(ValueError, "path_scope"):
                self.load(row)
        (self.root / "link.json").symlink_to(self.path)
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.load(dict(self.index, stored_as="link.json"))
        os.mkfifo(self.root / "pipe.json")
        with self.assertRaisesRegex(ValueError, "regular_file"):
            self.load(dict(self.index, stored_as="pipe.json"))

    def test_exact_read_buffer_is_the_single_parsed_snapshot(self):
        seen = []
        def check(raw, row, task):
            seen.append(raw)
            self.path.write_text('{"task_id":"replaced-after-read"}')
            return dev.received_body_custody(raw, row, task)
        with patch.object(hub, "received_body_custody", side_effect=check):
            _, document, structured = self.load()
        self.assertEqual(seen, [self.raw])
        self.assertEqual(document["task_id"], self.index["task_id"])
        self.assertEqual(structured, self.s)

    def test_utf8_duplicate_keys_and_nonfinite_json_fail_closed(self):
        for raw in (b'{"task_id":"a","task_id":"b"}', b'{"amount":NaN}', b'\xff'):
            self.path.write_bytes(raw)
            row = dict(self.index, content_sha256=hashlib.sha256(raw).hexdigest())
            with self.assertRaises((ValueError, UnicodeError)):
                self.load(row)

    def test_required_attestation_and_bound_fields(self):
        changes = (("attestation_status", "DECLARED"), ("runtime_identity_match", False),
                   ("authenticated_scope", "other"), ("conflicts", ["mismatch"]))
        row = deepcopy(self.index); row.pop("producer_attestation")
        with self.assertRaisesRegex(ValueError, "attestation_required"):
            self.load(row)
        for key, value in changes:
            row = deepcopy(self.index); row["producer_attestation"][key] = value
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "attestation_binding"):
                self.load(row)
        for key, value in (("task_id", "other"), ("claim_id", "other"), ("evidence_id", "other")):
            row = deepcopy(self.index); row["producer_attestation"]["lineage"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.load(row)

    def test_runtime_preclaim_and_task_target_mismatch(self):
        row = deepcopy(self.index); row["producer_attestation"]["runtime_identity"]["source_hash"] = "wrong"
        with self.assertRaisesRegex(ValueError, "runtime_identity"):
            self.load(row)
        with self.assertRaisesRegex(ValueError, "precedes_claim"):
            self.load(dict(self.index, kernel_commit_seq=10))
        with self.assertRaisesRegex(ValueError, "target_node"):
            self.load(task=dict(self.task, target_node="local-02"))

    def test_legacy_unattested_is_explicit_and_still_hash_lineage_checked(self):
        row = deepcopy(self.index); row.pop("producer_attestation")
        task = deepcopy(self.task)
        for key in ("require_trade_cashflows", "require_cashflow_worker_identity"):
            task["params"].pop(key)
        _, document, _ = self.load(row, task)
        self.assertEqual(document["_absorber_received_custody"]["attestation"], "LEGACY_NOT_PRESENT")
        row["content_sha256"] = "0" * 64
        with self.assertRaises(ValueError): self.load(row, task)

    def test_terminal_merge_retains_original_claim_sequence(self):
        path = self.root / "tasks.jsonl"
        terminal = {"task_id": self.task["task_id"], "status": "completed", "claim_id": None, "_v8_commit_seq": 12}
        path.write_text(json.dumps(self.task) + "\n" + json.dumps(terminal) + "\n")
        with patch.object(hub, "TASKS", path):
            task = hub.latest_task_rows()[self.task["task_id"]]
        self.assertEqual(task["_absorber_claims"]["claim-one"]["commit_seq"], 10)
        self.assertEqual(self.load(task=task)[1]["_absorber_received_custody"]["commit_order"], "VERIFIED")


class CostTests(unittest.TestCase):
    def test_frozen_gates_cashflow_verifier_and_branch_implementation_unchanged(self):
        for filename, allowed in (
            ("evidence_index_bnb_min_backtest_absorber.py", {"latest_task_rows", "load_evidence", "build_records", "main"}),
            ("development_economic_interpretation.py", {"interpretation", "needs_successor"})):
            old = ast.parse((HERE / "preimage" / filename).read_text())
            new = ast.parse((MISSION / "candidate" / filename).read_text())
            functions = {node.name: ast.dump(node, include_attributes=False) for node in new.body if isinstance(node, ast.FunctionDef)}
            for node in old.body:
                if isinstance(node, ast.FunctionDef) and node.name not in allowed:
                    self.assertEqual(ast.dump(node, include_attributes=False), functions[node.name], node.name)

    def test_boole_funded_short_corrects_actual_gate_not_thresholds(self):
        (old, _), _ = records(target=old_hub)
        (new, eq), structured = records()
        self.assertEqual(old["slippage_stress_net"], 19.72)
        self.assertTrue(old["candidate_gate"]["checks"]["slippage_stress_net"])
        self.assertEqual(new["slippage_stress_net"], "19.44")
        self.assertEqual(new["preregistered_stress_net"], "18.85")
        self.assertEqual(new["baseline_net_after_slippage"], "19.44")
        self.assertEqual(new["actual_fee_total"], "0.38")
        self.assertFalse(new["candidate_gate"]["checks"]["slippage_stress_net"])
        self.assertEqual(new["candidate_gate"]["gates"], old["candidate_gate"]["gates"])
        self.assertEqual(new["legacy_cost_diagnostics"]["candidate_gate"], old["candidate_gate"])
        self.assertEqual(new["fee_estimate"], 0.1)
        self.assertEqual(new["estimated_gross_before_fee"], "20.2")
        self.assertEqual(new["profit_total_abs"], "19.82")
        self.assertEqual(new["structured_backtest_result"], structured)
        interpretation = new["development_economic_interpretation"]
        self.assertNotIn("criteria_checks_unchanged", interpretation)
        self.assertEqual(interpretation["legacy_criteria_checks"], old["candidate_gate"])
        self.assertEqual(interpretation["actual_notional_costs"]["candidate_gate"], new["candidate_gate"])
        self.assertFalse(interpretation["formal_acceptance"])
        self.assertEqual(eq["slippage_stress_net"], "19.44")

    def test_long_and_zero_cashflows_keep_native_profit_and_sample_class(self):
        (long, _), _ = records("long")
        self.assertEqual(long["actual_fee_total"], "0.42")
        self.assertEqual(long["profit_total_abs"], "19.38")
        self.assertEqual(long["slippage_stress_net"], "18.96")
        self.assertEqual(long["preregistered_stress_net"], "18.31")
        (zero, _), _ = records("zero")
        self.assertEqual(zero["verdict"], "NO_TRADES")
        self.assertEqual(zero["actual_fee_total"], "0")
        self.assertEqual(zero["slippage_stress_net"], "0")

    def test_decimal_gate_equality_precision_and_context(self):
        for threshold, passes in (("19.44", False), ("19.439999999999999999999", True), ("19.440000000000000000001", False)):
            def change(p, s): p["success_gates"]["minimum_slippage_stress_net"] = threshold
            with localcontext() as context:
                context.prec = 6
                (new, _), _ = records(change=change)
            self.assertEqual(new["candidate_gate"]["checks"]["slippage_stress_net"], passes)

    def test_repair_does_not_switch_gate_to_preregistered_cost_scenario(self):
        def change(p, s): p["success_gates"]["minimum_slippage_stress_net"] = "19.0"
        (new, _), _ = records(change=change)
        self.assertTrue(new["candidate_gate"]["checks"]["slippage_stress_net"])
        self.assertEqual(new["slippage_stress_net"], "19.44")
        self.assertEqual(new["preregistered_stress_net"], "18.85")

    def test_invalid_cashflow_cannot_fallback_to_legacy_success(self):
        def change(p, s): s["trade_cashflow_evidence"]["totals"]["fees"] = "0"
        (new, _), _ = records(change=change)
        self.assertIsNone(new["slippage_stress_net"])
        self.assertIsNone(new["actual_fee_total"])
        self.assertEqual(new["verdict"], "INCONCLUSIVE_CASHFLOW_EVIDENCE")
        self.assertFalse(new["candidate_gate"]["checks"]["slippage_stress_net"])
        self.assertTrue(new["legacy_cost_diagnostics"]["candidate_gate"]["checks"]["slippage_stress_net"])

    def test_nonresearch_protected_and_unrequested_outputs_unchanged(self):
        for values in ({"research_only": False}, {"candidate_stage": "oos_validation"},
                       {"require_trade_cashflows": False}, {"forward_timerange": "synthetic-protected"}):
            def change(p, s): p.update(values)
            self.assertEqual(records(change=change)[0], records(change=change, target=old_hub)[0])

    def test_v1_interpretation_gets_one_cost_successor_only(self):
        (old, _), _ = records(target=old_hub)
        (new, _), _ = records()
        index = fixture()[4]
        self.assertTrue(dev.needs_successor(old, new, index))
        self.assertFalse(dev.needs_successor(new, new, index))
        self.assertFalse(dev.needs_successor(old, new, dict(index, content_sha256="0" * 64)))

    def test_no_success_gates_does_not_invent_economic_criteria(self):
        def change(p, s): p.pop("success_gates")
        (new, _), _ = records(change=change)
        self.assertIsNone(new["candidate_gate"])
        self.assertEqual(new["slippage_stress_net"], "19.44")
        self.assertIsNone(new["actual_notional_costs"]["candidate_gate"])


class NativeReplayTests(unittest.TestCase):
    def test_native_absorber_appends_cost_successor_once_and_preserves_history(self):
        p, s, document, raw, index, claim = fixture()
        with tempfile.TemporaryDirectory(dir=HERE) as directory:
            root = Path(directory)
            paths = {"ROOT": root, "LEDGERS": root / "14_ledgers", "REPORTS": root / "04_reports", "INBOX": root / "03_evidence/inbox"}
            for name in ("EVIDENCE_INDEX", "TASKS", "STRUCTURED", "EQ", "MANIFEST", "SELF_AUDIT", "FAILURES"):
                paths[name] = paths["LEDGERS"] / getattr(hub, name).name
            paths["REPORT"] = paths["REPORTS"] / hub.REPORT.name
            for name in ("LEDGERS", "REPORTS", "INBOX"): paths[name].mkdir(parents=True)
            body = paths["INBOX"] / index["stored_as"]; body.write_bytes(raw)
            paths["EVIDENCE_INDEX"].write_text(json.dumps(index) + "\n")
            terminal = {"task_id": claim["task_id"], "status": "completed", "claim_id": None, "_v8_commit_seq": 12}
            paths["TASKS"].write_text(json.dumps(claim) + "\n" + json.dumps(terminal) + "\n")
            immutable = {f: f.read_bytes() for f in (body, paths["EVIDENCE_INDEX"], paths["TASKS"])}
            with ExitStack() as stack:
                for target in (old_hub, hub):
                    for name, value in paths.items(): stack.enter_context(patch.object(target, name, value))
                stack.enter_context(redirect_stdout(io.StringIO()))
                self.assertEqual(old_hub.main(), 0)
                original = paths["STRUCTURED"].read_bytes()
                self.assertEqual(hub.main(), 0)
                first = json.loads(paths["REPORT"].read_text())
                self.assertEqual(hub.main(), 0)
                second = json.loads(paths["REPORT"].read_text())
            self.assertEqual(first["absorbed_count"], 1)
            self.assertEqual(second["absorbed_count"], 0)
            self.assertEqual(second["duplicate_skips"], 1)
            self.assertTrue(paths["STRUCTURED"].read_bytes().startswith(original))
            rows = [json.loads(line) for line in paths["STRUCTURED"].read_text().splitlines()]
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[1]["content_sha256"], rows[0]["content_sha256"])
            self.assertEqual(rows[1]["timestamp"], rows[0]["timestamp"])
            self.assertEqual(rows[1]["evidence_id"], "indexed-ed1-id")
            self.assertEqual(rows[1]["received_evidence_custody"]["claim_id"], "claim-one")
            self.assertEqual(rows[1]["slippage_stress_net"], "19.44")
            self.assertEqual(rows[1]["preregistered_stress_net"], "18.85")
            self.assertEqual(rows[1]["supersedes_bnb_min_backtest_absorption_key"], rows[0]["bnb_min_backtest_absorption_key"])
            canonical = module("f2_f3_canonical", AUDIT / "source/canonical_research_evidence.py")
            self.assertEqual(len(canonical.canonicalize_records(rows)["records"]), 1)
            for path, before in immutable.items(): self.assertEqual(path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
