"""Local transport review; no model, dispatch, signatures or authority emulation."""
import copy
import importlib.util
from pathlib import Path
import sys
import unittest

BASE = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("transport_builder_fixture", BASE / "transport-initial-r12/test_transport_initial.py")
B = importlib.util.module_from_spec(spec)
spec.loader.exec_module(B)
M, SM = B.candidate, B.migration
PREIMAGE = BASE / "closure-r12/preimage"
sys.path.append(str(PREIMAGE / "10_scripts"))
import research_supply_versions as V
import research_development_supply as S
REQUEST = PREIMAGE / "11_packages/research_supply/economic-loop-c01-finite-governed-successor-12/requests/001/request.json"
DECISION = REQUEST.with_name("decision.json")


class IndependentTransport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = B.actual()
        cls.old_raw = REQUEST.read_bytes()
        cls.old = M.load(cls.old_raw)
        cls.source60 = M.load((BASE / "closure-r12/source60-manifest.actual.json").read_bytes())

    def marked_task(self):
        context = B.marked(self.data)
        return M.build_initial_material_request(self.data["policy"], 2, context,
            self.data["observations"], B.grammar_prefix(self.data))

    def test_actual_request001_exact_original_and_candidate_reconstruction(self):
        data = dict(self.data, sequence=1, context=copy.deepcopy(self.old["context"]))
        observations = self.old["task"]["params"]["input_artifact"]["observations"][:-1]
        prefix = B.grammar_prefix(data)
        before = REQUEST.read_bytes(), DECISION.read_bytes()
        for material in (B.original, M):
            task = material.build_initial_material_request(data["policy"], 1, data["context"], observations, prefix)
            self.assertEqual(material.encoded(task), material.encoded(self.old["task"]))
        self.assertEqual((REQUEST.read_bytes(), DECISION.read_bytes()), before)

    def test_full_initial_builder_marked_roundtrip_no_budget_raise(self):
        task = self.marked_task()
        view = task["params"]["input_artifact"]["observations"][-1]["projection"]
        projection = self.data["context"]["material_projection"]
        restored = M.reconstruct_initial_grid(view, projection)
        self.assertEqual(M.encoded(restored), M.encoded(projection))
        for key in ("timeout_seconds", "require_research_profile", "require_research_worker_identity"):
            self.assertEqual(task["params"][key], self.old["task"]["params"][key])
        changed_params = {"challenge_nonce", "research_request", "input_artifact", "dedup_key", "supply_sequence"}
        self.assertEqual({k: v for k, v in task["params"].items() if k not in changed_params},
                         {k: v for k, v in self.old["task"]["params"].items() if k not in changed_params})
        for key in ("task_type", "target_node", "priority", "required_capabilities", "require_worker_version"):
            self.assertEqual(task[key], self.old["task"][key])
        self.assertEqual((M.MAX_PROMPT_UTF8, M.MAX_ARGV_UTF16, M.ARGV_PATH_ALLOWANCE), (27000, 30000, 2048))
        self.assertEqual(M.request_transport_proof(task)["conservative_argv_utf16_units"], 29628)

    def test_equal_numeric_value_different_encoding_is_accepted_countercase(self):
        task = self.marked_task()
        view = copy.deepcopy(task["params"]["input_artifact"]["observations"][-1]["projection"])
        source = self.data["context"]["material_projection"]
        changed = False
        for row in view["ohlcv"]["rows"]:
            for index, value in enumerate(row):
                if type(value) is int:
                    row[index] = float(value)
                    changed = True
                    break
                if type(value) is float and value.is_integer():
                    row[index] = int(value)
                    changed = True
                    break
            if changed:
                break
        self.assertTrue(changed, "need exact-value alternate numeric encoding")
        restored = M.reconstruct_initial_grid(view, source)
        self.assertEqual(restored, source)
        self.assertNotEqual(M.encoded(restored), M.encoded(source))

    def test_marked_and_unmarked_paths_do_not_mutate_input(self):
        context = B.marked(self.data)
        before = M.encoded(context)
        M.build_initial_material_request(self.data["policy"], 2, context,
            self.data["observations"], B.grammar_prefix(self.data))
        self.assertEqual(M.encoded(context), before)

    def test_source60_epoch_and_policy12_are_distinct_exact_three_change(self):
        pins = self.source60["consumer_migration_scope"]["replacement_source_pins"]
        self.assertEqual(len(pins), 24)
        for name, pin in pins.items():
            with self.subTest(source=name):
                self.assertEqual(M.sha((PREIMAGE / "10_scripts" / name).read_bytes()), pin)
        policy = M.load((PREIMAGE / "11_packages/research_supply/economic-loop-c01-finite-governed-successor-12/policy.json").read_bytes())
        current = M.load((PREIMAGE / "09_configs/research_programs_v1.json").read_bytes())["development_supply"]
        self.assertNotIn("consumer_migration", current)
        self.assertEqual(self.source60["consumer_migration_scope"]["policy_id"], "economic-loop-c01-finite-governed-successor-11")
        new = dict(pins)
        for name in SM.INITIAL_TRANSPORT_CHANGED:
            new[name] = M.sha((BASE / "transport-initial-r12/candidate" / name).read_bytes())
        scope = dict(original_source_pins=pins, replacement_source_pins=new,
            original_descriptors={name: policy[name] for name in SM.DESCRIPTORS})
        self.assertTrue(SM.transport_source_binding(policy, scope, pins))
        for mutated in (dict(scope, original_descriptors=self.source60["consumer_migration_scope"]["replacement_descriptors"]),
                        dict(scope, replacement_source_pins=dict(new, unexpected_source="0" * 64)),
                        dict(scope, replacement_source_pins=dict(new, research_material_projection=M.sha(b"extra name")))):
            with self.assertRaises(ValueError):
                SM.transport_source_binding(policy, mutated, pins)

    def test_real_reader_no_migration_no_authority_emulation(self):
        self.assertEqual(M.sha(Path(V.__file__).read_bytes()),
                         M.sha((PREIMAGE / "10_scripts/research_supply_versions.py").read_bytes()))
        self.assertEqual(M.sha(Path(S.__file__).read_bytes()),
                         M.sha((BASE / "transport-initial-r12/candidate/research_development_supply.py").read_bytes()))
        policy = self.data["policy"]
        context = copy.deepcopy(self.data["context"])
        before = M.encoded(context)
        self.assertIsNone(SM.resolve(PREIMAGE, policy))
        self.assertIsNone(SM.initial_transport_marker(PREIMAGE, policy, 2, context))
        S.bind_prospective_initial_transport(PREIMAGE, policy, 2, context)
        self.assertEqual(M.encoded(context), before)
        with self.assertRaisesRegex(ValueError, "unqualified_initial_transport"):
            SM.verify_initial_transport(PREIMAGE, policy, 2, B.marked(self.data))
        source = {"manifest": SM.SOURCE60_MANIFEST, "signature": SM.SOURCE60_SIGNATURE,
                  "registry_event_id": SM.SOURCE60_EVENT_ID}
        for field in source:
            bad = copy.deepcopy(source)
            if field == "registry_event_id":
                bad[field] = "0" * 64
            else:
                bad[field]["sha256"] = "0" * 64
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "source60_exact_identity"):
                SM.accepted_source60(PREIMAGE, bad)


if __name__ == "__main__":
    unittest.main(verbosity=2)
