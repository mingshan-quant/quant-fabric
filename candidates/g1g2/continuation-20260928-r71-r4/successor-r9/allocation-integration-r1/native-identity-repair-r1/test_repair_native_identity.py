"""Actual downloaded choice/capture custody plus offline identity-only negative tests."""
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
OWN = HERE.parent
R9 = OWN.parent
ACTUAL = R9 / "actual-hub-run03/installed-finite-intake-r1"
CAP = ACTUAL / "capture/a849bc038bc8f738644c5396a2c987c538a1f3df923ddd67d3ce8f395a7b1564/fbfd19a6437536dea6f10c0c8d606ca02ba6c258ccab707029e6a8cf62cbddf9"
INTAKE_SHA = "42ff9ad158c4192062b8465645a03df1947d22ccb33932635324af0134d718a6"
CHOICES_SHA = "59050a9c7474309aa86bd27bd4933f7916c75481a9d4770dfbe178b55d26e65b"
CAPTURE_SHA = "16d5f057675faf275f99d46e020aebb18c185f6ba00f8a62c77925081d5c5fc6"
NOW = datetime(2026, 9, 29, 0, 17, tzinfo=timezone.utc)


def guard(event, args):
    if event.startswith("socket.") or event in {"subprocess.Popen", "os.system"}:
        raise AssertionError("NO_NETWORK_OR_PROCESS")
    if event == "open":
        path, mode, flags = args
        if ((mode and any(c in mode for c in "wax+")) or flags & (1 | 2 | 64 | 512 | 1024)):
            if not isinstance(path, int) and not Path(path).resolve().is_relative_to(HERE):
                raise AssertionError("WRITE_OUTSIDE_NEW_SUBDIRECTORY")


sys.addaudithook(guard)
sys.path[:0] = [str(OWN / "10_scripts"), str(R9 / "versioned-integration-r2/10_scripts"),
               str(R9 / "hub-versioned-source/snapshot/10_scripts")]
import research_development_finite_allocation as F
import repair_native_identity as R


class RepairTests(unittest.TestCase):
    def setUp(self):
        self.raw = R.pinned(ACTUAL / "choices.native.json", CHOICES_SHA)
        self.old = R.N.decode(self.raw)
        self.intake_raw = R.pinned(ACTUAL / "intake.json", INTAKE_SHA)
        self.intake = R.N.decode(self.intake_raw)
        self.temp = tempfile.TemporaryDirectory(prefix="custody-test-", dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        report = self.root / "04_reports/original"
        report.mkdir(parents=True)
        for name in ("intake.json", "choices.native.json"):
            shutil.copyfile(ACTUAL / name, report / name)
        self.cap = report / "capture"
        self.cap.mkdir()
        for name in ("receipt.json", "execution.json", "manifest.json", "stdout.raw", "stderr.raw", "result.jsonl"):
            shutil.copyfile(CAP / name, self.cap / name)
        self.args = SimpleNamespace(intake=report / "intake.json", intake_sha256=INTAKE_SHA,
            choices=report / "choices.native.json", choices_sha256=CHOICES_SHA,
            capture_receipt=self.cap / "receipt.json", capture_sha256=CAPTURE_SHA,
            session_id="20260929_081449_2a8c7c", out=self.root / "04_reports/repair")
        for module in (R.N, R):
            p = patch.object(module, "datetime", SimpleNamespace(now=lambda tz: NOW))
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.originals_unchanged)

    def originals_unchanged(self):
        self.assertEqual(R.N.sha((ACTUAL / "choices.native.json").read_bytes()), CHOICES_SHA)
        self.assertEqual(R.N.sha((ACTUAL / "intake.json").read_bytes()), INTAKE_SHA)
        self.assertEqual(R.N.sha((CAP / "receipt.json").read_bytes()), CAPTURE_SHA)
        self.assertEqual(R.N.sha((OWN / "prepare_native_intake.py").read_bytes()), R.HELPER_SHA)
        self.assertEqual(R.N.sha((OWN / "intake-release.json").read_bytes()), R.RELEASE_SHA)

    def test_actual_capture_exact_final_session_and_complete_exit0(self):
        proof = R.N.native_capture(self.root, self.args.capture_receipt, CAPTURE_SHA,
                                   INTAKE_SHA, self.raw, R.MISSION)
        self.assertEqual(len(self.raw), 634)
        self.assertEqual(proof["session_id"], self.args.session_id)
        self.assertEqual(proof["execution"]["native_exit_code"], 0)
        self.assertTrue(proof["execution"]["raw_complete"])

    def test_actual_choice_has_exactly_two_independent_blockers(self):
        errors = R.inspect_choices(F, self.intake, self.old, NOW)
        self.assertEqual([(e["field"], e["kind"]) for e in errors],
            [("policy_id", "identity"), ("caps.max_model_seconds", "non_identity")])
        with self.assertRaisesRegex(ValueError, "new_policy_identity"):
            R.N.fill(F, self.intake, self.old)
        # Diagnostic in-memory probe only. Never written or treated as native output.
        probe = copy.deepcopy(self.old)
        probe["policy_id"] = "economic-loop-c01-finite-SYNTHETIC"
        with self.assertRaisesRegex(ValueError, "supply_budget:max_model_seconds"):
            R.N.fill(F, self.intake, probe)

    def test_combined_scope_ready_but_selects_no_value(self):
        scope, ready = R.correction_scope(F, self.intake, self.old)
        self.assertTrue(ready)
        self.assertEqual(scope["status"], "READY_FOR_NATIVE_CORRECTION")
        self.assertEqual(scope["max_model_seconds_choice_range"],
                         {"minimum": 240, "maximum": 300, "unit": "seconds_per_call"})
        self.assertNotIn("corrected_choices", scope)
        self.assertEqual(self.old["caps"]["max_model_seconds"], 600)
        self.assertFalse(self.args.out.exists())

    def test_additional_output_profile_problem_blocks_scope_and_is_reported(self):
        probe = copy.deepcopy(self.old)
        probe["caps"]["max_output_tokens_per_call"] = 4096
        scope, ready = R.correction_scope(F, self.intake, probe)
        self.assertFalse(ready)
        self.assertIn("research_profile.max_tokens", [e["field"] for e in scope["all_preflight_errors"]])

    def test_real_cap_ranges_and_pinned_profile_cover_all_choice_constraints(self):
        for field, value in (("max_proposals", 13), ("max_economic_executions", -1),
                ("max_model_seconds", 600), ("max_task_seconds", 1801),
                ("max_concurrent_executions", True), ("max_output_tokens_per_call", 8191)):
            probe = copy.deepcopy(self.old)
            probe["caps"][field] = value
            errors = R.inspect_choices(F, self.intake, probe, NOW)
            self.assertTrue(any(field in e["field"] or "research_profile" in e["field"] for e in errors))
        probe = copy.deepcopy(self.old)
        probe["caps"]["max_model_seconds"] = 60
        self.assertTrue(any(e["field"] == "research_profile.timeout_seconds"
                            for e in R.inspect_choices(F, self.intake, probe, NOW)))

    def test_identity_grammar_edges_against_real_consumer(self):
        for suffix, valid in (("A", True), ("A" * 41, True), ("A" * 42, False),
                              ("_A", False), ("A/B", False), ("A B", False)):
            probe = copy.deepcopy(self.old)
            probe["policy_id"] = F.PREFIX + suffix
            errors = R.inspect_choices(F, self.intake, probe, NOW)
            self.assertEqual(not any(e["field"] == "policy_id" for e in errors), valid)
            if valid:
                F.directory({"policy_id": probe["policy_id"]})
            else:
                with self.assertRaises(ValueError):
                    F.directory({"policy_id": probe["policy_id"]})

    def test_source_alias_dates_booleans_and_unknown_fields_failclosed(self):
        for field, value in (("resource_source_ids", ["context_only:1"]),
                ("resource_source_ids", ["governance_candidates:1"] * 2),
                ("at_utc", "2026-09-30T00:16:25Z"), ("not_before", "2026-09-29T00:16:25"),
                ("expires_at", "2026-09-29T00:16:24Z"), ("allocate", 1), ("unknown", "field")):
            probe = copy.deepcopy(self.old)
            probe[field] = value
            self.assertTrue(any(e["field"] not in ("policy_id", "caps.max_model_seconds")
                                for e in R.inspect_choices(F, self.intake, probe, NOW)))

    def test_only_policy_and_incompatible_model_cap_may_change(self):
        probe = copy.deepcopy(self.old)
        probe["policy_id"] = F.PREFIX + "SYNTHETIC"
        probe["caps"]["max_model_seconds"] = 300
        R.validate_revision(F, self.intake, self.old, probe)
        for field, value in (("decision_id", "OTHER"), ("resource_id", "OTHER"),
                ("expires_at", "2026-10-06T00:16:25Z"), ("resource_source_ids", ["governance_candidates:1"]),
                ("caps", {**probe["caps"], "max_task_seconds": 1700})):
            changed = {**probe, field: value}
            with self.assertRaisesRegex(ValueError, "repair_changed_immutable"):
                R.validate_revision(F, self.intake, self.old, changed)

    def test_narrowed_cap_real_consumer_accepts_only_profile_compatible_integers(self):
        for amount, valid in ((60, False), (239, False), (240, True), (300, True),
                              (301, False), (600, False), (601, False), (True, False), (300.0, False)):
            probe = copy.deepcopy(self.old)
            probe["policy_id"] = F.PREFIX + "SYNTHETIC"
            probe["caps"]["max_model_seconds"] = amount
            if valid:
                R.validate_revision(F, self.intake, self.old, probe)
                R.N.fill(F, self.intake, probe)
            else:
                with self.assertRaises(ValueError):
                    R.validate_revision(F, self.intake, self.old, probe)

    def test_withhold_and_extra_supersedes_fields_do_not_reach_original_packer(self):
        for probe in ({"allocate": False, "missing_authority_or_evidence": ["WITHHOLD"]},
                      {**self.old, "supersedes": CHOICES_SHA}):
            with self.assertRaisesRegex(ValueError, "repair_choice_fields"):
                R.validate_revision(F, self.intake, self.old, probe)

    def test_prompt_names_grammar_and_no_write_final_json_protocol(self):
        value = (HERE / "request.txt").read_text()
        self.assertIn("economic-loop-c01-finite-", value)
        self.assertIn("60..300 PER CALL (not total)", value)
        self.assertIn("Do not write files/scripts/configs", value)
        self.assertIn("FINAL response", value)
        self.assertIn(CHOICES_SHA, value)
        self.assertIn(CAPTURE_SHA, value)


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(RepairTests))
    report = dict(status="LOCAL_READONLY_CUSTODY_AND_CONTRACT_TESTS_NOT_AUTHORITY",
        tests_run=result.testsRun, failures=len(result.failures), errors=len(result.errors),
        original_intake_sha256=INTAKE_SHA, original_choices_sha256=CHOICES_SHA,
        original_capture_sha256=CAPTURE_SHA, frozen_helper_sha256=R.HELPER_SHA,
        sources={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in
            (HERE / "repair_native_identity.py", HERE / "test_repair_native_identity.py")},
        scope="Local exact capture copy; real production choice validators, no Hub installation claim.",
        hub_calls=0, native_calls=0, grants_created=0, signatures_created=0)
    (HERE / "verification.json").write_bytes(R.N.encoded(report))
    sys.exit(0 if result.wasSuccessful() else 1)
