"""Current fix and offline assembly review; no writes or authority emulation."""
import ast
import copy
import importlib.util
import json
from pathlib import Path
import shlex
import unittest

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
spec = importlib.util.spec_from_file_location("previous_transport_review", HERE / "test_independent_transport.py")
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)
M, SM = P.M, P.SM
spec = importlib.util.spec_from_file_location("readonly_transport_assembly", BASE / "transport-initial-r12/assemble_transport_candidate.py")
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)
M_SHA = "32e1686f7bdc152f623ab282291b93968825d1581fb231efd79228b505f7e66d"
SCOPE_SHA = "9e2f6079ee8df26a919c41a9d6ef0725c64b6340112fcf9185fe891d89cd76a1"


class CurrentTransport(P.IndependentTransport):
    # The original defect-observation method remains intact in the old file.
    test_equal_numeric_value_different_encoding_is_accepted_countercase = None

    def test_T1_same_actual_low_float_to_int_now_rejected(self):
        self.assertEqual(M.sha(Path(M.__file__).read_bytes()), M_SHA)
        task = self.marked_task()
        original_view = task["params"]["input_artifact"]["observations"][-1]["projection"]
        source = self.data["context"]["material_projection"]
        self.assertEqual(M.encoded(M.reconstruct_initial_grid(original_view, source)), M.encoded(source))
        view = copy.deepcopy(original_view)
        index = view["ohlcv"]["columns"].index("low")
        self.assertIs(type(view["ohlcv"]["rows"][0][index]), float)
        self.assertEqual(view["ohlcv"]["rows"][0][index], 62897.0)
        view["ohlcv"]["rows"][0][index] = 62897
        self.assertIs(type(view["ohlcv"]["rows"][0][index]), int)
        self.assertNotEqual(M.encoded(view), M.encoded(original_view))
        with self.assertRaisesRegex(ValueError, "initial_grid_exact_source"):
            M.reconstruct_initial_grid(view, source)

    def test_T1_different_source_numeric_encoding_also_rejected(self):
        task = self.marked_task()
        view = task["params"]["input_artifact"]["observations"][-1]["projection"]
        source = self.data["context"]["material_projection"]
        altered = copy.deepcopy(source)
        index = altered["ohlcv"]["columns"].index("low")
        altered["ohlcv"]["rows"][0][index] = 62897
        self.assertEqual(altered, source)
        self.assertNotEqual(M.encoded(altered), M.encoded(source))
        with self.assertRaisesRegex(ValueError, "initial_grid_exact_source"):
            M.reconstruct_initial_grid(view, altered)


class CurrentAssembly(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # build() is pure in-memory assembly; do not call assemble()/freeze().
        cls.built = A.build()
        cls.plan = json.loads((A.HERE / A.REVIEW / "assembly-plan.json").read_bytes())
        cls.manifest = json.loads((A.HERE / A.REVIEW / "qualification-manifest.candidate.json").read_bytes())

    def staged(self, ref):
        prefix = A.REL + "/"
        self.assertTrue(ref["path"].startswith(prefix))
        raw = (A.HERE / ref["path"][len(prefix):]).read_bytes()
        self.assertEqual(A.sha(raw), ref["sha256"])
        return raw

    def test_readonly_repeat_build_and_frozen_current_outputs(self):
        self.assertEqual(A.build(), self.built)
        self.assertEqual(A.sha(A.encoded(self.built["scope"])), SCOPE_SHA)
        self.assertEqual(self.staged(self.plan["source_scope_reference"]), A.encoded(self.built["scope"]))
        self.assertEqual(self.staged(self.plan["owner_scope_reference"]), A.encoded(self.built["owner"]))
        self.assertEqual(self.staged(self.plan["adapter"]), self.built["adapter"])
        for key, body in self.built["descriptors"].items():
            self.assertEqual(self.staged(self.plan["replacement_descriptors"][key]), body)
        self.assertEqual(len(self.manifest["files"]), 18)
        self.assertEqual(len({row["path"] for row in self.manifest["files"]}), 18)
        for row in self.manifest["files"]:
            self.assertEqual(len(self.staged({key: row[key] for key in ("path", "sha256")})), row["bytes"])

    def test_source60_policy12_no_prior_migration_exact_three_descriptors(self):
        scope, policy, source = self.built["scope"], self.built["policy"], self.built["source"]
        registry = json.loads((A.PREIMAGE / "09_configs/research_programs_v1.json").read_bytes())
        self.assertNotIn("consumer_migration", registry["development_supply"])
        self.assertEqual(source["consumer_migration_scope"]["policy_id"], "economic-loop-c01-finite-governed-successor-11")
        self.assertEqual(scope["policy_id"], "economic-loop-c01-finite-governed-successor-12")
        self.assertEqual(scope["source_authority"], A.SOURCE_AUTHORITY)
        self.assertEqual(scope["policy"], self.built["preconditions"]["policy"])
        self.assertTrue(SM.transport_source_binding(policy, scope, scope["original_source_pins"]))
        self.assertEqual(scope["original_descriptors"], {key: policy[key] for key in SM.DESCRIPTORS})
        self.assertEqual(set(scope["replacement_descriptors"]), set(SM.DESCRIPTORS))
        for key in SM.DESCRIPTORS:
            old = A.existing(policy[key])
            new = json.loads(self.staged(scope["replacement_descriptors"][key]))
            old_rows, new_rows = old.pop("sources"), new.pop("sources")
            self.assertEqual(old, new)
            self.assertEqual([row["path"] for row in old_rows], [row["path"] for row in new_rows])
            self.assertEqual(len({row["path"] for row in new_rows}), len(new_rows))
            for rows, pins in ((old_rows, scope["original_source_pins"]), (new_rows, scope["replacement_source_pins"])):
                for row in rows:
                    self.assertEqual(row["sha256"], pins[Path(row["path"]).name])
        prior = scope["prior_rejection"]
        self.assertEqual(prior["request"]["sha256"], M.sha(P.REQUEST.read_bytes()))
        self.assertEqual(prior["decision"]["sha256"], M.sha(P.DECISION.read_bytes()))

    def test_owner_adapter_exactly_SUPPLY_SHA256_only(self):
        old_path = A.R4 / "independent-review/pending-reconcile-r1/owner/pending_decision_adapter.py"
        old = old_path.read_bytes()
        new = self.staged(self.plan["adapter"])
        assignment = ("SUPPLY_SHA256 = '" + A.OLD["research_development_supply.py"] + "'").encode()
        replacement = ("SUPPLY_SHA256 = '" + self.built["replacement"]["research_development_supply.py"] + "'").encode()
        self.assertEqual(old.count(assignment), 1)
        self.assertEqual(new, old.replace(assignment, replacement, 1))
        self.assertEqual(ast.dump(ast.parse(new.replace(replacement, assignment, 1))), ast.dump(ast.parse(old)))
        supply_tree = ast.parse((A.HERE / "candidate/research_development_supply.py").read_bytes())
        observers = [node for node in supply_tree.body if isinstance(node, ast.FunctionDef) and node.name == "observer_candidate"]
        self.assertEqual(len(observers), 1)
        predicates = [node.value for node in ast.walk(observers[0]) if isinstance(node, ast.Assign)
                      and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                      and node.targets[0].id == "format_negative"]
        self.assertEqual(len(predicates), 1)
        expected = ast.parse("bool(planning) and planning[-1]['decision'].get('status')=='ORIGINAL_FORMAT_REJECTED_SEMANTIC_ABSTENTION'", mode="eval").body
        self.assertEqual(ast.dump(predicates[0]), ast.dump(expected))
        owner = copy.deepcopy(self.built["source"]["consumer_owner_scope"])
        old_hub = str(A.HUB / A.REL.rsplit("/transport-initial-r12", 1)[0] / "independent-review/pending-reconcile-r1/owner/pending_decision_adapter.py")
        self.assertEqual(owner["entrypoints"].pop(old_hub), A.sha(old))
        owner["entrypoints"][str(A.HUB / self.plan["adapter"]["path"])] = A.sha(new)
        self.assertEqual(owner, self.built["owner"])

    def test_four_launcher_plan_exact_source60_after_to_current_after(self):
        before_rows = {row["target"]: row for row in self.built["source"]["launcher_plan"]["launchers"]}
        after_rows = {row["target"]: row for row in self.plan["launchers"]}
        self.assertEqual(len(after_rows), 4)
        self.assertEqual(set(after_rows), set(before_rows))
        old_argv, new_argv = map(shlex.split, (self.built["old_prefix"], self.built["new_prefix"]))
        allowed = {old_argv.index(flag) + 1 for flag in ("--scope", "--scope-sha256", "--owner-scope", "--owner-scope-sha256")}
        self.assertEqual(len(old_argv), len(new_argv))
        self.assertEqual({i for i, (old, new) in enumerate(zip(old_argv, new_argv)) if old != new}, allowed)
        for target, row in after_rows.items():
            before = self.staged({"path": row["preimage_path"], "sha256": row["before_sha256"]})
            after = self.staged({"path": row["staged_path"], "sha256": row["after_sha256"]})
            self.assertEqual(row["before_sha256"], before_rows[target]["after_sha256"])
            captured = A.PREIMAGE / (str(Path(target).relative_to(A.HUB)) if Path(target).is_relative_to(A.HUB) else "__host__" + target)
            self.assertEqual(before, captured.read_bytes())
            self.assertEqual(before.count(self.built["old_prefix"].encode()), 1)
            self.assertEqual(after, before.replace(self.built["old_prefix"].encode(), self.built["new_prefix"].encode(), 1))
            self.assertEqual(after.count(self.built["new_prefix"].encode()), 1)
        self.assertEqual(self.plan["registry_before"], self.built["preconditions"]["original_registry"])

    def test_new_signed_source_release_boundary_stays_unproven(self):
        self.assertEqual(self.manifest["registry_role"], "CANDIDATE_NOT_SUBMITTABLE")
        self.assertEqual(self.manifest["consumer_migration_scope"], self.built["scope"])
        self.assertEqual(self.manifest["hmac_replay"], "NOT_RUN_ON_ACTUAL_HUB")
        self.assertEqual(self.manifest["scoped_review_resource"], "MISSING_REQUIRES_SEPARATE_TRANSPORT_DELEGATION")
        self.assertTrue(self.manifest["independent_acceptance_required"])
        self.assertFalse(self.manifest["production_writes"])
        self.assertFalse(self.manifest["economic_dispatch"])
        self.assertEqual(self.manifest["production_cas"], "REQUIRES_LIVE_PREIMAGE_AND_LOCKED_RECHECK")
        self.assertEqual(self.plan["source24_installation"], "NOT_DONE")
        self.assertFalse(self.plan["signature_written"])
        self.assertNotIn("acceptance", self.built["scope"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
