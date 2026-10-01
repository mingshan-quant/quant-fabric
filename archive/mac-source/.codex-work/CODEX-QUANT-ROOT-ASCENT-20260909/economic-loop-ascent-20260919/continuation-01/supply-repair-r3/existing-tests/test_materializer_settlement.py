"""Actual offline materializer policy errors must not strand model rounds.

Read-only retained template/input references come from the other sidecar's
fixture_inputs. Output, where produced, remains in this test's temporary root.
Program controllers and final publication remain fake.
"""
import copy
import json
from pathlib import Path
import sys
import types
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "supply"))
sys.path.insert(0, str(HERE.parent / "source/10_scripts"))
sys.path.insert(0, str(HERE.parent / "supply-materializer"))
import fixture_inputs
import research_development_publication as publication
import research_development_supply as supply
from test_request_binding import RequestFixture
from test_contract import proposal


class MaterializerSettlementTests(RequestFixture):
    def run_materializer(self, mutate, corrupt_template=False):
        _, template, material_policy, parent = fixture_inputs.inputs()
        if corrupt_template:
            template["task"]["sha256"] = "f" * 64
        # The retained fixture supplies real template bytes and compatible
        # worker hashes. Synthetic local authority references remain inert.
        self.policy.update(worker_identity=material_policy["worker_identity"],
                           risk_limits=material_policy["risk_limits"],
                           owner_contract="FIXTURE_NOT_AUTHORITY", batch_id="FIXTURE_NO_EXECUTION")
        policyref = self.put("policy.json", self.policy)
        registry = json.loads((self.root / supply.REGISTRY).read_bytes())
        registry["development_supply"].update(policyref)
        self.put(str(supply.REGISTRY), registry)
        self.task = supply.model_request(self.policy, 1, self.context, [])
        self.request.update(task=self.task, policy_sha256=supply.digest(self.policy))
        self.save_request()
        model = proposal()
        mutate(model["freqtrade_followup"]["execution_contract"])
        def response(ev):
            ev["model_response"] = {**model, "challenge_nonce": self.task["params"]["challenge_nonce"]}
        history = self.evidence(response)
        controller = types.ModuleType("research_program_controller")
        controller.program_runtime = lambda program, root: ({"status": "PROGRAM_COMPLETE"}, {})
        producer = types.ModuleType("deterministic_validator_metadata_artifact_producer")
        with patch.dict(sys.modules, {"research_program_controller": controller,
                "deterministic_validator_metadata_artifact_producer": producer}), \
             patch.object(supply, "canonical_request", return_value=history), \
             patch.object(publication, "template_for_parent", return_value=copy.deepcopy(template)), \
             patch.object(publication, "parent_context", return_value=copy.deepcopy(parent)), \
             patch.object(publication, "publish_transaction", return_value={"status": "PUBLISHED", "fixture": True}) as publish:
            supply.observer_candidate(self.root)
        return json.loads((self.directory / "decision.json").read_bytes()), publish.call_count

    def assert_rejected(self, mutate):
        decision, calls = self.run_materializer(mutate)
        self.assertEqual(decision["status"], "PROPOSAL_REJECTED")
        self.assertEqual(calls, 0, "Invalid model DSL must never reach registry publication")

    def test_true_valid_materializer_input_can_reach_fake_publication(self):
        decision, calls = self.run_materializer(lambda dsl: None)
        self.assertEqual(decision["status"], "PROGRAM_PUBLISHED")
        self.assertEqual(calls, 1)

    def test_stoploss_exceeds_actual_policy_settles_rejection(self):
        self.assert_rejected(lambda dsl: dsl["risk"].update(stoploss=-0.5))

    def test_unsupported_candle_column_settles_rejection(self):
        self.assert_rejected(lambda dsl: dsl["features"][0]["source"].update(column="unknown_external_column"))

    def test_partial_rolling_window_settles_rejection(self):
        self.assert_rejected(lambda dsl: dsl["features"][1]["transforms"][0].update(min_periods=2))

    def test_lookback_beyond_actual_policy_settles_rejection(self):
        self.assert_rejected(lambda dsl: dsl["features"][0]["transforms"][0].update(periods=300))

    def test_unknown_model_dsl_field_settles_rejection(self):
        self.assert_rejected(lambda dsl: dsl.update(secret_fetch="must_not_execute"))

    def test_corrupted_template_remains_system_fault_not_model_rejection(self):
        with self.assertRaisesRegex(ValueError, "reference_hash"):
            self.run_materializer(lambda dsl: None, corrupt_template=True)
        self.assertFalse((self.directory / "decision.json").exists())
        self.assertFalse((self.directory / "publication.json").exists())
