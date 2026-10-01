"""Independent local governance replay; no candidate or production writes.

Run under sandbox-exec with writes restricted to this directory and network
denied. The author's test code is loaded unchanged except its two scratch-path
expressions are redirected here in memory. No build/emit/main is run.
"""
import copy
import hashlib
import io
import json
from pathlib import Path
import sys
import types
import unittest

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "governance"


def identity(path):
    raw = path.read_bytes()
    return dict(sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))


before = {str(p.relative_to(SOURCE)): identity(p) for p in sorted(SOURCE.rglob("*")) if p.is_file()}
manifest = json.loads((SOURCE / "candidate-manifest.json").read_bytes())
for row in manifest["outputs"]:
    assert before[row["path"]]["sha256"] == row["sha256"]
assert (SOURCE / "research_development_operational_allocation.py").read_bytes() == (
    SOURCE / "candidate/10_scripts/research_development_operational_allocation.py").read_bytes()


def audit(event, args):
    if event.startswith(("socket.", "subprocess.", "ctypes.")) or event in {
            "os.system", "os.fork", "os.forkpty", "os.posix_spawn", "os.exec", "os.spawn"}:
        raise PermissionError("review_external_operation_denied:" + event)


sys.addaudithook(audit)
test_path = SOURCE / "test_operational_allocation.py"
raw = test_path.read_text()
assert raw.count('HERE / "test-runs"') == 2
module = types.ModuleType("reviewed_governance_tests")
module.__file__ = str(test_path)
module.REVIEW = HERE
sys.path.insert(0, str(SOURCE))
sys.modules[module.__name__] = module
exec(compile(raw.replace('HERE / "test-runs"', 'REVIEW / "test-runs"'), str(test_path), "exec"), module.__dict__)
A, C, G, S = module.A, module.C, module.G, module.S


class AdditionalChecks(module.OperationalAllocationTests):
    def test_current_predecessor_hash_semantics_and_two_terminal_requests(self):
        prior = self.root / self.bindings["predecessor_policy"]["path"]
        self.assertEqual(C.sha(prior.read_bytes()), "fe8458b74d9b17f9786c306af91d3ba422d1007bfa2d3412e3d511218f835218")
        self.assertEqual(C.digest(self.prior), "accd49bbaf0b38fe607c773e7d84c8098f1ddb58a701844df8f378ff31d17076")
        directory = prior.parent / "requests/002"
        self.put(str(directory.relative_to(self.root) / "request.json"),
                 dict(sequence=2, policy_sha256=C.digest(self.prior), fixture_only=True,
                      task={"task_id": self.prior["policy_id"] + "-idea-02"}))
        self.put(str(directory.relative_to(self.root) / "decision.json"),
                 dict(status="HONEST_ABSTAIN", fixture_only=True))
        saved = {str(p): p.read_bytes() for p in prior.parent.rglob("*") if p.is_file()}
        self.assertFalse(list(prior.parent.glob("requests/*/publication-intent.json")))
        receipt = self.register()
        self.assertEqual(receipt["reserved_worker_seconds"], 2400)
        self.assertTrue(all(Path(p).read_bytes() == raw for p, raw in saved.items()))
        plan = S.load(self.root / A.INTENT_PATH)
        row, = [r for r in plan["history"]["policy_accounting"] if r["policy"] == self.bindings["predecessor_policy"]]
        self.assertEqual(row["proposals_reserved"], 2)
        self.assertEqual(row["programs_published"], 0)
        self.assertEqual(plan["predecessor_reserved"]["old_charges"], self.old["old_charges"])
        self.assertEqual(plan["predecessor_reserved"]["old_reserved_worker_seconds"], self.old["old_reserved_worker_seconds"])

    def test_same_original_decision_parent_alias_is_not_second_allocation(self):
        value = copy.deepcopy(self.old)
        value["governance_decision"] = copy.deepcopy(self.bindings["decision"])
        self.put("04_reports/" + A.MISSION + "/review-alias/envelope.json", value)
        with self.assertRaisesRegex(ValueError, "decision_already_consumed_by_parent"):
            self.register()
        self.assertFalse((self.root / A.INTENT_PATH).exists())

    def test_admission_lock_and_existing_consumed_on_issue_limits(self):
        with S.lock(self.root / "14_ledgers/.research_program_admission.lock"):
            with self.assertRaises(BlockingIOError):
                self.register()
        self.assertFalse((self.root / A.INTENT_PATH).exists())
        self.register()
        policy = S.load(self.root / A.POLICY_PATH)
        def choose(rows):
            return C.decision(policy, rows, "BUDGET_COMPLETE", module.NOW)
        self.assertEqual(choose([])["sequence"], 1)
        self.assertEqual(choose([{"sequence": 1}]), {"status": "RECONCILE_REQUEST", "sequence": 1})
        rejected = {"sequence": 1, "decision": {"status": "PROPOSAL_REJECTED"}}
        self.assertEqual(choose([rejected])["sequence"], 2)
        self.assertEqual(choose([rejected, {"sequence": 2, "decision": {"status": "PROPOSAL_REJECTED"}}])["status"],
                         "WAIT_BOUNDED_ALLOCATION_REVIEW")
        self.assertEqual(choose([{"sequence": 1, "decision": {"status": "PROGRAM_PUBLISHED"}}])["status"],
                         "WAIT_BOUNDED_ALLOCATION_REVIEW")


suite = unittest.defaultTestLoader.loadTestsFromTestCase(module.OperationalAllocationTests)
for name in (
    "test_current_predecessor_hash_semantics_and_two_terminal_requests",
    "test_same_original_decision_parent_alias_is_not_second_allocation",
    "test_admission_lock_and_existing_consumed_on_issue_limits",
):
    suite.addTest(AdditionalChecks(name))
stream = io.StringIO()
result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
after = {str(p.relative_to(SOURCE)): identity(p) for p in sorted(SOURCE.rglob("*")) if p.is_file()}
assert before == after, "review changed implementation artifacts"
report = dict(status="PASS_NO_BLOCKING_FINDING_IN_REVIEWED_SCOPE" if result.wasSuccessful() else "REVIEW_TEST_FAILURE",
              tests=result.testsRun, author_tests_replayed=37, additional_independent_checks=3,
              failures=len(result.failures), errors=len(result.errors), implementation_artifacts_unchanged=True,
              reviewed_artifacts=before, reviewer_source=identity(Path(__file__)),
              predecessor_file_sha256="fe8458b74d9b17f9786c306af91d3ba422d1007bfa2d3412e3d511218f835218",
              predecessor_normalized_digest="accd49bbaf0b38fe607c773e7d84c8098f1ddb58a701844df8f378ff31d17076",
              site_fact_basis="Main's fresh correction; no independent Hub access",
              isolation="macOS sandbox-exec; writes review directory only; network denied; external-operation audit hook",
              fixture_changes="Two scratch-path expressions redirected in memory; candidate and assertions unchanged",
              fixture_stubs=["missing original intake payload availability", "terminal program runtime", "desired Worker identity"],
              historical_fixture_data="synthetic requests/intermediate policies; retained original decision/receiving and material bytes",
              hub_access=False, network_calls=0, production_writes=False, deployment_implementation_reviewed=False,
              acceptance=False)
with (HERE / "tests.log").open("x") as output:
    output.write(stream.getvalue())
with (HERE / "test-results.json").open("x") as output:
    json.dump(report, output, sort_keys=True, indent=2)
    output.write("\n")
print(json.dumps({k: report[k] for k in ("status", "tests", "failures", "errors", "implementation_artifacts_unchanged")}))
raise SystemExit(0 if result.wasSuccessful() else 1)
