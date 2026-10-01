"""Independent local boundary tests. No Hub, dispatch, model, or acceptance.

Actual candidate functions, file hash checks and readonly canonical SQL run.
Economics interpretation and external recovery outputs are explicit test doubles.
"""
import ast
import copy
import hashlib
import importlib.util
import io
import json
import pathlib
import sqlite3
import sys
import tempfile
import time
import types
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

HERE = pathlib.Path(__file__).resolve().parent
R5 = HERE.parent
D74 = R5.parent
BASE = D74.parent
FRESH = BASE / "fresh-source/10_scripts"
PINS = {
    R5 / "candidate/research_program_controller.py": "b7cd1fabdc23726f609fb8a08ff4d2ba04b875ce286176015a5aed35fa36aec7",
    R5 / "candidate/research_development_supply.py": "2f3d49381175608017265cdea7eb302de0b1faf73abc097ba61bc9fc1b946043",
    FRESH / "research_program_controller.py": "7f309778ea396292e6e9a6c18642483ebe2c609158983be52b549dcb66d523ae",
}
OBSERVATIONS = []


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pincheck():
    for path, digest in PINS.items():
        assert sha(path) == digest, str(path)


def load_functions(path, name, keep_project=()):
    tree = ast.parse(path.read_bytes())
    standard = {"__future__", "contextlib", "datetime", "pathlib"}
    tree.body = [node for node in tree.body if not isinstance(node, ast.ImportFrom)
                 or node.module in standard or node.module in keep_project]
    module = types.ModuleType(name)
    module.__file__ = str(path)
    sys.modules[name] = module
    exec(compile(tree, str(path), "exec"), module.__dict__)
    return module


pincheck()
C = load_functions(R5 / "candidate/research_program_controller.py", "research_program_controller")
OLD = load_functions(FRESH / "research_program_controller.py", "independent_old_controller")
spec = importlib.util.spec_from_file_location("research_development_supply_contract",
                                              FRESH / "research_development_supply_contract.py")
CONTRACT = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = CONTRACT
spec.loader.exec_module(CONTRACT)
S = load_functions(R5 / "candidate/research_development_supply.py", "independent_supply",
                   ("research_development_supply_contract",))
OS = load_functions(D74 / "governance/candidate/10_scripts/research_development_supply.py",
                    "independent_old_supply", ("research_development_supply_contract",))
PAIRED = types.ModuleType("paired_research_contract")
PAIRED.deadline_check = lambda deadline: max(.001, deadline - time.monotonic())
PAIRED.select_existing = lambda *args: None
NORMAL = types.ModuleType("normal_run_recovered_consumer")
NORMAL.eligible = lambda *args: False
NORMAL.recovered_outcome = lambda *args, **kwargs: None
EXPORT = types.ModuleType("original_export_consumer")
EXPORT.recovered_outcome = lambda *args: None
REVIEW = types.ModuleType("research_program_review")
REVIEW.reviewed_termination = lambda *args, **kwargs: None
for module in (PAIRED, NORMAL, EXPORT, REVIEW):
    sys.modules[module.__name__] = module
for module in (C, OLD):
    module.pre_execution_transport_failure = lambda ev: ev.get("transport_failure") is True
    module.pre_execution_local_materialization_failure = lambda ev: False
    module.legacy_indicator_failure = lambda raw: False
    module.development_scope = lambda p: p.get("research_only") is True and not p.get("oos_timerange")
    module.evidence_outcome = lambda ev, params: ev.get("test_cash") if ev.get("status_ok") else None
    module.branch_class = lambda cash: "PRICE_RISK_DOMINATES"
    module.interpretation = lambda *args: {"test_double": True, "formal_acceptance": False}


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="independent-fixture-", dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.root = pathlib.Path(self.temp.name).resolve()
        for name in ("14_ledgers", "03_evidence/inbox", "09_configs", "programs"):
            (self.root / name).mkdir(parents=True)
        self.program = {
            "schema_version": C.SCHEMA, "program_id": "history-case", "owner_contract": "original-owner",
            "expires_at": "2020-01-01T00:00:00Z", "research_only": True, "no_real_funds": True,
            "no_automatic_promotion": True, "sample_class": S.SAMPLE,
            "budget": {"max_executions": 2, "max_task_seconds": 120},
            "review_consumer": "retained-review", "trials": [],
        }
        for n in (1, 2):
            path = self.root / ("programs/contract%d.json" % n)
            self.write(path, {"execution_contract": {"features": [], "threshold": n}})
            self.program["trials"].append({
                "trial_id": "trial%d" % n, "experiment_kind": "MECHANISM",
                "research_identity": {k: k + str(n) for k in (
                    "mechanism", "information_source", "intervention", "window", "cost_model")},
                "independent_mechanism_increment": False,
                "strategy_contract_path": str(path.relative_to(self.root)),
                "strategy_contract_sha256": sha(path),
            })
        self.program_path = self.root / "programs/program.json"
        self.sync_program()
        params = {
            "research_program_id": self.program["program_id"], "research_program_trial_id": "trial1",
            "research_program_sha256": C.digest(self.program),
            "research_semantic_sha256": C.digest(self.program["trials"][0]["research_identity"]),
            "research_only": True, "strategy_class": "TestStrategy",
            "cashflow_evidence_contract": {"fee": 1},
            "require_cashflow_worker_identity": {"version": "1.2.3", "package_hash": "package",
                "source_hash": "source", "manifest_identity_hash": "manifest"},
            "research_input_artifact": {"research_identity": {"id": "sealed"}, "artifact_id": "artifact",
                "artifact_version": "one", "bundle_sha256": "bundle", "manifest_sha256": "manifest"},
            "execution_contract_sha256": "execution", "timerange": "20200101-20200201",
        }
        self.tasks = [{"task_id": "executed", "task_type": "freqtrade_min_backtest",
                       "status": "claimed", "claim_id": "original-claim", "params": params}]
        self.tasks.append(copy.deepcopy(self.tasks[0]))
        self.tasks[-1]["status"] = "completed"
        self.ev = {
            "task_id": "executed", "node_id": "local-01", "status_ok": True,
            "structured_backtest_result": {"fixture": True},
            "test_cash": {"strategy": "TestStrategy", "contract_sha256": C.digest(params["cashflow_evidence_contract"]),
                          "valid": True, "complete": True, "status": "VALID", "count": {"emitted": 1},
                          "net_profit": -5},
            "research_input_artifact": {"ok": True, **copy.deepcopy(params["research_input_artifact"])},
            "deterministic_validator_metadata": {"runtime_audit_valid": True,
                                                "execution_contract_sha256": "execution"},
            "timerange": params["timerange"], "external_fetch_allowed": False,
        }
        self.ep = self.root / "03_evidence/inbox/negative.json"
        self.index = {"task_id": "executed", "evidence_type": "freqtrade_min_backtest",
            "stored_as": self.ep.name, "producer_attestation": {
                "attestation_status": "VERIFIED", "runtime_identity_match": True, "authenticated_scope": "node_bound",
                "conflicts": [], "lineage": {"task_id": "executed", "claim_id": "original-claim"},
                "runtime_identity": {"worker_version": "1.2.3", "package_hash": "package",
                                    "source_hash": "source", "manifest_identity_hash": "manifest"}}}
        self.database = self.root / "14_ledgers/v8_canonical_core.sqlite3"
        self.write_evidence()
        self.rows()

    def write(self, path, value):
        path.write_text(json.dumps(value, sort_keys=True))

    def sync_program(self):
        self.write(self.program_path, self.program)
        self.registry = {"programs": [{"path": "programs/program.json",
                                       "sha256": sha(self.program_path), "enabled": True}]}
        self.write(self.root / "09_configs/research_programs_v1.json", self.registry)

    def write_evidence(self):
        self.write(self.ep, self.ev)
        self.index["content_sha256"] = sha(self.ep)

    def rows(self, include_evidence=True):
        db = sqlite3.connect(self.database)
        db.execute("CREATE TABLE IF NOT EXISTS outbox(ledger_path TEXT,payload_json TEXT,commit_seq INTEGER,ordinal INTEGER)")
        db.execute("CREATE TABLE IF NOT EXISTS commits(commit_seq INTEGER,created_at TEXT)")
        db.execute("DELETE FROM outbox")
        db.execute("DELETE FROM commits")
        for seq in range(1, len(self.tasks) + 2):
            db.execute("INSERT INTO commits VALUES (?,?)", (seq, "2020-01-01T00:00:00Z"))
        for i, task in enumerate(self.tasks):
            seq = 1 if i == 0 else i + 2
            db.execute("INSERT INTO outbox VALUES (?,?,?,0)",
                       (str(self.root / "14_ledgers/tasks.jsonl"), json.dumps(task), seq))
        if include_evidence:
            db.execute("INSERT INTO outbox VALUES (?,?,2,0)",
                       (str(self.root / "14_ledgers/evidence_index.jsonl"), json.dumps(self.index)))
        db.commit()
        db.close()

    def evidence(self):
        return C.observed_program_evidence(self.program, self.root)

    def keys(self, module=S):
        return module.observed_execution_keys(self.root, self.registry)

    def test_01_expired_negative_is_observed_old_reproduction_and_no_writes(self):
        before = {p: sha(p) for p in (self.program_path, self.ep, self.database)}
        with patch.dict(sys.modules, {"research_program_controller": OLD}):
            with self.assertRaisesRegex(ValueError, "program_expired"):
                self.keys(OS)
        expected = {S.digest(S.semantic_dsl({"features": [], "threshold": 1}))}
        with patch.object(C, "select_trial", side_effect=AssertionError("historical selection forbidden")):
            self.assertEqual(self.keys(), expected)
        self.assertEqual(before, {p: sha(p) for p in before})
        self.assertEqual(self.program["expires_at"], "2020-01-01T00:00:00Z")

    def test_02_planned_and_claimed_without_received_evidence_do_not_dedup(self):
        self.tasks = []
        self.rows(False)
        self.assertEqual(self.keys(), set())
        self.tasks = [{"task_id": "planned", "params": {"research_program_id": self.program["program_id"],
            "research_program_trial_id": "trial1", "research_program_sha256": C.digest(self.program)},
            "status": "claimed", "claim_id": "claim-only"}]
        self.rows(False)
        self.assertEqual(self.keys(), set())

    def test_03_failed_receipt_remains_not_fabricated_as_valid_cashflow(self):
        self.tasks[-1]["status"] = "failed"
        self.ev["status_ok"] = False
        self.write_evidence()
        self.rows()
        raw = self.ep.read_bytes()
        self.assertEqual(self.keys(), set())
        self.assertEqual(self.ep.read_bytes(), raw)

    def test_04_expired_live_selection_runtime_and_admission_stay_closed(self):
        with self.assertRaisesRegex(ValueError, "program_expired"):
            C.select_trial(self.program, [], {}, datetime.now(timezone.utc))
        with self.assertRaisesRegex(ValueError, "program_expired"):
            C.program_runtime(self.program, self.root)
        with self.assertRaisesRegex(ValueError, "program_expired"):
            C.validate_registered_task(self.tasks[0], self.root)

    def test_05_program_contract_evidence_hashes_cannot_be_bypassed(self):
        for target in (self.program_path, self.root / "programs/contract1.json", self.ep):
            with self.subTest(path=target.name):
                raw = target.read_bytes()
                target.write_bytes(raw + b" ")
                try:
                    with self.assertRaises(ValueError):
                        self.keys()
                finally:
                    target.write_bytes(raw)

    def test_06_identity_claim_and_program_binding_negatives(self):
        changes = [
            ("index", ("producer_attestation", "lineage", "claim_id"), "foreign"),
            ("index", ("producer_attestation", "runtime_identity", "source_hash"), "foreign"),
            ("index", ("producer_attestation", "authenticated_scope"), "unverified"),
            ("ev", ("node_id",), "foreign"),
            ("ev", ("research_input_artifact", "bundle_sha256"), "foreign"),
            ("ev", ("deterministic_validator_metadata", "execution_contract_sha256"), "foreign"),
            ("ev", ("external_fetch_allowed",), True),
        ]
        original_index, original_ev = copy.deepcopy(self.index), copy.deepcopy(self.ev)
        for name, keys, value in changes:
            with self.subTest(change=(name, keys)):
                self.index, self.ev = copy.deepcopy(original_index), copy.deepcopy(original_ev)
                obj = getattr(self, name)
                for key in keys[:-1]:
                    obj = obj[key]
                obj[keys[-1]] = value
                self.write_evidence()
                self.rows()
                with self.assertRaises(ValueError):
                    self.evidence()
        self.index, self.ev = original_index, original_ev
        self.write_evidence()
        for key, value in (("research_program_sha256", "wrong"), ("research_program_trial_id", "unknown")):
            with self.subTest(parameter=key):
                original = [task["params"][key] for task in self.tasks]
                for task in self.tasks:
                    task["params"][key] = value
                self.rows()
                with self.assertRaises(ValueError):
                    self.evidence()
                for task, prior in zip(self.tasks, original):
                    task["params"][key] = prior

    def test_07_contract_boundary_timezone_and_paired_fail_closed(self):
        for key, value in (("research_only", False), ("owner_contract", ""),
                           ("expires_at", "2020-01-01"), ("sample_class", "OOS")):
            with self.subTest(key=key):
                p = copy.deepcopy(self.program)
                p[key] = value
                with self.assertRaises(ValueError):
                    C.observed_program_evidence(p, self.root)
        p = copy.deepcopy(self.program)
        p["execution_task_type"] = "research_paired_calibration"
        p["cost_model"] = {"fee_per_side": 0, "slippage_per_side": 0}
        with self.assertRaisesRegex(ValueError, "requires_non_paired"):
            C.observed_program_evidence(p, self.root)
        for trial in p["trials"]:
            trial.pop("strategy_contract_path")
        self.program = p
        self.sync_program()
        self.assertEqual(self.keys(), set())

    def test_08_future_runtime_and_normal_recovery_projection_parity(self):
        self.program["expires_at"] = "2099-01-01T00:00:00Z"
        self.sync_program()
        for task in self.tasks:
            task["params"]["research_program_sha256"] = C.digest(self.program)
        self.rows()
        self.assertEqual(C.program_runtime(self.program, self.root), OLD.program_runtime(self.program, self.root))
        self.ev["status_ok"] = False
        self.write_evidence()
        self.rows()
        recovered = (self.ev["test_cash"], {"path": str(self.ep), "sha256": sha(self.ep), "recovered": True})
        with patch.object(NORMAL, "eligible", return_value=True), patch.object(NORMAL, "recovered_outcome", return_value=recovered):
            self.assertEqual(self.evidence()["trial1"], recovered[1])
            self.assertEqual(C.program_runtime(self.program, self.root), OLD.program_runtime(self.program, self.root))
        with patch.object(NORMAL, "eligible", return_value=True), patch.object(NORMAL, "recovered_outcome", side_effect=ValueError("custody rejected")):
            with self.assertRaisesRegex(ValueError, "custody rejected"):
                self.evidence()

    def test_09_program_bound_and_unproven_predecessor_remain_rejected(self):
        with self.assertRaisesRegex(ValueError, "historical_program_bound"):
            S.observed_execution_keys(self.root, {"programs": self.registry["programs"] * 65})
        p = copy.deepcopy(self.program)
        p["engineering_predecessors"] = [{"task_id": "absent", "trial_id": "trial1",
            "reason": "pre_execution_transport_repair", "evidence_sha256": "missing"}]
        with self.assertRaisesRegex(ValueError, "engineering_predecessor_custody_unproven"):
            C.observed_program_evidence(p, self.root)

    def test_10_export_early_return_must_not_skip_program_binding(self):
        p = copy.deepcopy(self.program)
        p["program_id"] = "carry-cashflow-development-20260909-v6"
        self.program = p
        self.sync_program()
        for task in self.tasks:
            task["task_id"] = "root-ascent-20260909-carry-001-r1-compat1"
            task["params"]["research_program_id"] = p["program_id"]
            task["params"]["research_program_sha256"] = "incorrect-canonical-program-digest"
        self.rows(False)
        cash = {"valid": True, "complete": True, "status": "VALID", "count": {"emitted": 0}}
        ref = {"native_execution_settings": {"starting_balance_matches_requested": True},
               "fixture_validated_export": True}
        with patch.object(EXPORT, "recovered_outcome", return_value=(cash, ref)):
            # Recovery output is deliberately a test double. The real controller
            # must still enforce its own canonical program/trial binding boundary.
            result = self.evidence()
            OBSERVATIONS.append({"case": "export_early_return", "wrong_program_sha": True,
                                 "actual_candidate_result": result, "external_recovery": "test double"})
            self.assertEqual(result, {}, "wrong program digest must not become observed evidence")


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(HistoryTests)
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    pincheck()
    report = {
        "scope": "local independent boundary review; not native economic or Hub acceptance",
        "pins": {str(p): digest for p, digest in PINS.items()},
        "tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
        "raw_unittest_output": stream.getvalue(), "observations": OBSERVATIONS,
        "real": ["candidate function bodies", "canonical readonly SQLite queries", "file hash/custody guards"],
        "doubles": ["economics/cashflow classifier", "external recovery outcomes", "paired deadline helper", "review result"],
        "Hub": False, "candidate_edited": False,
    }
    path = HERE / "independent-receipt-r1.json"
    with path.open("x") as f:
        json.dump(report, f, indent=2)
    print(stream.getvalue(), end="")
    print(json.dumps({k: v for k, v in report.items() if k not in ("raw_unittest_output", "pins")}))
    raise SystemExit(0 if result.wasSuccessful() else 1)

