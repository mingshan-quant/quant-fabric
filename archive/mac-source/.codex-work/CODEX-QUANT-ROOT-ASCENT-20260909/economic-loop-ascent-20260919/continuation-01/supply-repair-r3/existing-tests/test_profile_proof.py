"""Offline v122 profile custody cases; never starts Worker or a model."""
import copy
import json
import unittest

from test_request_binding import RequestFixture
import research_development_supply as supply
import research_development_supply_contract as contract


class ProfileProofTests(RequestFixture):
    def setUp(self):
        super().setUp()
        self.policy["budget"]["max_model_seconds"] = 240
        self.policy["worker_version"] = "1.1.23.122"
        self.policy["worker_identity"] = {"version": "1.1.23.122", "source_hash": "a"*64,
                                          "package_hash": "b"*64, "manifest_identity_hash": "c"*64}
        self.policy["research_profile"] = {
            "contract": "qf_research_only_profile_v122", "guard_sha256": "d"*64, "pins_sha256": "e"*64,
            "policy": {"contract": "qf_research_only_profile_v122", "max_requests": 1, "max_tokens": 8192,
                       "max_output_bytes": 131072, "timeout_seconds": 240, "tools": [], "retries": 0}}
        policyref = self.put("policy.json", self.policy)
        registry = json.loads((self.root / supply.REGISTRY).read_bytes())
        registry["development_supply"].update(policyref)
        self.put(str(supply.REGISTRY), registry)
        self.task = contract.model_request(self.policy, 1, self.context, [])
        self.request.update(task=self.task, policy_sha256=contract.digest(self.policy))
        self.save_request()

    def profile_history(self, mutate=None):
        history = self.evidence()
        path = self.root / "03_evidence/inbox/fixture.json"
        body = json.loads(path.read_bytes())
        ev = body["evidence"]
        ev.update(input_binding_valid=True, helper_execution_valid=True, research_profile_guard_valid=True)
        # Hashes are synthetic binding fixtures, not an actual guard execution.
        input_sha = contract.digest({"task_id": self.task["task_id"], "params": self.task["params"]})
        ev["input_request_sha256"] = input_sha
        ev["model_response"]["input_request_sha256"] = input_sha
        prompt_sha = contract.sha(self.task["params"]["research_request"].encode())
        response_sha = contract.sha(contract.encoded(ev["model_response"]))
        profile = self.policy["research_profile"]
        proof = {"contract": profile["contract"], "completed": True, "model_requests": 1,
                 "request_attempts": 1, "tool_schemas": 0, "policy": copy.deepcopy(profile["policy"]),
                 "input_sha256": input_sha, "nonce_sha256": contract.sha(self.task["params"]["challenge_nonce"].encode()),
                 "prompt_sha256": prompt_sha, "response_sha256": response_sha,
                 "request_max_tokens": 8192, "output_tokens": 128,
                 "identity": {"guard_sha256": profile["guard_sha256"], "pins_sha256": profile["pins_sha256"]}}
        ev["research_artifact"] = {"prompt_sha256": prompt_sha,
                                   "run": {"stdout_sha256": response_sha, "profile_proof": proof}}
        history["evidence_index"][0]["producer_attestation"]["runtime_identity"] = {
            "worker_version": self.policy["worker_identity"]["version"],
            **{k:v for k,v in self.policy["worker_identity"].items() if k != "version"}}
        if mutate:
            mutate(ev, proof, history)
        ref = self.put("03_evidence/inbox/fixture.json", body)
        history["evidence_index"][0]["content_sha256"] = ref["sha256"]
        return history

    def receive(self, mutate=None):
        return supply.received_proposal(self.root, self.request, self.profile_history(mutate))

    def test_profile_task_pins_and_valid_proof_received(self):
        self.assertEqual(self.task["params"]["require_research_profile"], self.policy["research_profile"])
        self.assertEqual(self.task["params"]["require_research_worker_identity"], self.policy["worker_identity"])
        self.assertEqual(self.task["params"]["timeout_seconds"], 240)
        supply.validate_request(self.task, self.root)
        self.assertEqual(self.receive()["status"], "RECEIVED")

    def test_unauthorized_tool_schema_or_retry_rejected(self):
        cases = [("tool_schemas", 1), ("request_attempts", 2), ("model_requests", 2), ("completed", False)]
        for key, value in cases:
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.receive(lambda ev,p,h: p.update({key: value}))

    def test_mismatched_profile_policy_rejected(self):
        cases = [("tools", ["shell"]), ("retries", 1), ("max_requests", 2),
                 ("max_tokens", 8193), ("timeout_seconds", 241)]
        for key, value in cases:
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.receive(lambda ev,p,h: p["policy"].update({key: value}))

    def test_mismatched_contract_guard_and_pins_rejected(self):
        with self.assertRaises(ValueError):
            self.receive(lambda ev,p,h: p.update(contract="foreign-contract"))
        for key in ("guard_sha256", "pins_sha256"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.receive(lambda ev,p,h: p["identity"].update({key: "f"*64}))

    def test_worker_runtime_must_match_frozen_four_part_identity(self):
        for key in ("worker_version", "source_hash", "package_hash", "manifest_identity_hash"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "runtime_identity"):
                self.receive(lambda ev,p,h: h["evidence_index"][0]["producer_attestation"]["runtime_identity"].update({key: "foreign"}))

    def test_false_guard_flags_rejected(self):
        for key in ("input_binding_valid", "helper_execution_valid", "research_profile_guard_valid"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.receive(lambda ev,p,h: ev.update({key: False}))

    def test_input_nonce_prompt_and_output_hash_mismatch_rejected(self):
        for key in ("input_sha256", "nonce_sha256", "prompt_sha256", "response_sha256"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.receive(lambda ev,p,h: p.update({key: "f"*64}))

    def test_model_echo_input_hash_mismatch_rejected(self):
        with self.assertRaises(ValueError):
            self.receive(lambda ev,p,h: ev["model_response"].update(input_request_sha256="f"*64))

    def test_output_token_count_strict_bounded_integer(self):
        for value in (True, False, "1", 1.0, -1, 8193, None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.receive(lambda ev,p,h: p.update(output_tokens=value))

    def test_model_request_and_attempt_counts_are_not_booleans(self):
        for key, value in (("model_requests", True), ("request_attempts", True), ("tool_schemas", False)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.receive(lambda ev,p,h: p.update({key: value}))

    def test_missing_matching_input_bindings_not_valid_proof(self):
        def missing(ev, proof, history):
            proof.pop("input_sha256")
            ev.pop("input_request_sha256")
            ev["model_response"].pop("input_request_sha256")
        with self.assertRaises(ValueError):
            self.receive(missing)

    def test_missing_matching_prompt_bindings_not_valid_proof(self):
        def missing(ev, proof, history):
            proof.pop("prompt_sha256")
            ev["research_artifact"].pop("prompt_sha256")
        with self.assertRaises(ValueError):
            self.receive(missing)

    def test_missing_matching_output_bindings_not_valid_proof(self):
        def missing(ev, proof, history):
            proof.pop("response_sha256")
            ev["research_artifact"]["run"].pop("stdout_sha256")
        with self.assertRaises(ValueError):
            self.receive(missing)


if __name__ == "__main__":
    unittest.main(verbosity=2)
