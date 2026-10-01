"""Isolated recovery proof; no production mutator or dispatch entrypoint."""
import copy
import hashlib
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
C = HERE.parent
sys.path[:0] = [str(C / "supply-frozen-r2"), str(C / "source/10_scripts"), str(C / "supply-tests"),
               str(C.parent / "research-input/snapshot/10_scripts")]
import research_development_supply as supply
import research_program_controller as controller
from test_contract import policy as fixture_policy


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def fixture_toggle(root, expected_ref, expected_enabled, enabled):
    # Test-only algorithm, deliberately confined to an isolated fixture root.
    root.resolve().relative_to(HERE.resolve())
    assert (root / "ISOLATED_FIXTURE").is_file()
    path = root / supply.REGISTRY
    before = path.read_bytes()
    registry = json.loads(before)
    actual = registry["development_supply"]
    if {k: v for k, v in actual.items() if k != "enabled"} != expected_ref:
        raise ValueError("supply_reference_CAS")
    if actual.get("enabled") is not expected_enabled:
        raise ValueError("enabled_CAS")
    actual["enabled"] = enabled
    supply.replace_checked(path, before, encoded(registry))


class ScopedRecovery(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="fixture-", dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "ISOLATED_FIXTURE").touch()
        self.now = datetime.now(timezone.utc)
        self.policy = fixture_policy(self.now)
        for key in ("mission_source", "sop_source", "template"):
            ref = self.policy[key]
            p = self.root / ref["path"]
            p.write_bytes(encoded({"fixture": key}))
            ref["sha256"] = sha(p.read_bytes())
        policy_path = self.root / "11_packages/research_supply/fixture/policy.json"
        policy_path.parent.mkdir(parents=True)
        policy_path.write_bytes(encoded(self.policy))
        self.ref = {"path": str(policy_path.relative_to(self.root)), "sha256": sha(policy_path.read_bytes())}
        self.program = {
            "schema_version": "governed_research_program_v1", "program_id": "old-program",
            "owner_contract": "synthetic-no-admission", "expires_at": (self.now + timedelta(hours=1)).isoformat(),
            "research_only": True, "no_real_funds": True, "no_automatic_promotion": True,
            "sample_class": "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS", "review_consumer": "fixture",
            "budget": {"max_executions": 1, "max_task_seconds": 600},
            "trials": [{"trial_id": "old-trial", "experiment_kind": "BASELINE",
                        "independent_mechanism_increment": False,
                        "research_identity": {k: "fixture" for k in
                           ("mechanism", "information_source", "intervention", "window", "cost_model")}}],
        }
        (self.root / "old-program.json").write_bytes(encoded(self.program))
        self.registry = {"schema_version": "governed_research_program_registry_v1",
                         "development_supply": dict(self.ref, enabled=True),
                         "programs": [{"path": "old-program.json", "sha256": sha(encoded(self.program)), "enabled": True}]}
        self.registry_path = self.root / supply.REGISTRY
        self.registry_path.parent.mkdir(parents=True)
        self.registry_path.write_bytes(encoded(self.registry))
        ledger = self.root / "14_ledgers"
        ledger.mkdir()
        for name in ("tasks.jsonl", "results.jsonl", "evidence.jsonl", "canonical.fixture", "research_development_supply_state.json"):
            (ledger / name).write_bytes(encoded({"fixture": name, "spent_budget": 1, "history": "retain-exact"}))
        self.history = self.history_bytes()

    def history_bytes(self):
        return {p.name: p.read_bytes() for p in (self.root / "14_ledgers").iterdir()}

    def toggle(self, before, after):
        fixture_toggle(self.root, self.ref, before, after)

    def selection(self, rows=(), outcomes=None):
        reg = json.loads(self.registry_path.read_bytes())
        program = supply.load(supply.checked(self.root, reg["programs"][0]))
        return controller.select_trial(program, rows, outcomes or {}, self.now)

    def test_disabled_supply_no_proposal_and_old_program_still_ready(self):
        before = self.selection()
        self.assertEqual(before["status"], "READY")
        self.toggle(True, False)
        self.assertIsNone(supply.observer_candidate(self.root))
        self.assertEqual(self.selection(), before)
        self.assertEqual(self.history_bytes(), self.history)
        self.assertEqual(json.loads(self.registry_path.read_bytes())["programs"], self.registry["programs"])

    def test_restore_preserves_new_programs_and_budget_history(self):
        self.toggle(True, False)
        reg = json.loads(self.registry_path.read_bytes())
        reg["programs"].append({"path": "new-real-program-placeholder.json", "enabled": False, "sha256": "c" * 64})
        reg["unrelated_current_owner"] = "main"
        self.registry_path.write_bytes(encoded(reg))
        self.toggle(False, True)
        restored = json.loads(self.registry_path.read_bytes())
        self.assertEqual(restored["programs"], reg["programs"])
        self.assertEqual(restored["unrelated_current_owner"], "main")
        self.assertEqual(supply.policy_from_registry(self.root, self.now)[0], self.policy)
        self.assertEqual(self.history_bytes(), self.history)

    def test_wrong_reference_or_replayed_stale_transition_refused(self):
        initial = self.registry_path.read_bytes()
        for key in ("path", "sha256"):
            wrong = dict(self.ref, **{key: "wrong"})
            with self.assertRaisesRegex(ValueError, "supply_reference_CAS"):
                fixture_toggle(self.root, wrong, True, False)
            self.assertEqual(self.registry_path.read_bytes(), initial)
        self.toggle(True, False)
        disabled = self.registry_path.read_bytes()
        with self.assertRaisesRegex(ValueError, "enabled_CAS"):
            self.toggle(True, False)
        self.assertEqual(self.registry_path.read_bytes(), disabled)

    def test_file_race_CAS_refuses_lost_update(self):
        before = self.registry_path.read_bytes()
        newer = json.loads(before)
        newer["new_current_field"] = 1
        self.registry_path.write_bytes(encoded(newer))
        with self.assertRaises((ValueError, RuntimeError)):
            supply.replace_checked(self.registry_path, before, before)
        self.assertEqual(self.registry_path.read_bytes(), encoded(newer))

    def test_inflight_and_terminal_selections_unchanged_after_restore(self):
        params = {"research_program_id": self.program["program_id"], "research_program_trial_id": "old-trial",
                  "research_program_sha256": controller.digest(self.program)}
        running = [{"task_id": "existing-task", "status": "running", "params": params}]
        terminal = [dict(running[0], status="completed")]
        outcomes = {"old-trial": {"fixture": "not-economic"}}
        for rows, results, status in ((running, {}, "WAIT_IN_FLIGHT"), (terminal, outcomes, "BUDGET_COMPLETE")):
            with self.subTest(status=status):
                before = self.selection(rows, results)
                self.assertEqual(before["status"], status)
                self.toggle(True, False)
                self.assertEqual(self.selection(rows, results), before)
                self.toggle(False, True)
                self.assertEqual(self.selection(rows, results), before)
                self.assertEqual(self.history_bytes(), self.history)


if __name__ == "__main__":
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ScopedRecovery))
    (HERE / "tests.raw.txt").write_text(output.getvalue())
    receipt = {"at": datetime.now(timezone.utc).isoformat(), "tests": result.testsRun,
               "failures": len(result.failures), "errors": len(result.errors), "passed": result.wasSuccessful(),
               "scope": "isolated fixtures; actual frozen supply/controller functions; no dispatch, model, production mutation",
               "windows_rollback_proved": False, "formal_acceptance": False,
               "sources": {str(Path(m.__file__).relative_to(C)): sha(Path(m.__file__).read_bytes()) for m in (supply, controller)}}
    (HERE / "tests.json").write_bytes(encoded(receipt))
    print(output.getvalue())
    raise SystemExit(not result.wasSuccessful())
