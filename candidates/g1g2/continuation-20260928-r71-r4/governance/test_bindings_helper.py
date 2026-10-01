"""Targeted fixture preflight tests; synthetic qualref stays inside each temp root."""
import base64
import copy
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
B = HERE.parents[1]
F = B.parent / "economic-loop-ascent-20260919/continuation-01/r48-continuation/r55-successor-closure/material-source.json"
FRESH = B / "fresh-dependencies"
spec = importlib.util.spec_from_file_location("bindings_helper", HERE / "bindings-helper.py")
H = importlib.util.module_from_spec(spec)
sys.dont_write_bytecode = True
spec.loader.exec_module(H)
SOURCE = H.decode(F.read_bytes())


class BindingsHelperTests(unittest.TestCase):
    def setUp(self):
        (HERE / "bindings-helper-test-runs").mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=HERE / "bindings-helper-test-runs")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        for name, pin in H.PINS.items():
            raw = (B / "research/candidate" / (name + ".py")).read_bytes()
            self.assertEqual(H.sha(raw), pin)
            self.write("10_scripts/" + name + ".py", raw)
        self.write(H.POLICY_REF["path"], (FRESH / H.POLICY_REF["path"]).read_bytes())
        self.policy = H.decode((self.root / H.POLICY_REF["path"]).read_bytes())
        for key in ("mission_source", "template"):
            ref = self.policy[key]
            self.write(ref["path"], (FRESH / ref["path"]).read_bytes())
        for ref in SOURCE["descriptor"]["source_inputs"].values():
            self.write(ref["path"], H.embedded(SOURCE, ref))
        self.qual = self.put("04_reports/fixture/real-argument-not-production-qualification.json", {"test_fixture_only": True})
        self.put("09_configs/research_programs_v1.json", {"development_supply": {"enabled": True, **H.POLICY_REF}})
        for n, status in ((1, "PROPOSAL_REJECTED"), (2, "HONEST_ABSTAIN")):
            path = str(Path(H.POLICY_REF["path"]).parent / "requests" / str(n).zfill(3))
            self.put(path + "/request.json", {"sequence": n, "policy_sha256": H.digest(self.policy), "test_fixture_only": True})
            self.put(path + "/decision.json", {"status": status, "test_fixture_only": True})

    def write(self, path, raw):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(raw)
        return {"path": path, "sha256": H.sha(raw)}

    def put(self, path, value):
        return self.write(path, H.encoded(value))

    def run_probe(self, **kwargs):
        return H.run(self.root, F, [self.qual], **kwargs)

    def snapshot(self):
        return {str(p.relative_to(self.root)): H.sha(p.read_bytes()) for p in self.root.rglob("*") if p.is_file()}

    def blocked(self, result, reason):
        self.assertEqual(result["status"], "BLOCKED", result)
        self.assertTrue(any(reason in r["reason"] for r in result["blockers"]), result["blockers"])
        self.assertNotIn("material_bindings", result)
        self.assertNotIn("build_artifacts", result)

    def test_exact_retained_inputs_and_reviewed_scope(self):
        before = self.snapshot()
        result = self.run_probe()
        self.assertEqual(result["status"], "READY_TO_STAGE_NOT_REGISTERED", result["blockers"])
        self.assertEqual(result["material_bindings"]["source_inputs"], SOURCE["descriptor"]["source_inputs"])
        self.assertEqual(result["material_bindings"]["qualification_references"], [self.qual])
        self.assertEqual(result["policy_authority"], self.policy["mission_source"])
        values = [H.decode(base64.b64decode(a["content_base64"])) for a in result["build_artifacts"]]
        spec, projection = values
        self.assertEqual(spec["selector"], {"bars": 48, "mode": "fixed_end_contiguous", "end_exclusive_ms": 1783814400000})
        self.assertEqual(spec["feature_bindings"], [H.FEATURE])
        self.assertEqual(spec["authority_reference"], self.policy["mission_source"])
        self.assertEqual(len(projection["feature_materials"][0]["rows"]), 48)
        self.assertEqual(projection["feature_materials"][0]["time_semantics"]["signal_lag_min_bars"], 1)
        self.assertEqual(before, self.snapshot())

    def test_builder_staged_bytes_verify_read_only(self):
        plan = self.run_probe()
        self.blocked(self.run_probe(verify_staged=True), "missing_file")
        for artifact in plan["build_artifacts"]:
            raw = base64.b64decode(artifact["content_base64"])
            self.assertEqual(H.sha(raw), artifact["sha256"])
            self.assertTrue(artifact["path"].startswith(H.GOVERNANCE_REL + "/"))
            self.write(artifact["path"], raw)
        before = self.snapshot()
        result = self.run_probe(verify_staged=True)
        self.assertEqual(result["status"], "VERIFIED_STAGED_NOT_REGISTERED", result["blockers"])
        self.assertEqual(before, self.snapshot())

    def test_missing_qualification_is_precise_blocker_not_synthetic(self):
        result = H.run(self.root, F, [])
        self.blocked(result, "real_builder_qualification_references_required")

    def test_bad_qualification_hash(self):
        self.qual["sha256"] = "0" * 64
        self.blocked(self.run_probe(), "reference_hash_mismatch")

    def test_no_bundle_custody_fallback(self):
        ref = SOURCE["descriptor"]["source_inputs"]["bundle"]
        (self.root / ref["path"]).unlink()
        result = self.run_probe()
        self.blocked(result, "missing_file")
        self.assertTrue(any(r["id"] == "native_bundle" for r in result["blockers"]))

    def test_unapproved_retained_source_rejected(self):
        path = self.root / "changed-material-source.json"
        self.write(path.name, F.read_bytes() + b"\n")
        self.blocked(H.run(self.root, path, [self.qual]), "retained_source_pin_mismatch")

    def test_current_predecessor_pin_must_match(self):
        self.write(H.POLICY_REF["path"], H.encoded(dict(self.policy, enabled=False)))
        self.blocked(self.run_probe(), "reference_hash_mismatch")

    def test_baseline_native_material_modules_are_not_unlock(self):
        name = "research_material_projection.py"
        self.write("10_scripts/" + name, (B / "fresh-source/10_scripts" / name).read_bytes())
        result = self.run_probe()
        self.blocked(result, "reference_hash_mismatch")
        row = next(r for r in result["blockers"] if r["id"] == "native_module_research_material_projection")
        self.assertEqual(row["actual_sha256"], "facfeaa9d246df19a2d7f7f64b37d270491e57a92451a85f007de78beba58032")

    def test_changed_round_status_or_unfinished_publication_blocks(self):
        path = str(Path(H.POLICY_REF["path"]).parent / "requests/002")
        self.put(path + "/decision.json", {"status": "PROGRAM_PUBLISHED"})
        self.put(path + "/registry-after.json", {"test_fixture_only": True})
        result = self.run_probe()
        self.blocked(result, "prior_round_state_changed")
        self.assertTrue(any(r["reason"] == "unexpected_publication_or_extra_round" for r in result["blockers"]))

    def test_pointer_drift_is_targeted_not_global_inventory(self):
        self.put("09_configs/research_programs_v1.json", {"development_supply": {"path": "foreign", "sha256": "0" * 64}})
        self.blocked(self.run_probe(), "current_supply_pointer_changed")

    def test_no_glob_or_scandir_probe(self):
        with patch.object(Path, "glob", side_effect=AssertionError("no inventory")), \
             patch.object(Path, "rglob", side_effect=AssertionError("no inventory")):
            result = self.run_probe()
        self.assertEqual(result["status"], "READY_TO_STAGE_NOT_REGISTERED")

    def test_staged_tamper_cannot_be_rehashed_into_approval(self):
        result = self.run_probe()
        for a in result["build_artifacts"]:
            self.write(a["path"], base64.b64decode(a["content_base64"]))
        projection = result["build_artifacts"][1]
        value = H.decode(base64.b64decode(projection["content_base64"]))
        value["feature_materials"][0]["rows"][0][1] += 1
        self.put(projection["path"], value)
        self.blocked(self.run_probe(verify_staged=True), "reference_hash_mismatch")

    def test_qualification_escape_and_symlink_fail(self):
        self.qual["path"] = "../escape"
        self.blocked(self.run_probe(), "relative_path_required")
        self.qual["path"] = "alias.json"
        (self.root / "alias.json").symlink_to(self.root / H.POLICY_REF["path"])
        self.blocked(self.run_probe(), "physical_path_required")

    def test_cli_readonly_native_preflight_and_negative_exit(self):
        command = [sys.executable, "-B", str(HERE / "bindings-helper.py"), "--root", str(self.root), "--retained-source", str(F)]
        before = self.snapshot()
        result = subprocess.run(command + ["--qualification", self.qual["path"], self.qual["sha256"]],
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        report = H.decode(result.stdout)
        self.assertEqual(report["status"], "READY_TO_STAGE_NOT_REGISTERED")
        missing = subprocess.run(command, capture_output=True, text=True, timeout=20)
        self.assertEqual(missing.returncode, 2, missing.stderr)
        self.blocked(H.decode(missing.stdout), "real_builder_qualification_references_required")
        self.assertEqual(before, self.snapshot())

    def test_frozen_adapter_and_deltas_untouched(self):
        manifest = H.decode((HERE / "candidate-manifest.json").read_bytes())
        for row in manifest["outputs"]:
            self.assertEqual(H.sha((HERE / row["path"]).read_bytes()), row["sha256"])
        self.assertEqual(H.sha((HERE / "research_development_operational_allocation.py").read_bytes()),
                         "6d18e4acf3298298da9f2e740a7a94bdf4b6f48b5dfb8b9f31d68fe5a0f66ce5")


if __name__ == "__main__":
    log = io.StringIO()
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(BindingsHelperTests))
    report = {"tests": result.testsRun, "passed": result.wasSuccessful(), "failures": len(result.failures), "errors": len(result.errors),
              "helper_sha256": H.sha((HERE / "bindings-helper.py").read_bytes()), "retained_source_sha256": H.sha(F.read_bytes()),
              "native_module_pins": H.PINS, "production_operations": 0, "frozen_candidate_changed": False,
              "test_scope": "retained real material/policy + synthetic isolated current pointer, round state and qualification argument",
              "not_proven": ["live Hub source state", "actual Builder qualification", "registration readiness"]}
    (HERE / "bindings-helper-test-results.json").write_bytes(H.encoded(report))
    (HERE / "bindings-helper-test-results.log").write_text(log.getvalue())
    print(log.getvalue()); print(H.encoded(report).decode())
    raise SystemExit(not result.wasSuccessful())
