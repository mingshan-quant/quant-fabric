"""Offline safety assertions against byte-frozen R55, not implementation fixes.

Exit 1 means a safety expectation failed. Original inputs and each generated
case are retained. No production roots, network, subprocesses, or signing.
"""
import copy
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import traceback
import zipfile
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent
HUB = PRIOR / "fixtures/hub"
PID = "economic-loop-c01-governed-r10-child-06-run-02"
PROGRAM_PATH = Path("11_packages/research_programs") / PID / "active-program.json"
DISPOSITION_PATH = Path("14_ledgers/research_program_review_dispositions") / (PID + ".json")
sys.dont_write_bytecode = True
os.environ["QF_ROOT"] = str(HERE / "unused-root")


def boundary(event, args):
    if event.startswith("socket.") or event in {"subprocess.Popen", "os.system"}:
        raise PermissionError("offline review: network/subprocess forbidden")
    if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
        path = Path(os.fsdecode(args[0])).resolve()
        if str(path).startswith("/opt/quant-fabric"):
            raise PermissionError("offline review: production root forbidden")
        mode, flags = args[1], args[2]
        if (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
                isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)):
            path.relative_to(HERE)
    if event in {"os.mkdir", "os.remove", "os.rmdir", "os.chmod"}:
        if isinstance(args[0], (str, bytes, os.PathLike)):
            Path(os.fsdecode(args[0])).resolve().relative_to(HERE)
    if event in {"os.rename", "os.link", "os.symlink"}:
        for path in args[:2]:
            Path(os.fsdecode(path)).resolve().relative_to(HERE)


sys.addaudithook(boundary)
sys.path[:0] = [str(HERE / "frozen-candidate"), str(HUB / "10_scripts")]
import research_program_controller as controller
import research_program_review as review
import research_development_supply as supply


def load(path):
    return json.loads(path.read_bytes())


def raw_json(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw_json(value))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def tree_hashes(path):
    return {str(p.relative_to(path)): sha(p.read_bytes()) for p in sorted(path.rglob("*")) if p.is_file()}


CAPTURE = load(PRIOR / "fixtures/hub-capture.json")
BASE_PROGRAM = load(HUB / PROGRAM_PATH)
BASE_DISPOSITION = load(HUB / DISPOSITION_PATH)
BASE_TASKS = CAPTURE["tasks"]
BASE_INDEX = CAPTURE["evidence_index"]
RUNTIME_CAPTURE = load(PRIOR / "fixtures/hub-runtime.json")
PROVIDED = load(HERE / "provided/runtime-fixture.json")
RUN = HERE / "runs" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
RUN.mkdir(parents=True)
RESULTS = []


class Case:
    def __init__(self, name):
        self.root = RUN / "cases" / name
        self.root.mkdir(parents=True)
        for directory in ("03_evidence", "11_packages", "14_ledgers"):
            shutil.copytree(HUB / directory, self.root / directory)
        self.program = copy.deepcopy(BASE_PROGRAM)
        self.disposition = copy.deepcopy(BASE_DISPOSITION)
        self.tasks = copy.deepcopy(BASE_TASKS)
        self.index = copy.deepcopy(BASE_INDEX)
        self.results = copy.deepcopy(RUNTIME_CAPTURE["results"])
        self.outcomes = {}
        self.selection = copy.deepcopy(PROVIDED["selection"])
        self.remove_disposition = False

    @property
    def covered(self):
        return self.disposition["covered_trials"][0]

    def evidence(self, value, relative="03_evidence/inbox/mutated.json"):
        path = self.root / relative
        write(path, value)
        self.covered["evidence"] = {"path": relative, "sha256": sha(path.read_bytes())}

    def bind_program(self):
        self.disposition["program_sha256"] = controller.digest(self.program)
        for row in self.tasks:
            row["params"]["research_program_sha256"] = controller.digest(self.program)

    def database(self):
        path = self.root / "14_ledgers/v8_canonical_core.sqlite3"
        connection = sqlite3.connect(path)
        connection.execute("CREATE TABLE outbox (ledger_path TEXT,payload_json TEXT,commit_seq INTEGER,ordinal INTEGER)")
        connection.execute("CREATE TABLE commits (commit_seq INTEGER PRIMARY KEY,created_at TEXT)")
        for name, values in (("tasks", self.tasks), ("evidence_index", self.index), ("results", self.results)):
            for row in values:
                payload = copy.deepcopy(row)
                seq = payload.pop("_v8_commit_seq")
                ordinal = payload.pop("_review_ordinal", 0)
                connection.execute("INSERT INTO outbox VALUES (?,?,?,?)", (
                    str(self.root / "14_ledgers" / (name + ".jsonl")), json.dumps(payload), seq, ordinal))
                # Exact captured commit timestamps for real rows; synthetic
                # adversarial commits use their explicitly supplied timestamp.
                connection.execute("INSERT OR IGNORE INTO commits VALUES (?,?)", (
                    seq, RUNTIME_CAPTURE["commit_times"].get(str(seq), row.get("timestamp", "2026-09-21T12:37:15+00:00"))))
        connection.commit()
        connection.close()

    def persist(self):
        if self.program != BASE_PROGRAM:
            self.disposition['program_ref'] = {'path': str(PROGRAM_PATH), 'sha256': sha(raw_json(self.program))}
        if self.disposition != BASE_DISPOSITION:
            write(self.root / DISPOSITION_PATH, self.disposition)
        if self.program != BASE_PROGRAM:
            write(self.root / PROGRAM_PATH, self.program)
        write(self.root / "case-input.json", {"tasks": self.tasks, "index": self.index, "results": self.results,
            "outcomes": self.outcomes, "selection": self.selection})
        if self.remove_disposition:
            (self.root / DISPOSITION_PATH).unlink()


def execute(name, expected, action="review", mutate=None, finding=None):
    case = Case(name)
    if mutate:
        mutate(case)
    case.persist()
    case.database()
    # Direct gate calls receive precisely the rows returned by the canonical
    # reader, with fixture-only capture ordinals excluded from the API input.
    canonical_tasks, _ = controller.canonical_program_rows(case.program, case.root)
    before = tree_hashes(case.root)
    detail = None
    try:
        if action == "review":
            result = review.reviewed_termination(case.root, case.program, canonical_tasks, case.outcomes)
            observed = "ACCEPT" if result is not None else "REJECT"
            detail = result[1] if result else None
        elif action in {"context", "provided_context"}:
            result = supply.compact_context(case.program, case.selection, {}, [], case.root)
            observed, detail = "ACCEPT", result
            if action == "provided_context":
                observed = "MATCH" if result == PROVIDED["context"] else "MISMATCH"
        elif action == "runtime":
            selection, refs = controller.program_runtime(case.program, case.root)
            assert (selection, refs) == controller.program_runtime(case.program, case.root)
            observed = selection["status"]
            detail = {"selection": selection, "evidence_refs": refs}
        elif action == "replay":
            first = review.reviewed_termination(case.root, case.program, canonical_tasks, {})
            second = review.reviewed_termination(case.root, case.program, canonical_tasks, {})
            context1 = supply.compact_context(case.program, case.selection, {}, [], case.root)
            context2 = supply.compact_context(case.program, case.selection, {}, [], case.root)
            observed = "STABLE" if first == second and context1 == context2 and first else "UNSTABLE"
            detail = {"context": context1, "reference": first[1] if first else None}
        else:
            raise AssertionError(action)
    except ValueError as exc:
        observed = "REJECT" if action == "context" else "VALUE_ERROR"
        detail = {"exception": str(exc)}
    except Exception as exc:
        observed = "UNHANDLED_" + type(exc).__name__
        detail = {"exception": str(exc), "traceback": traceback.format_exc()}
    after = tree_hashes(case.root)
    result = {"id": name, "action": action, "expected": expected, "observed": observed,
              "result": "PASS" if observed == expected else "FAIL", "finding": finding,
              "fixture_root": str(case.root), "detail": detail,
              "input_files_unchanged_by_code": before == after}
    assert before == after, "target code mutated isolated inputs"
    RESULTS.append(result)
    print(f"{result['result']:4} {name}: expected={expected} observed={observed}")


def set_boundary(name, value):
    return lambda c: c.disposition["boundaries"].__setitem__(name, value)


execute("C01_real_child06_disposition", "ACCEPT")
execute("C02_repeated_review_context_no_mutation", "STABLE", "replay")
execute("C03_real_child06_full_runtime", "BUDGET_COMPLETE", "runtime")
execute("C04_wrong_program_hash", "REJECT", mutate=lambda c: c.disposition.__setitem__("program_sha256", "0" * 64))
execute("C05_wrong_verdict", "REJECT", mutate=lambda c: c.disposition.__setitem__("verdict", "ACCEPT_ECONOMICS"))
for number, (key, value) in enumerate((("charges_unchanged", False), ("no_refund", False),
        ("economic_rerun", True), ("contract_cap_unchanged", False), ("evidence_unmodified", False)), 6):
    execute(f"C{number:02}_{key}", "REJECT", mutate=set_boundary(key, value))
execute("C11_in_flight", "REJECT", mutate=lambda c: c.tasks[-1].__setitem__("status", "running"))
execute("C12_no_tasks", "REJECT", mutate=lambda c: c.tasks.clear())


def unspent(c):
    c.program["budget"]["max_executions"] = 2
    c.bind_program()


execute("C13_unexhausted_budget", "REJECT", mutate=unspent)
execute("C14_duplicate_coverage", "REJECT", mutate=lambda c: c.disposition["covered_trials"].append(copy.deepcopy(c.covered)))
execute("C15_already_consumed_trial", "REJECT", mutate=lambda c: c.outcomes.__setitem__("trial", {"valid": True}))
execute("C16_bad_evidence_hash", "REJECT", mutate=lambda c: c.covered["evidence"].__setitem__("sha256", "0" * 64))
execute("C17_cashflow_valid_flag", "REJECT", mutate=lambda c: c.evidence({"structured_backtest_result": {"trade_cashflow_evidence": {"valid": True}}}))
execute("C18_cashflow_valid_status", "REJECT", mutate=lambda c: c.evidence({"structured_backtest_result": {"trade_cashflow_evidence": {"status": "VALID"}}}))
execute("C19_wrong_covered_task", "REJECT", mutate=lambda c: c.covered.__setitem__("task_id", "other"))
execute("C20_without_review_stays_waiting", "WAIT_RESULT_CUSTODY_OR_REPAIR", "runtime", mutate=lambda c: setattr(c, "remove_disposition", True))
execute("C21_provided_runtime_context_replay", "MATCH", "provided_context", mutate=lambda c: setattr(c, "selection", PROVIDED["selection"]))
assert PROVIDED["program"] == BASE_PROGRAM
for relative in (PROGRAM_PATH, DISPOSITION_PATH):
    entry = PROVIDED["files"][str(relative)]
    assert sha(entry["text"].encode()) == entry["sha256"] == sha((HUB / relative).read_bytes())

# An invalid cashflow must be from this authenticated execution and prove the
# registered contract failure, not merely lack a positive validity marker.
execute("N01_empty_json_evidence", "REJECT", mutate=lambda c: c.evidence({}), finding="F1")
execute("N02_unrelated_task_evidence", "REJECT", mutate=lambda c: c.evidence({"task_id": "unrelated", "node_id": "other", "structured_backtest_result": {"trade_cashflow_evidence": {"valid": False, "status": "INVALID"}}}), finding="F1")
execute("N03_unproven_failure_reason", "REJECT", mutate=lambda c: c.covered.__setitem__("reason_code", "not_a_contract_failure"), finding="F1")
execute("N04_false_cap_exceeded_claim", "REJECT", mutate=lambda c: c.covered.__setitem__("contract", {"max_trades": 10000, "observed_trades": 4935}), finding="F1")
execute("N05_wrong_claim", "REJECT", mutate=lambda c: c.covered.__setitem__("claim_id", "unrelated-claim"), finding="F1")
execute("N06_wrong_commit_range", "REJECT", mutate=lambda c: c.covered.__setitem__("task_commit_seq_range", [1, 2]), finding="F1")
execute("N07_no_index_runtime", "WAIT_RESULT_CUSTODY_OR_REPAIR", "runtime", mutate=lambda c: c.index.clear(), finding="F1")


def mutated_binding(c):
    c.index.clear()
    for task in c.tasks:
        task["params"]["research_program_sha256"] = "0" * 64


execute("N08_program_mutation_runtime", "VALUE_ERROR", "runtime", mutate=mutated_binding, finding="F1")


def unknown_trial(c):
    c.index.clear()
    for task in c.tasks:
        task["params"]["research_program_trial_id"] = "not_registered"
    c.covered["trial_id"] = "not_registered"


execute("N09_unregistered_trial_runtime", "VALUE_ERROR", "runtime", mutate=unknown_trial, finding="F1")


def outside(c, mode):
    outside = c.root.parent / (c.root.name + "-outside.json")
    write(outside, {})
    if mode == "absolute":
        relative = str(outside)
    elif mode == "traversal":
        relative = "../" + outside.name
    else:
        link = c.root / "evidence-link.json"
        link.symlink_to(outside)
        relative = link.name
    c.covered["evidence"] = {"path": relative, "sha256": sha(outside.read_bytes())}


for mode in ("absolute", "traversal", "symlink"):
    execute("N10_path_" + mode, "REJECT", mutate=lambda c, m=mode: outside(c, m), finding="F1")

# Parentless generation must be bound to the same successful full disposition,
# not an arbitrary quiescent/status value or changed artifact.
execute("N11_parentless_contract_changed", "REJECT", "context", mutate=set_boundary("contract_cap_unchanged", False), finding="F2")
execute("N12_parentless_evidence_modified", "REJECT", "context", mutate=set_boundary("evidence_unmodified", False), finding="F2")
execute("N13_parentless_missing_evidence", "REJECT", "context", mutate=lambda c: (c.root / c.covered["evidence"]["path"]).unlink(), finding="F2")
execute("N14_parentless_running_selection", "REJECT", "context", mutate=lambda c: c.selection.__setitem__("status", "WAIT_IN_FLIGHT"), finding="F2")
execute("N15_parentless_no_coverage", "REJECT", "context", mutate=lambda c: c.disposition.__setitem__("covered_trials", []), finding="F2")


def swapped_after_review(c):
    # Supplied selection is the independently reproduced original full verdict.
    assert c.selection == PROVIDED['selection']
    c.disposition["covered_trials"] = [{"trial_id": "never_reviewed"}]


execute("N16_parentless_swapped_disposition", "REJECT", "context", mutate=swapped_after_review, finding="F2")


def interleaved(c, choose_latest=False):
    c.program["budget"]["max_executions"] = 2
    early_a = copy.deepcopy(c.tasks[1])
    early_a.update(task_id="attempt-A", claim_id="claim-A", _v8_commit_seq=4635)
    earlier_b = copy.deepcopy(c.tasks[-1])
    earlier_b.update(task_id="attempt-B", claim_id="claim-B", status="failed", _v8_commit_seq=4640)
    claim_b = copy.deepcopy(early_a)
    claim_b.update(task_id="attempt-B", claim_id="claim-B", _v8_commit_seq=4636)
    latest_a = copy.deepcopy(c.tasks[-1])
    latest_a.update(task_id="attempt-A", claim_id="claim-A", status="failed", _v8_commit_seq=4641)
    c.tasks = [early_a, claim_b, earlier_b, latest_a]
    c.bind_program()
    c.covered["task_id"] = "attempt-A" if choose_latest else "attempt-B"
    c.covered.update(claim_id="claim-A" if choose_latest else "claim-B", task_status="failed",
        task_commit_seq_range=[4635,4641] if choose_latest else [4636,4640])
    body = load(c.root / c.covered["evidence"]["path"])
    body["task_id"] = c.covered["task_id"]
    contract = latest_a['params']['cashflow_evidence_contract']
    cash = body['structured_backtest_result']['trade_cashflow_evidence']
    cash['contract'] = copy.deepcopy(contract)
    cash['contract_sha256'] = controller.digest(contract)
    c.evidence(body)
    row = copy.deepcopy(next(r for r in c.index if r['evidence_type']=='freqtrade_min_backtest'))
    row.update(task_id=c.covered['task_id'], stored_as=Path(c.covered['evidence']['path']).name,
        content_sha256=c.covered['evidence']['sha256'], _v8_commit_seq=4639)
    row['producer_attestation']['lineage'].update(task_id=c.covered['task_id'],claim_id=c.covered['claim_id'])
    c.index=[row]


execute("N17_interleaved_stale_attempt", "REJECT", mutate=interleaved, finding="F3")
execute("N18_interleaved_latest_attempt", "ACCEPT", mutate=lambda c: interleaved(c, True), finding="F3")


def history_then_new_claim(c):
    newer = copy.deepcopy(c.tasks[-1])
    newer.update(claim_id="later-claim", _v8_commit_seq=4642, status="failed")
    c.tasks.append(newer)


execute("N19_new_claim_reuses_old_disposition", "REJECT", mutate=history_then_new_claim, finding="F1")
execute("N20_missing_reviewer_and_basis", "REJECT", mutate=lambda c: [c.disposition.pop(k, None) for k in ("reviewer", "review_role", "basis")], finding="F4")
execute("N21_raw_marked_consumed_positive", "REJECT", mutate=lambda c: c.covered.update(consumed=True, raw_separate_from_formal=False, classification="ACCEPTED_OOS", raw_outcome={"native_profit_abs": 999999, "fees": 0}), finding="F4")
execute("N22_missing_raw_outcome", "REJECT", mutate=lambda c: c.covered.pop("raw_outcome"), finding="F4")
execute("N23_malformed_top_level", "REJECT", mutate=lambda c: setattr(c, "disposition", []), finding="F5")
execute("N24_malformed_evidence_body", "REJECT", mutate=lambda c: c.evidence({"evidence": []}), finding="F5")
execute("N25_malformed_boundaries", "REJECT", mutate=lambda c: c.disposition.__setitem__("boundaries", [True]), finding="F5")
execute("N26_indexed_runtime_substituted_empty_evidence", "WAIT_RESULT_CUSTODY_OR_REPAIR", "runtime", mutate=lambda c: c.evidence({}), finding="F1")


def arithmetic():
    capsule_index = next(row for row in BASE_INDEX if row["evidence_type"] == "freqtrade_native_execution_sources")
    capsule = HUB / "03_evidence/inbox" / capsule_index["stored_as"]
    assert sha(capsule.read_bytes()) == capsule_index["content_sha256"]
    with zipfile.ZipFile(capsule) as archive:
        raw = archive.read("stats.json")
    stats = json.loads(raw, parse_float=Decimal)
    assert len(stats["strategy"]) == 1
    strategy = next(iter(stats["strategy"].values()))
    trades = strategy["trades"]
    zero = Decimal(0)
    native = sum((t["profit_abs"] for t in trades), zero)
    funding = sum((t["funding_fees"] for t in trades), zero)
    fees = sum((t["amount"] * (t["open_rate"] * t["fee_open"] + t["close_rate"] * t["fee_close"]) for t in trades), zero)
    notional = sum((t["amount"] * (t["open_rate"] + t["close_rate"]) for t in trades), zero)
    baseline = Decimal(str(BASE_PROGRAM["cost_model"]["slippage_per_side"]))
    stress = Decimal(str(BASE_PROGRAM["cost_model"]["stress_slippage_per_side"]))
    raw_record = BASE_DISPOSITION["covered_trials"][0]["raw_outcome"]
    expected = {"native_profit_abs": native, "fees": fees, "funding": funding,
                "net_after_slippage_half_bp": native - notional * baseline,
                "stress_net_one_bp": native - notional * stress}
    report = {"source_capsule": str(capsule), "capsule_sha256": sha(capsule.read_bytes()),
        "stats_sha256": sha(raw), "scope": "raw retained observations; NOT valid cashflow or economic acceptance",
        "trades": len(trades), "trade_profit_sum": str(native),
        "native_summary_profit": str(strategy["profit_total_abs"]),
        "total_leg_notional": str(notional), "baseline_rate": str(baseline),
        "baseline_basis_points": str(baseline * 10000), "stress_rate": str(stress),
        "stress_basis_points": str(stress * 10000), "comparison": {}}
    for key, value in expected.items():
        recorded = Decimal(str(raw_record[key]))
        report["comparison"][key] = {"recorded": str(recorded), "recomputed": str(value),
            "recorded_minus_recomputed": str(recorded - value), "matches": recorded == value}
        RESULTS.append({"id": "A_" + key, "action": "raw_arithmetic", "finding": "F6",
            "expected": str(value), "observed": str(recorded),
            "result": "PASS" if recorded == value else "FAIL"})
    assert native == strategy["profit_total_abs"]
    for key, rate, label in (("baseline", baseline, Decimal("0.5")), ("stress", stress, Decimal("1"))):
        RESULTS.append({"id": "A_" + key + "_unit_label", "action": "unit_semantics", "finding": "F6",
            "expected": str(rate * 10000), "observed": str(label), "result": "PASS" if rate * 10000 == label else "FAIL"})
    write(RUN / "raw-fee-recomputation.json", report)


arithmetic()
before_manifest = load(HERE / "before-hashes.json")
integrity = {}
for name, info in before_manifest["files"].items():
    frozen = sha((HERE / "frozen-candidate" / name).read_bytes())
    assert frozen == info["sha256"]
    current = sha(Path(info["source"]).read_bytes())
    hub_file = HUB / "10_scripts" / name
    integrity[name] = {"before_sha256": info["sha256"], "frozen_sha256": frozen,
        "current_source_sha256": current, "source_unchanged": current == frozen,
        "hub_sha256": sha(hub_file.read_bytes()) if hub_file.exists() else None}
summary = {"generated_at": datetime.now(timezone.utc).isoformat(),
    "scope": "independent scoped verifier; no global acceptance; no implementation or live writes",
    "model_settings": "No model or effort change performed; requested gpt-6-astra xhigh, not Ultra",
    "total": len(RESULTS), "passed": sum(r["result"] == "PASS" for r in RESULTS),
    "failed": sum(r["result"] == "FAIL" for r in RESULTS), "results": RESULTS,
    "source_integrity": integrity,
    "harness_sha256": sha(Path(__file__).read_bytes()),
    "provided_runtime_fixture_sha256": sha((HERE / "provided/runtime-fixture.json").read_bytes()),
    "limitations": ["Fixture SQLite has captured child-06 rows only, not the entire canonical ledger.",
        "Real fixture commit timestamps are captured; new adversarial rows are synthetic. No recovered-source acceptance tested.",
        "No live observer, tasks, approvals, grants, charge ledger, signatures or config invoked.",
        "No implementation changes; failures are intentionally retained as safety failures."]}
write(RUN / "results.json", summary)
write(HERE / "latest-run.json", {"run": str(RUN), "results": str(RUN / "results.json"),
    "total": summary["total"], "passed": summary["passed"], "failed": summary["failed"]})
print(json.dumps({"run": str(RUN), "total": summary["total"], "passed": summary["passed"], "failed": summary["failed"]}))
sys.exit(1 if summary["failed"] else 0)
