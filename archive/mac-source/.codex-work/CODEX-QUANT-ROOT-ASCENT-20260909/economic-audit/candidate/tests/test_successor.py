"""Synthetic Builder checks. No real ledgers, protected outcomes, or testbench."""
import ast
from contextlib import ExitStack, redirect_stdout
from copy import deepcopy
from decimal import Decimal, localcontext
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
AUDIT = HERE.parent
MISSION = AUDIT.parent
CONSUMERS = Path(os.environ.get("QF_CONSUMER_SOURCE_DIR", str(HERE / "patched")))
sys.path.insert(0, str(AUDIT / "source"))
sys.path.insert(0, str(CONSUMERS))
import development_economic_interpretation as dev


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


hub = module("candidate_absorber", CONSUMERS / "evidence_index_bnb_min_backtest_absorber.py")
old_hub = module("baseline_absorber", HERE / "base/evidence_index_bnb_min_backtest_absorber.py")
controller = module("candidate_controller", CONSUMERS / "research_program_controller.py")
producer = module("existing_cashflow_producer", MISSION / "worker-candidate/qf_research_cashflow.py")


def params(cash=False):
    p = {"candidate_stage": "discovery", "research_only": True, "live_forbidden": True,
         "candidate_id": "synthetic_candidate", "pair": "BNB/USDT:USDT", "timeframe": "1h",
         "task_family": "asset_strategy_family_artifact_v1", "stake_amount": 100,
         "fee": 0.0005, "slippage_assumption": 0.0005,
         "success_gates": {"minimum_trades": 20, "minimum_net_pnl": 0,
             "minimum_profit_factor": 1.05, "minimum_slippage_stress_net": 0,
             "maximum_drawdown": 0.15, "maximum_unknown_exit_ratio": 0.05}}
    if cash:
        p.update(json.loads((MISSION / "worker-candidate/cashflow_task_params.example.json").read_text()))
        p["cashflow_evidence_contract"]["preregistered_stress"]["registration_id"] = "SYNTHETIC_CONTROL_ONLY"
        p["evidence_authority_class"] = dev.SAMPLE_CLASS
    return p


def structured(count=20, net=5):
    return {"strategy": "Synthetic", "total_trades": count, "profit_total_abs": net,
            "profit_total_pct": 0.01, "profit_factor": 2 if Decimal(str(net)) > 0 else 0.5,
            "max_drawdown": 0.01, "unknown_ratio": 0, "fee_estimate": 0.1,
            "result_file": "synthetic-backtest.zip", "timeframe": "1h"}


def cash_fixture(count=20, short=False, close="110", funding="0.2", with_export=False):
    p = params(True)
    trades = []
    total = Decimal(0)
    for n in range(count):
        entry, exit_time = 1700000000000 + n * 4000000, 1700003600000 + n * 4000000
        gross = (Decimal(100) - Decimal(close)) if short else (Decimal(close) - Decimal(100))
        native = gross - (Decimal(100) + Decimal(close)) * Decimal("0.0005") + Decimal(funding)
        total += native
        sides = ("sell", "buy") if short else ("buy", "sell")
        trades.append({"is_open": False, "is_short": short, "pair": "BNB/USDT:USDT",
            "amount": "1", "open_rate": "100", "close_rate": close, "leverage": "1",
            "stake_amount": "100", "open_timestamp": entry, "close_timestamp": exit_time,
            "fee_open": "0.0005", "fee_close": "0.0005", "funding_fees": funding,
            "profit_abs": str(native), "exit_reason": "exit_signal",
            "orders": [{"ft_is_entry": is_entry, "ft_order_side": side, "amount": "1",
                        "safe_price": price, "order_filled_timestamp": stamp}
                       for is_entry, side, price, stamp in ((True, sides[0], "100", entry),
                                                           (False, sides[1], close, exit_time))]})
    export = {"strategy": {"Synthetic": {"trading_mode": "futures", "stake_currency": "USDT",
        "total_trades": count, "profit_total_abs": str(total), "trades": trades}}}
    report = producer.build_cashflow_evidence(export, "Synthetic", p)
    assert report["status"] == "VALID", report.get("errors")
    s = structured(count, str(total))
    s["trade_cashflow_evidence"] = report
    return (p, s, export) if with_export else (p, s)


INDEX = {"task_id": "synthetic-task", "node_id": "local-01", "evidence_id": "native-evidence-id",
         "stored_as": "synthetic.json", "content_sha256": "a" * 64, "timestamp": "2026-09-09T00:00:00+00:00"}
DOCUMENT = {"task_id": "synthetic-task", "node_id": "local-01", "evidence_id": "native-document-id",
            "created_at": "2026-09-09T00:00:00+00:00", "status_ok": True, "result_status": "success"}


def build(s, p=None, target=hub, continuity=True):
    p = p or params()
    with patch.object(target, "now_iso", return_value="2026-09-09T01:00:00+00:00"), \
         patch.object(target, "research_identity", return_value={}), \
         patch.object(target, "data_continuity_evaluation", return_value={"passed": continuity}):
        return target.build_records(deepcopy(INDEX), deepcopy(DOCUMENT), deepcopy(s), "original-key", {"params": deepcopy(p)})


class VerdictSuccessorTests(unittest.TestCase):
    def test_zero_trade_overwrite_fixed_only_in_successor(self):
        s = structured(0, 0)
        old, _ = build(s, target=old_hub)
        new, _ = build(s)
        self.assertEqual(old["verdict"], "NEGATIVE")
        self.assertEqual(new["verdict"], "NO_TRADES")
        self.assertEqual(new["legacy_projected_verdict"], "NEGATIVE")
        self.assertEqual(new["candidate_gate"], old["candidate_gate"])
        self.assertFalse(new["candidate_gate_passed"])
        self.assertEqual(new["development_classification"], "DEVELOPMENT_NO_SAMPLE")

    def test_thin_positive_preserves_original_direct_verdict_and_criteria(self):
        s = structured(2, 5)
        old, _ = build(s, target=old_hub)
        new, _ = build(s)
        self.assertEqual(new["verdict"], "INCONCLUSIVE_THIN_SAMPLE")
        self.assertEqual(new["candidate_gate"], old["candidate_gate"])
        self.assertEqual(new["candidate_gate"]["failed_checks"], ["sample_thickness"])
        self.assertTrue(dev.needs_successor(old, new, INDEX))

    def test_negative_thin_criterion_is_not_rewritten(self):
        old, _ = build(structured(2, -5), target=old_hub)
        new, _ = build(structured(2, -5))
        self.assertEqual(new["verdict"], old["verdict"])
        self.assertEqual(new["development_classification"], "DEVELOPMENT_THIN_SAMPLE")
        self.assertFalse(dev.needs_successor(old, new, INDEX))

    def test_missing_is_not_synthetic_zero_sample(self):
        s = structured()
        del s["total_trades"]
        new, _ = build(s)
        self.assertEqual(new["verdict"], "INCONCLUSIVE_MISSING_METRICS")
        self.assertIsNone(new["total_trades"])
        self.assertEqual(new["development_classification"], "DEVELOPMENT_MISSING")

    def test_continuity_still_precedes_sample(self):
        for count in (0, 2, 20):
            new, _ = build(structured(count), continuity=False)
            self.assertEqual(new["verdict"], "INCONCLUSIVE_DATA_CONTINUITY")

    def test_protected_nonresearch_and_unaffected_outputs_identical(self):
        for change in ({"candidate_stage": "oos_validation"}, {"candidate_stage": "forward"},
                       {"research_only": False}, {"oos_timerange": "sealed"}):
            p = params(); p.update(change)
            for count in (0, 2, 20):
                self.assertEqual(build(structured(count), p), build(structured(count), p, old_hub))

    def test_native_fields_evidence_identity_and_criteria_retained(self):
        s = structured(2, 5)
        before = deepcopy(s)
        new, _ = build(s)
        self.assertEqual(s, before)
        self.assertEqual(new["structured_backtest_result"], s)
        for key in ("profit_total_abs", "profit_total_pct", "fee_estimate"):
            self.assertEqual(new[key], s[key])
        self.assertEqual(new["evidence_id"], INDEX["evidence_id"])
        self.assertEqual(new["content_sha256"], INDEX["content_sha256"])
        interp = new["development_economic_interpretation"]
        self.assertEqual(interp["source_document_evidence_id"], DOCUMENT["evidence_id"])
        self.assertFalse(interp["formal_acceptance"])

    def test_percentage_successor_is_additive_and_native_provenance_required(self):
        s = structured()
        old, _ = build(s, target=old_hub)
        unknown, _ = build(s)
        self.assertIsNone(unknown["interpreted_profit_total_pct"])
        self.assertFalse(dev.needs_successor(old, unknown, INDEX))
        s["native_profit_fields"] = {"profit_total_abs": 5, "profit_total": 0.01}
        new, _ = build(s)
        self.assertEqual(new["profit_total_pct"], 0.01)
        self.assertEqual(new["interpreted_profit_total_pct"], "1")
        self.assertTrue(dev.needs_successor(old, new, INDEX))
        self.assertFalse(dev.needs_successor(old, new, dict(INDEX, content_sha256="b" * 64)))

    def test_percentage_native_explicit_zero_and_invalid(self):
        self.assertEqual(dev.interpreted_percentage({"native_profit_fields":
            {"profit_total_pct": 0, "profit_total": 0.5}})["value"], "0")
        self.assertEqual(dev.interpreted_percentage({"native_profit_fields":
            {"profit_total": "NaN"}})["status"], "INVALID_NATIVE_SOURCE")

    def test_append_only_main_path_is_idempotent_and_same_execution(self):
        s, p = structured(2, 5), params()
        previous_s, previous_eq = build(s, p, old_hub)
        previous_before = deepcopy(previous_s)
        records = {hub.STRUCTURED: [previous_s], hub.EQ: [previous_eq]}
        with ExitStack() as stack:
            stack.enter_context(patch.object(hub, "existing_keys", return_value=tuple(set() for _ in range(6))))
            stack.enter_context(patch.object(hub, "latest_eq_records_by_task", side_effect=lambda: {INDEX["task_id"]: records[hub.EQ][-1]}))
            stack.enter_context(patch.object(hub, "latest_task_rows", return_value={INDEX["task_id"]: {"params": p}}))
            stack.enter_context(patch.object(hub, "latest_index_rows", return_value=[deepcopy(INDEX)]))
            stack.enter_context(patch.object(hub, "missing_evidence_skip_reason", return_value=""))
            stack.enter_context(patch.object(hub, "load_evidence", return_value=(Path("synthetic.json"), DOCUMENT, s)))
            stack.enter_context(patch.object(hub, "data_continuity_evaluation", return_value={"passed": True}))
            stack.enter_context(patch.object(hub, "research_identity", return_value={}))
            stack.enter_context(patch.object(hub, "append_jsonl", side_effect=lambda path, record: records.setdefault(path, []).append(deepcopy(record))))
            stack.enter_context(patch.object(hub, "atomic_json"))
            stack.enter_context(redirect_stdout(io.StringIO()))
            self.assertEqual(hub.main(), 0)
            self.assertEqual(hub.main(), 0)
        self.assertEqual(len(records[hub.STRUCTURED]), 2)
        self.assertEqual(previous_s, previous_before)
        successor = records[hub.STRUCTURED][-1]
        self.assertEqual(successor["supersedes_bnb_min_backtest_absorption_key"], "original-key")
        self.assertEqual(successor["timestamp"], previous_s["timestamp"])
        self.assertEqual(successor["content_sha256"], previous_s["content_sha256"])
        canonical = module("reference_canonical", AUDIT / "source/canonical_research_evidence.py")
        projected = canonical.canonicalize_records(records[hub.STRUCTURED])
        self.assertEqual(len(projected["records"]), 1)
        self.assertEqual(projected["records"][0]["verdict"], "INCONCLUSIVE_THIN_SAMPLE")


class CashflowConsumersTests(unittest.TestCase):
    def test_actual_producer_long_short_zero_interoperability(self):
        for count, short, close in ((20, False, "110"), (20, True, "90"), (0, False, "100")):
            p, s = cash_fixture(count, short, close)
            before = deepcopy(s)
            summary = dev.validated_cashflow(s, p)
            self.assertEqual(summary["status"], "VALID")
            self.assertEqual(summary["totals"], s["trade_cashflow_evidence"]["totals"])
            self.assertEqual(s, before)

    def test_hub_consumes_cost_totals_without_overwriting_native_or_frozen_gates(self):
        p, s = cash_fixture()
        old, _ = build(s, p, old_hub)
        new, _ = build(s, p)
        self.assertEqual(new["verdict"], "DEVELOPMENT_ONLY")
        self.assertEqual(new["development_classification"], "DEVELOPMENT_VALID_CASHFLOW")
        self.assertEqual(new["candidate_gate"], old["candidate_gate"])
        self.assertEqual(new["slippage_stress_net"], old["slippage_stress_net"])
        self.assertEqual(new["profit_total_abs"], s["profit_total_abs"])
        self.assertEqual(new["structured_backtest_result"], s)
        cash = new["development_economic_interpretation"]["cashflow"]
        self.assertEqual(cash["totals"], s["trade_cashflow_evidence"]["totals"])
        self.assertFalse(new["independent_mechanism_increment"])
        self.assertEqual(new["verified_positive"], 0)
        self.assertEqual(new["forward_candidate"], 0)
        self.assertEqual(new["live_small_readiness"], "NOT_READY")

    def test_invalid_status_missing_totals_and_native_mismatch_fail_closed(self):
        for mutation, resign in ((lambda c: c.update(status="UNKNOWN"), False),
                                  (lambda c: c.update(complete=False), False),
                                  (lambda c: c.pop("totals"), True),
                                  (lambda c: c["totals"].update(fees="NaN"), True),
                                  (lambda c: c["totals"].update(fees="-1"), True),
                                  (lambda c: c["totals"].update(native_profit_abs="999"), True),
                                  (lambda c: c["totals"].update(net_after_slippage="999"), True),
                                  (lambda c: c["count"].update(emitted=19), True),
                                  (lambda c: c.update(independent_acceptance=True), True)):
            p, s = cash_fixture()
            cash = s["trade_cashflow_evidence"]
            mutation(cash)
            if resign:
                cash["canonical_sha256"] = dev.digest({k: v for k, v in cash.items() if k != "canonical_sha256"})
            new, _ = build(s, p)
            self.assertEqual(new["verdict"], "INCONCLUSIVE_CASHFLOW_EVIDENCE")
            self.assertEqual(new["development_classification"], "DEVELOPMENT_CASHFLOW_INCONCLUSIVE")
            self.assertIsNone(controller.evidence_outcome(dict(DOCUMENT, structured_backtest_result=s), p))

    def test_no_legacy_stake_funding_estimate_fallback(self):
        p, s = cash_fixture()
        del s["trade_cashflow_evidence"]
        s.update(funding_cost_estimate=0, slippage_cost_estimate=0, fee_estimate=0)
        new, _ = build(s, p)
        self.assertEqual(new["verdict"], "INCONCLUSIVE_CASHFLOW_EVIDENCE")

    def test_contract_costs_cannot_be_changed_by_consumer(self):
        p, s = cash_fixture()
        p["fee"] = 0
        with self.assertRaisesRegex(ValueError, "task_fee_mismatch"):
            dev.validated_cashflow(s, p)
        p, s = cash_fixture()
        p["cashflow_evidence_contract"]["slippage"]["open_rate"] = "0"
        with self.assertRaisesRegex(ValueError, "task_contract_mismatch"):
            dev.validated_cashflow(s, p)

    def test_controller_reads_valid_cashflow_and_keeps_existing_branch_rule(self):
        for close, expected in (("110", "PRICE_RISK_DOMINATES"), ("100", "COST_OR_CARRY_DOMINATES")):
            p, s = cash_fixture(close=close)
            evidence = dict(DOCUMENT, structured_backtest_result=s)
            cash = controller.evidence_outcome(evidence, p)
            self.assertEqual(cash, s["trade_cashflow_evidence"])
            self.assertEqual(controller.branch_class(cash), expected)
            p["candidate_stage"] = "oos_validation"
            self.assertIsNone(controller.evidence_outcome(evidence, p))

    def test_decimal_context_does_not_change_branch(self):
        p, s = cash_fixture()
        with localcontext() as ctx:
            ctx.prec = 2
            self.assertEqual(controller.branch_class(s["trade_cashflow_evidence"]), "PRICE_RISK_DOMINATES")

    def test_existing_branch_equality_and_sub_float_precision(self):
        for funding, expected in (("9.79", "COST_OR_CARRY_DOMINATES"),
                                  ("9.789999999999999999999", "PRICE_RISK_DOMINATES")):
            _, s = cash_fixture(count=1, funding=funding)
            self.assertEqual(controller.branch_class(s["trade_cashflow_evidence"]), expected)

    def test_program_runtime_consumes_classification_and_evidence_id(self):
        p, s = cash_fixture()
        p.update(research_program_id="synthetic-program", research_program_trial_id="synthetic-trial")
        identity = {"version": "1.1.23.103", "package_hash": "b" * 64,
                    "source_hash": "c" * 64, "manifest_identity_hash": "d" * 64}
        artifact = {"research_identity": {"synthetic": True}, "artifact_id": "synthetic-artifact",
                    "artifact_version": "v1", "bundle_sha256": "e" * 64, "manifest_sha256": "f" * 64}
        p.update(require_cashflow_worker_identity=identity, strategy_class="Synthetic",
                 research_input_artifact=artifact, execution_contract_sha256="1" * 64,
                 timerange="20000101-20000102")
        task = {"task_id": INDEX["task_id"], "params": p, "claim_id": "synthetic-claim", "_v8_commit_seq": 1}
        row = dict(INDEX, evidence_type="freqtrade_min_backtest", kernel_commit_seq=7)
        row["producer_attestation"] = {"attestation_status": "VERIFIED", "runtime_identity_match": True,
            "authenticated_scope": "node_bound", "conflicts": [],
            "lineage": {"task_id": INDEX["task_id"], "claim_id": "synthetic-claim"},
            "runtime_identity": dict(identity, worker_version=identity["version"])}
        evidence = dict(DOCUMENT, structured_backtest_result=s, research_input_artifact=dict(artifact, ok=True),
            deterministic_validator_metadata={"runtime_audit_valid": True, "execution_contract_sha256": "1" * 64},
            timerange=p["timerange"], external_fetch_allowed=False)
        with patch.object(controller, "canonical_program_rows", return_value=([task], [row])), \
             patch.object(controller, "resolve", return_value=Path("synthetic.json")), \
             patch.object(controller, "file_sha", return_value=INDEX["content_sha256"]), \
             patch.object(controller, "load", return_value=evidence), \
             patch.object(controller, "select_trial", return_value={"status": "WAIT"}):
            selection, refs = controller.program_runtime({"program_id": "synthetic-program"})
            row["producer_attestation"]["authenticated_scope"] = "untrusted"
            with self.assertRaisesRegex(ValueError, "authenticated_claim_binding"):
                controller.program_runtime({"program_id": "synthetic-program"})
        self.assertEqual(selection["status"], "WAIT")
        ref = refs["synthetic-trial"]
        self.assertEqual(ref["evidence_id"], INDEX["evidence_id"])
        self.assertEqual(ref["development_interpretation"]["cashflow"]["totals"], s["trade_cashflow_evidence"]["totals"])
        self.assertFalse(ref["development_interpretation"]["formal_acceptance"])

    def test_protected_program_rejected_before_any_result_read(self):
        p = params(True); p.update(candidate_stage="oos_validation", research_program_id="p", research_program_trial_id="t")
        with patch.object(controller, "canonical_program_rows", return_value=([
             {"task_id": INDEX["task_id"], "params": p}], [dict(INDEX, evidence_type="freqtrade_min_backtest")])), \
             patch.object(controller, "resolve", side_effect=AssertionError("must not read")):
            with self.assertRaisesRegex(ValueError, "not_development_scope"):
                controller.program_runtime({"program_id": "p"})


class WorkerPercentagePatchTests(unittest.TestCase):
    def full_extraction(self, filename, export, p):
        tree = ast.parse((HERE / filename).read_text())
        names = {"_float_or", "_futures_risk_evidence", "_extract_backtest_metrics"}
        nodes = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in names]
        for n in nodes:
            n.decorator_list = []
        namespace = {"Path": Path, "file_hash": lambda p: "synthetic-no-file"}
        exec(compile(ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[])), filename, "exec"), namespace)
        harness = types.SimpleNamespace()
        harness._extract_exit_summary_item = lambda item: ("exit_signal", item.get("count", 0), "synthetic")
        harness._extract_exit_reason_from_trade = lambda item: ("exit_signal", "synthetic")
        harness._recover_exit_reason_counts_from_stdout = lambda text: ({}, {})
        harness._normalize_market_type = lambda params, pairs: "futures"
        harness._futures_risk_evidence = types.MethodType(namespace["_futures_risk_evidence"], harness)
        with patch.dict(sys.modules, {"qf_research_cashflow": producer}):
            return namespace["_extract_backtest_metrics"](harness, export, "Synthetic", "BNB/USDT:USDT",
                "1h", "20000101-20000102", None, {"stdout": "", "stderr": ""}, p)

    def test_full_worker_extractor_preserves_native_and_cashflow_evidence(self):
        p, _, export = cash_fixture(with_export=True)
        export["strategy"]["Synthetic"]["profit_total"] = "0.01"
        snapshot = deepcopy(export)
        old = self.full_extraction("base/local_worker_client.py", export, p)
        new = self.full_extraction("patched/local_worker_client.py", export, p)
        changed = {k for k in old.keys() | new.keys() if old.get(k) != new.get(k)}
        self.assertEqual(changed, {"profit_total_pct", "profit_total_pct_semantics_version", "native_profit_fields"})
        self.assertEqual(new["native_profit_fields"], {"profit_total_abs": export["strategy"]["Synthetic"]["profit_total_abs"], "profit_total": "0.01"})
        self.assertEqual(export, snapshot)
        self.assertEqual(new["trade_cashflow_evidence"]["canonical_sha256"], old["trade_cashflow_evidence"]["canonical_sha256"])
        self.assertEqual(dev.validated_cashflow(new, p)["status"], "VALID")

    def extraction(self, filename, strategy):
        tree = ast.parse((HERE / filename).read_text())
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and any(
            isinstance(m, ast.FunctionDef) and m.name == "_extract_backtest_metrics" for m in n.body))
        function = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "_extract_backtest_metrics")
        # Execute the exact source assignment block, without importing Worker I/O.
        selected = []
        started = False
        for statement in function.body:
            target = statement.targets[0].id if isinstance(statement, ast.Assign) and isinstance(statement.targets[0], ast.Name) else None
            if target == "profit_total_abs":
                started = True
            if started:
                selected.append(statement)
            if target == "profit_total_pct":
                break
        namespace = {"strategy_data": deepcopy(strategy)}
        exec(compile(ast.Module(body=selected, type_ignores=[]), filename, "exec"), namespace)
        return namespace

    def test_ratio_fallback_fixed_and_native_explicit_percent_unchanged(self):
        s = {"profit_total_abs": 7, "profit_total": 0.01}
        self.assertEqual(self.extraction("base/local_worker_client.py", s)["profit_total_pct"], 0.01)
        result = self.extraction("patched/local_worker_client.py", s)
        self.assertEqual(result["profit_total_pct"], 1)
        self.assertEqual(result["profit_total_abs"], 7)
        for pct in (0, -0.3, 1.2):
            explicit = dict(s, profit_total_pct=pct)
            self.assertEqual(self.extraction("patched/local_worker_client.py", explicit)["profit_total_pct"], pct)

    def test_native_profit_source_capture_exists_in_real_extractor(self):
        source = (HERE / "patched/local_worker_client.py").read_text()
        tree = ast.parse(source)
        fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_extract_backtest_metrics")
        literals = {n.value for n in ast.walk(fn) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
        self.assertIn("native_profit_fields", literals)
        self.assertIn(dev.PERCENT_VERSION, literals)

    def test_patch_function_scope_and_frozen_criteria_unchanged(self):
        allowed = {
            "local_worker_client.py": {"_extract_backtest_metrics"},
            "evidence_index_bnb_min_backtest_absorber.py": {"build_records", "main"},
            "research_program_controller.py": {"evidence_outcome", "branch_class", "program_runtime"},
        }
        for name, expected in allowed.items():
            versions = []
            for directory in ("base", "patched"):
                tree = ast.parse((HERE / directory / name).read_text())
                versions.append({node.name: ast.dump(node, include_attributes=False)
                                 for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)})
            changed = {k for k in versions[0].keys() | versions[1].keys() if versions[0].get(k) != versions[1].get(k)}
            self.assertEqual(changed, expected, name)


if __name__ == "__main__":
    unittest.main()
