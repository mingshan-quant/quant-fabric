import copy
import hashlib
import json
from pathlib import Path
import unittest

from research_proposal_rejection import verified_malformed_proposal

HERE = Path(__file__).resolve().parent
RAW_PATH = HERE.parent / "child03-failure.json"
REQUEST_PATH = HERE / "expected-request.json"
RAW = json.loads(RAW_PATH.read_text())
EV = RAW["2"]
EXPECTED = json.loads(REQUEST_PATH.read_text())["task"]["params"]
R = ("research_artifact", "run")
P = R + ("profile_proof",)
F = R + ("profile_preflight",)


def put(value, path, replacement, delete=False):
    for k in path[:-1]:
        value = value[k]
    if delete:
        del value[path[-1]]
    else:
        value[path[-1]] = replacement


def rebound(ev):
    ev["output_envelope_sha256"] = hashlib.sha256(json.dumps(
        ev["research_artifact"], ensure_ascii=False, sort_keys=True).encode()).hexdigest()


class RejectionTests(unittest.TestCase):
    def reject_mutations(self, cases):
        for path, replacement in cases:
            with self.subTest(path=path, replacement=replacement):
                ev = copy.deepcopy(EV)
                put(ev, path, replacement)
                rebound(ev)
                before = copy.deepcopy(ev)
                self.assertIs(verified_malformed_proposal(ev, EXPECTED), False)
                self.assertEqual(ev, before)

    def test_real_consumed_malformed_proof_and_no_positive_claim(self):
        p = verified_malformed_proposal(EV, EXPECTED)
        self.assertIsInstance(p, dict)
        self.assertEqual(p["usage"]["completion_tokens"], 2095)
        self.assertEqual(p["output_bytes"], 8286)
        for k in ("proposal_valid", "economic_evidence", "retry_authorized", "refund_authorized"):
            self.assertIs(p[k], False)

    def test_success_and_schema_rejection_are_not_malformed_completion(self):
        self.assertIs(verified_malformed_proposal(RAW["1"], EXPECTED), False)
        self.reject_mutations([(("status_ok",), True),
                               (("research_artifact", "status_ok"), True),
                               (P + ("completed",), True),
                               (P + ("structured_output_valid",), True)])

    def test_auth_network_timeout_security_failure_codes_rejected(self):
        self.reject_mutations([(P + ("failure",), value) for value in (
            "AUTH_FAILED", "HTTP_401", "HTTP_429", "NETWORK_TIMEOUT", "QF_SECURITY_VIOLATION",
            "QF_STRUCTURED_OUTPUT_INVALID:extra", "", None)])

    def test_execution_timeout_nonterminal_and_wrong_exit_rejected(self):
        self.reject_mutations([(R + ("timeout",), True), (("probe", "timeout"), True),
                               (R + ("returncode",), 0), (R + ("returncode",), True),
                               (("probe", "returncode"), 1), (("probe", "stderr"), "network error"),
                               (P + ("finish_kind",), "length"), (P + ("turn_end_kind",), "error"),
                               (R + ("structured_output_complete",), True)])

    def test_empty_stdout_is_not_itself_proof(self):
        self.reject_mutations([(R + ("stdout_chars",), 1), (R + ("stdout_tail",), "{}"),
                               (R + ("stdout_sha256",), "a" * 64),
                               (R + ("stderr_tail",), "unrelated failure\n"),
                               (R + ("stderr_sha256",), "a" * 64),
                               (R + ("structured_decode_error",), "TimeoutError"),
                               (R + ("stdout_tail_truncated",), True)])

    def test_preflight_and_pinned_hashes_must_agree(self):
        self.reject_mutations([(F + ("status_ok",), False), (F + ("credentials_read_or_copied",), True),
                               (F + ("provider_config_changed",), True), (F + ("model_calls",), 1),
                               (F + ("guard_sha256",), "a" * 64), (F + ("pins_sha256",), "b" * 64),
                               (P + ("identity", "guard_sha256"), "a" * 64),
                               (P + ("identity", "pins_sha256"), "b" * 64),
                               (P + ("identity", "reviewed_packages"), []),
                               (F + ("failure_code",), "PRECHECK_UNKNOWN")])

    def test_one_request_no_retries_or_tools(self):
        self.reject_mutations([(P + (key,), n) for key in (
            "model_requests", "request_attempts", "wire_requests", "wire_effort_fields")
            for n in (0, 2, True, "1", None)])
        self.reject_mutations([(P + ("tool_schemas",), 1), (P + ("request_max_tokens",), 9000),
                               (P + ("policy", "retries"), 1)])

    def test_policy_and_completion_conflict_rejected(self):
        self.reject_mutations([(P + ("completion_policy", "thinking"), "enabled"),
                               (F + ("completion_policy_sha256",), "a" * 64),
                               (P + ("completion_policy_sha256",), "a" * 64),
                               (P + ("request_reasoning_effort",), "max"),
                               (P + ("wire_policy", "response_format"), "text"),
                               (P + ("wire_policy", "thinking"), "enabled")])

    def test_route_bound_to_wire_and_optional_frozen_route(self):
        self.reject_mutations([(P + ("selected_provider",), "other"),
                               (P + ("selected_model",), "other-model"),
                               (P + ("wire_policy", "model"), "other-model")])
        p = copy.deepcopy(EXPECTED)
        p["require_research_profile"]["approved_route"] = {"provider": "deepseek-official", "model": "deepseek-flash"}
        self.assertIsInstance(verified_malformed_proposal(EV, p), dict)
        p["require_research_profile"]["approved_route"]["model"] = "other-model"
        self.assertIs(verified_malformed_proposal(EV, p), False)

    def test_full_input_prompt_nonce_recomputed_not_self_asserted(self):
        self.reject_mutations([(("input_request_sha256",), "a" * 64),
                               (P + ("input_sha256",), "a" * 64),
                               (P + ("prompt_sha256",), "a" * 64),
                               (P + ("nonce_sha256",), "a" * 64),
                               (("received_artifact_sha256",), "a" * 64),
                               (("task_id",), "other-task"), (("node_id",), "other-node")])
        for key in ("challenge_nonce", "research_request", "dedup_key"):
            p = copy.deepcopy(EXPECTED)
            p[key] += "changed"
            self.assertIs(verified_malformed_proposal(EV, p), False)

    def test_session_attribution_and_usage_conservation(self):
        self.reject_mutations([(R + ("usage_guard_session_match",), False),
                               (P + ("session_id",), "session-00000000-0000-0000-0000-000000000000"),
                               (P + ("assistant_event_seq",), 2108),
                               (P + ("usage", "totalTokens"), 0),
                               (P + ("usage", "outputTokens"), 0),
                               (P + ("usage", "reasoningTokens"), 1),
                               (P + ("output_tokens",), 2096),
                               (P + ("output_bytes",), 0), (P + ("text_bytes",), 8285)])

    def test_usage_errors_and_duplicate_records_even_if_both_copies_agree(self):
        for key, value in [("usage_records", 2), ("usage_records", True),
                           ("usage_decode_errors", ["decode_error"]),
                           ("usage_attribution_errors", ["unknown_session"]),
                           ("usage_accounting_contract", "unknown"),
                           ("session_overlay_sha256", "a" * 64),
                           ("completion_tokens", 2096), ("total_tokens", 0)]:
            e = copy.deepcopy(EV)
            for obj in (e, e["research_artifact"]):
                obj["usage"][key] = value
            rebound(e)
            self.assertIs(verified_malformed_proposal(e, EXPECTED), False, key)

    def test_missing_required_facts_false(self):
        paths = [("research_artifact",), ("usage",), ("model_response",), ("probe",),
                 ("input_artifact",), ("output_envelope_sha256",), R + ("profile_preflight",),
                 R + ("profile_proof",), R + ("usage_guard_session_match",)]
        paths += [P + (k,) for k in ("completed", "failure", "finish_kind", "wire_requests", "model_requests",
                                     "request_attempts", "input_sha256", "prompt_sha256", "nonce_sha256", "policy",
                                     "completion_policy", "completion_policy_sha256", "identity", "usage", "session_id")]
        for path in paths:
            e = copy.deepcopy(EV)
            put(e, path, None, delete=True)
            if "research_artifact" in e and path != ("output_envelope_sha256",):
                rebound(e)
            self.assertIs(verified_malformed_proposal(e, EXPECTED), False, path)

    def test_missing_or_unsupported_frozen_worker_and_profile_false(self):
        for path, value in [(("require_research_worker_identity", "version"), "1.1.23.133"),
                            (("require_research_worker_identity", "source_hash"), ""),
                            (("require_research_profile", "route_selection_basis"), "PRODUCER_CHOICE"),
                            (("require_research_profile", "guard_sha256"), "a" * 64),
                            (("require_research_profile", "completion_policy_sha256"), "a" * 64)]:
            p = copy.deepcopy(EXPECTED)
            put(p, path, value)
            self.assertIs(verified_malformed_proposal(EV, p), False)
        for key in ("require_research_worker_identity", "require_research_profile", "challenge_nonce"):
            p = copy.deepcopy(EXPECTED)
            del p[key]
            self.assertIs(verified_malformed_proposal(EV, p), False)

    def test_valid_and_invalid_calls_never_mutate_originals(self):
        e, p = copy.deepcopy(EV), copy.deepcopy(EXPECTED)
        self.assertIsInstance(verified_malformed_proposal(e, p), dict)
        self.assertEqual(e, EV)
        self.assertEqual(p, EXPECTED)
        self.assertIs(verified_malformed_proposal({}, p), False)
        self.assertIs(verified_malformed_proposal(e, {}), False)
        self.assertIs(verified_malformed_proposal(None, None), False)
        self.assertEqual(e, EV)
        self.assertEqual(p, EXPECTED)

    def test_original_files_and_positive_verifier_unchanged(self):
        before = {p: p.read_bytes() for p in (RAW_PATH, REQUEST_PATH,
                  HERE.parent / "preimage/research_development_supply.py")}
        for _ in range(3):
            self.assertIsInstance(verified_malformed_proposal(EV, EXPECTED), dict)
        for path, raw in before.items():
            self.assertEqual(path.read_bytes(), raw)


if __name__ == "__main__":
    unittest.main(verbosity=2)
