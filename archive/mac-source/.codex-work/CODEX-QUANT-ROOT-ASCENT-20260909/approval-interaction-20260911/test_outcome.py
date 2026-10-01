"""Builder-side unittest fixtures. ALL identities/receipts/approvals are SYNTHETIC.

No SSH, models, UI, database, subprocess, real signer, or production state.
Trust pins here are test stubs only, NOT independently authenticated receipts.
Run without bytecode writes:
  python3 -B -m unittest discover -s <this-directory> -p test_outcome.py -v
"""

from dataclasses import asdict, replace
from hashlib import sha256
import json
import unittest

from outcome import (Identity, InvalidObservation, NativeInteraction, Observation,
                     ScannerFailure, Scope, ToolResult, classify_tool_result, reduce_outcome,
                     verify_bound_receipt)


def digest(text):
    return sha256(text.encode("ascii")).hexdigest()


IDENTITY = Identity("SYNTHETIC_MISSION", "SYNTHETIC_LAUNCH", "SYNTHETIC_SESSION",
                    digest("synthetic request"))
SCOPE = Scope("SYNTHETIC_R2", digest("synthetic delivery"), digest("synthetic manifest"))
OTHER_SCOPE = Scope("SYNTHETIC_DELTA", digest("synthetic delta"), digest("delta manifest"))
SCOPES = (SCOPE, OTHER_SCOPE)


def interaction(payload, *, request_id="SYNTHETIC_CALL_1", message_id="SYNTHETIC_MSG_1"):
    result = ToolResult(message_id, IDENTITY, request_id, json.dumps(payload))
    return NativeInteraction(IDENTITY, request_id, result)


def receipt(kind="verdict", *, scope=SCOPE, parent=None, **changes):
    value = {
        "schema": "approval-outcome-receipt/v1", "kind": kind,
        "receipt_id": "SYNTHETIC_" + scope.scope_id + "_" + kind,
        "identity": asdict(IDENTITY), **asdict(scope), "verdict": "PASS",
        "evidence_sha256": digest("synthetic raw review evidence"),
    }
    if kind == "consumption":
        value.update(consumed=True, verdict_receipt_sha256=parent)
    value.update(changes)
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")


def synthetic_pins(*receipts):
    """Test-only provenance stub; NOT a production verification procedure."""
    return frozenset(sha256(raw).hexdigest() for raw in receipts)


class OutcomeTests(unittest.TestCase):
    def reduce(self, *, expected=IDENTITY, scopes=SCOPES, history=frozenset(),
               pins=frozenset(), **observations):
        return reduce_outcome(expected, scopes, Observation(expected, **observations),
                              previously_seen=history, trusted_receipt_sha256s=pins)

    def assert_unverified(self, result, state):
        self.assertEqual(result.state, state)
        self.assertTrue(result.observation_only)
        self.assertTrue(all(s.verdict is None for s in result.scopes))
        self.assertTrue(all(s.consumption_receipt_sha256 is None for s in result.scopes))

    def test_launch_tty_and_eof_failures_without_a_session(self):
        identity = replace(IDENTITY, session_id=None)
        for failure in ("LAUNCH_FAILED", "TTY_UNAVAILABLE", "STDIN_EOF", "OBSERVATION_FAILED"):
            with self.subTest(failure=failure):
                self.assert_unverified(self.reduce(expected=identity, launch_failure=failure,
                                                   process_exit_code=0), failure)

    def test_exit_zero_nonzero_and_signal_are_not_verdicts(self):
        for code in (0, 1, -15, 130):
            with self.subTest(code=code):
                result = self.reduce(process_exit_code=code, model_text=("ACCEPTED PASS",))
                self.assert_unverified(result, "PROCESS_EXIT_WITHOUT_VERDICT")
                self.assertEqual(result.process_exit_code, code)

    def test_model_text_is_ignored_even_when_it_looks_like_a_receipt(self):
        raw = receipt()
        result = self.reduce(process_exit_code=0, model_text=(raw.decode(),),
                             pins=synthetic_pins(raw))
        self.assert_unverified(result, "PROCESS_EXIT_WITHOUT_VERDICT")

    def test_running_and_pending_are_not_success(self):
        self.assert_unverified(self.reduce(), "RUNNING_WITHOUT_VERDICT")
        pending = NativeInteraction(IDENTITY, "SYNTHETIC_PENDING")
        self.assert_unverified(self.reduce(interactions=(pending,)), "NATIVE_PENDING")
        self.assert_unverified(self.reduce(interactions=(pending,), process_exit_code=0),
                               "PROCESS_EXIT_WITHOUT_VERDICT")

    def test_synthetic_legacy_timeout_beats_exit_zero_and_claimed_pass(self):
        # Synthetic shape of the native timeout in the supplied incident capture.
        blocked = interaction({"status": "blocked", "output": "", "exit_code": -1,
                               "error": "BLOCKED: Command timed out without user response."
                               " The user has NOT consented to this action."})
        result = self.reduce(interactions=(blocked,), process_exit_code=0,
                             claimed_pass_scopes=(SCOPE.scope_id,))
        self.assert_unverified(result, "NATIVE_TIMEOUT")
        self.assertEqual(result.native_states, (("SYNTHETIC_CALL_1", "NATIVE_TIMEOUT"),))

    def test_denied_and_unknown_native_block_remain_distinct(self):
        for payload, state in (({"status": "denied"}, "NATIVE_DENIED"),
                               ({"status": "approval_timeout"}, "NATIVE_TIMEOUT"),
                               ({"status": "blocked"}, "NATIVE_BLOCKED"),
                               ({"error": "BLOCKED: Unrecognized reason"}, "NATIVE_BLOCKED")):
            with self.subTest(state=state, payload=payload):
                self.assert_unverified(self.reduce(interactions=(interaction(payload),),
                                                   process_exit_code=0), state)

    def test_tool_failure_and_command_timeout_are_not_approval_timeout(self):
        for payload in ({"exit_code": 9}, {"exit_code": 0, "error": "failed"},
                        {"status": "failed"}, {"exit_code": -1, "error": "Command timed out"}):
            with self.subTest(payload=payload):
                self.assert_unverified(self.reduce(interactions=(interaction(payload),),
                                                   process_exit_code=0), "TOOL_FAILED")

    def test_successful_tool_output_cannot_supply_a_verdict(self):
        result = self.reduce(interactions=(interaction({"exit_code": 0, "output": "PASS"}),),
                             process_exit_code=0)
        self.assert_unverified(result, "PROCESS_EXIT_WITHOUT_VERDICT")
        self.assertEqual(result.native_states[0][1], "TOOL_COMPLETED")

    def test_unknown_tool_result_and_boolean_exit_do_not_mean_success(self):
        for payload in ({}, {"status": "success"}, {"exit_code": True}, {"exit_code": "0"}):
            with self.subTest(payload=payload):
                self.assert_unverified(self.reduce(interactions=(interaction(payload),)),
                                       "TOOL_RESULT_UNKNOWN")
        self.assert_unverified(self.reduce(process_exit_code=True), "INVALID_EXIT_CODE")

    def test_claimed_pass_requires_bound_receipt(self):
        result = self.reduce(process_exit_code=0, claimed_pass_scopes=(SCOPE.scope_id,))
        self.assert_unverified(result, "CLAIMED_PASS_MISSING_BOUND_RECEIPT")
        self.assertEqual(result.scopes[0].state, "CLAIMED_PASS_MISSING_BOUND_RECEIPT")
        self.assertEqual(result.scopes[1].state, "NO_VERDICT")

    def test_valid_looking_but_untrusted_receipt_fails_closed(self):
        raw = receipt()
        self.assert_unverified(self.reduce(receipts=(raw,), claimed_pass_scopes=(SCOPE.scope_id,)),
                               "UNTRUSTED_RECEIPT")

    def test_verified_scope_does_not_close_pending_delta(self):
        raw = receipt()
        result = self.reduce(receipts=(raw,), pins=synthetic_pins(raw), process_exit_code=0)
        self.assertEqual(result.state, "VERIFIED_SCOPED_VERDICT")
        self.assertEqual(result.scopes[0].verdict, "PASS")
        self.assertIsNone(result.scopes[0].consumption_receipt_sha256)
        self.assertEqual(result.scopes[1].state, "NO_VERDICT")

    def test_reject_partial_and_missing_evidence_are_preserved(self):
        for verdict in ("REJECT", "PARTIAL", "MISSING_EVIDENCE"):
            with self.subTest(verdict=verdict):
                raw = receipt(verdict=verdict)
                result = self.reduce(receipts=(raw,), pins=synthetic_pins(raw),
                                     claimed_pass_scopes=(SCOPE.scope_id,))
                self.assertEqual(result.state, "VERIFIED_SCOPED_VERDICT")
                self.assertEqual(result.scopes[0].verdict, verdict)

    def test_consumption_requires_exact_verified_verdict(self):
        verdict = receipt()
        consumed = receipt("consumption", parent=sha256(verdict).hexdigest())
        result = self.reduce(receipts=(verdict, consumed), pins=synthetic_pins(verdict, consumed))
        self.assertEqual(result.state, "VERIFIED_SCOPED_VERDICT_AND_CONSUMPTION")
        self.assertEqual(result.scopes[0].consumption_receipt_sha256, sha256(consumed).hexdigest())
        self.assertEqual(result.scopes[1].state, "NO_VERDICT")

    def test_consumption_does_not_turn_rejection_into_pass(self):
        verdict = receipt(verdict="REJECT")
        consumed = receipt("consumption", parent=sha256(verdict).hexdigest(), verdict="REJECT")
        result = self.reduce(receipts=(verdict, consumed), pins=synthetic_pins(verdict, consumed))
        self.assertEqual(result.scopes[0].verdict, "REJECT")
        self.assertEqual(result.scopes[0].state, "VERIFIED_SCOPED_VERDICT_AND_CONSUMPTION")

    def test_consumption_missing_parent_or_wrong_link_fails_closed(self):
        verdict = receipt()
        wrong = receipt("consumption", parent=digest("unrelated old acceptance"))
        for raws in ((wrong,), (verdict, wrong), (wrong, verdict)):
            with self.subTest(count=len(raws)):
                self.assert_unverified(self.reduce(receipts=raws, pins=synthetic_pins(*raws)),
                                       "CONSUMPTION_BINDING_MISMATCH")

    def test_consumption_verdict_and_evidence_must_match(self):
        verdict = receipt()
        for change in ({"verdict": "REJECT"}, {"evidence_sha256": digest("wrong evidence")}):
            with self.subTest(change=change):
                consumed = receipt("consumption", parent=sha256(verdict).hexdigest(), **change)
                self.assert_unverified(self.reduce(receipts=(verdict, consumed),
                                                   pins=synthetic_pins(verdict, consumed)),
                                       "CONSUMPTION_BINDING_MISMATCH")

    def test_receipt_session_request_launch_and_mission_mismatch(self):
        for field, value in (("session_id", "SYNTHETIC_WRONG_SESSION"),
                             ("request_sha256", digest("wrong request")),
                             ("launch_id", "SYNTHETIC_OLD_LAUNCH"),
                             ("mission_id", "SYNTHETIC_OTHER_MISSION")):
            with self.subTest(field=field):
                raw = receipt(identity=asdict(replace(IDENTITY, **{field: value})))
                self.assert_unverified(self.reduce(receipts=(raw,), pins=synthetic_pins(raw)),
                                       "IDENTITY_MISMATCH")

    def test_wrong_scope_delivery_or_manifest_fails_closed(self):
        for field, value in (("scope_id", "SYNTHETIC_UNREQUESTED"),
                             ("delivery_identity", digest("old delivery")),
                             ("manifest_sha256", digest("old revision"))):
            with self.subTest(field=field):
                raw = receipt(**{field: value})
                self.assert_unverified(self.reduce(receipts=(raw,), pins=synthetic_pins(raw)),
                                       "SCOPE_BINDING_MISMATCH")

    def test_raw_byte_digest_is_bound_not_reencoded_equivalence(self):
        raw = receipt()
        changed = raw + b"\n"
        self.assert_unverified(self.reduce(receipts=(changed,), pins=synthetic_pins(raw)),
                               "UNTRUSTED_RECEIPT")

    def test_observation_and_native_request_identities_are_exact(self):
        wrong = replace(IDENTITY, session_id="SYNTHETIC_OTHER_SESSION")
        result = reduce_outcome(IDENTITY, SCOPES, Observation(wrong), previously_seen=frozenset())
        self.assert_unverified(result, "IDENTITY_MISMATCH")
        good = interaction({"exit_code": 0})
        for bad in (replace(good, identity=wrong),
                    replace(good, result=replace(good.result, identity=wrong)),
                    replace(good, result=replace(good.result, request_id="SYNTHETIC_WRONG_CALL"))):
            with self.subTest(bad=bad):
                self.assert_unverified(self.reduce(interactions=(bad,)), "IDENTITY_MISMATCH")

    def test_duplicate_request_or_result_message_fails_closed(self):
        first = interaction({"exit_code": 0})
        second = interaction({"exit_code": 0}, request_id="SYNTHETIC_CALL_2")
        for interactions in ((first, first), (first, second)):
            with self.subTest(interactions=interactions):
                self.assert_unverified(self.reduce(interactions=interactions), "DUPLICATE_OR_REPLAY")

    def test_request_after_native_stop_and_late_approval_fail_closed(self):
        denied = interaction({"status": "denied"})
        later = interaction({"exit_code": 0}, request_id="SYNTHETIC_CALL_2",
                            message_id="SYNTHETIC_MSG_2")
        for next_request in (later, replace(denied, result=later.result)):
            with self.subTest(next_request=next_request):
                self.assert_unverified(self.reduce(interactions=(denied, next_request)),
                                       "REQUEST_AFTER_NATIVE_STOP")

    def test_pending_request_cannot_be_bypassed(self):
        pending = NativeInteraction(IDENTITY, "SYNTHETIC_PENDING")
        self.assert_unverified(self.reduce(interactions=(pending, interaction({"exit_code": 0}))),
                               "REQUEST_WHILE_PENDING")

    def test_duplicate_receipts_and_second_verdict_for_scope_fail_closed(self):
        raw = receipt()
        duplicate_scope = receipt(receipt_id="SYNTHETIC_DIFFERENT_ID")
        for raws in ((raw, raw), (raw, duplicate_scope)):
            with self.subTest(raws=raws):
                self.assert_unverified(self.reduce(receipts=raws, pins=synthetic_pins(*raws)),
                                       "DUPLICATE_OR_REPLAY")

    def test_duplicate_consumption_does_not_count_twice(self):
        verdict = receipt()
        parent = sha256(verdict).hexdigest()
        consumed = receipt("consumption", parent=parent)
        duplicate = receipt("consumption", parent=parent, receipt_id="SYNTHETIC_SECOND_CONSUMPTION")
        raws = (verdict, consumed, duplicate)
        self.assert_unverified(self.reduce(receipts=raws, pins=synthetic_pins(*raws)),
                               "DUPLICATE_OR_REPLAY")

    def test_replay_history_required_and_all_identity_classes_checked(self):
        self.assert_unverified(self.reduce(history=None), "REPLAY_HISTORY_UNAVAILABLE")
        raw = receipt()
        observation = {"receipts": (raw,), "pins": synthetic_pins(raw),
                       "interactions": (interaction({"exit_code": 0}),)}
        first = self.reduce(**observation)
        self.assertEqual(len(first.replay_keys), 6)
        for key in first.replay_keys:
            with self.subTest(key=key):
                self.assert_unverified(self.reduce(history=frozenset({key}), **observation),
                                       "DUPLICATE_OR_REPLAY")

    def test_stopped_session_cannot_be_resumed_under_new_launch(self):
        stopped = self.reduce(interactions=(interaction({"status": "denied"}),))
        fresh_launch = replace(IDENTITY, launch_id="SYNTHETIC_NEW_LAUNCH")
        self.assert_unverified(self.reduce(expected=fresh_launch, history=stopped.replay_keys),
                               "DUPLICATE_OR_REPLAY")

    def test_repeated_pure_read_is_deterministic_and_inputs_unchanged(self):
        raw = receipt()
        observation = Observation(IDENTITY, receipts=(raw,))
        before = asdict(observation)
        history = frozenset()
        pins = synthetic_pins(raw)
        first = reduce_outcome(IDENTITY, SCOPES, observation, previously_seen=history,
                               trusted_receipt_sha256s=pins)
        second = reduce_outcome(IDENTITY, SCOPES, observation, previously_seen=history,
                                trusted_receipt_sha256s=pins)
        self.assertEqual(first, second)
        self.assertEqual(asdict(observation), before)
        self.assertEqual(history, frozenset())

    def test_receipt_verifier_returns_observation_truth_only(self):
        raw = receipt()
        checked = verify_bound_receipt(raw, IDENTITY, SCOPES,
                                       trusted_receipt_sha256s=synthetic_pins(raw))
        self.assertEqual(checked.verdict, "PASS")
        self.assertEqual(checked.digest, sha256(raw).hexdigest())
        self.assertFalse(any(k in asdict(checked) for k in ("authorized", "signed", "canonical")))
        with self.assertRaisesRegex(InvalidObservation, "UNTRUSTED_RECEIPT"):
            verify_bound_receipt(raw, IDENTITY, SCOPES, trusted_receipt_sha256s=frozenset())

    def test_malformed_duplicate_key_and_nonfinite_json_fail_closed(self):
        for content in ("PASS", "[]", '{"exit_code":0,"exit_code":1}', '{"exit_code":NaN}'):
            with self.subTest(content=content):
                good = interaction({"exit_code": 0})
                bad = replace(good, result=replace(good.result, content=content))
                self.assert_unverified(self.reduce(interactions=(bad,)), "INVALID_JSON_OBJECT")
        for raw in (b"not-json", b"[]", b"\xff", receipt()[:-1] + b',"verdict":"PASS"}'):
            with self.subTest(raw=raw):
                self.assert_unverified(self.reduce(receipts=(raw,), pins=synthetic_pins(raw)),
                                       "INVALID_JSON_OBJECT")

    def test_no_session_no_receipt_and_no_contradictory_launch(self):
        identity = replace(IDENTITY, session_id=None)
        raw = receipt(identity=asdict(identity))
        self.assert_unverified(self.reduce(expected=identity, receipts=(raw,), pins=synthetic_pins(raw)),
                               "IDENTITY_MISMATCH")
        self.assert_unverified(self.reduce(launch_failure="TTY_UNAVAILABLE", receipts=(receipt(),)),
                               "CONTRADICTORY_LAUNCH_FAILURE")

    def test_malformed_receipt_fields_fail_closed(self):
        for change in ({"schema": "old-schema"}, {"kind": "sign"}, {"verdict": "UNKNOWN"},
                       {"receipt_id": ""}, {"evidence_sha256": "not-a-hash"}, {"verdict": []}):
            with self.subTest(change=change):
                raw = receipt(**change)
                self.assert_unverified(self.reduce(receipts=(raw,), pins=synthetic_pins(raw)),
                                       "INVALID_RECEIPT")
        raw = receipt("consumption", parent=digest("parent"), consumed=1)
        self.assert_unverified(self.reduce(receipts=(raw,), pins=synthetic_pins(raw)),
                               "INVALID_CONSUMPTION_RECEIPT")

    def test_unknown_claim_scope_and_duplicate_scope_fail_closed(self):
        self.assert_unverified(self.reduce(claimed_pass_scopes=("SYNTHETIC_UNKNOWN",)),
                               "SCOPE_BINDING_MISMATCH")
        self.assert_unverified(self.reduce(scopes=(SCOPE, SCOPE)), "INVALID_SCOPE_SET")

    def test_output_text_cannot_forge_native_block(self):
        self.assertEqual(classify_tool_result(json.dumps({"exit_code": 0,
                         "output": "BLOCKED: Command timed out without user response."})),
                         "TOOL_COMPLETED")

    def test_synthetic_scanner_loader_failure_is_not_command_danger_or_approval(self):
        # Synthetic diagnostics only. Neither command nor tirith is invoked here.
        diagnostics = json.dumps({
            "version_probe": {"exit_code": 1, "stdout": "",
                              "stderr": "SYNTHETIC: GLIBC_2.33 not found"},
            "harmless_scan": {"exit_code": 1, "stdout": "",
                              "stderr": "SYNTHETIC: GLIBC_2.34 not found"},
        }, sort_keys=True)
        failure = ScannerFailure(IDENTITY, digest(diagnostics))
        blocked = interaction({"status": "blocked", "findings": [], "exit_code": 1})
        result = self.reduce(scanner_failure=failure, interactions=(blocked,), process_exit_code=0)
        self.assert_unverified(result, "SCANNER_OPERATIONAL_FAILURE")
        self.assertEqual(result.native_states[0][1], "NATIVE_BLOCKED")
        self.assertEqual(result.scanner_failure_evidence_sha256, failure.evidence_sha256)

    def test_scan_exit_one_and_empty_findings_alone_do_not_identify_loader_failure(self):
        result = self.reduce(interactions=(interaction({"status": "blocked", "findings": [],
                                                        "exit_code": 1}),))
        self.assert_unverified(result, "NATIVE_BLOCKED")
        self.assertIsNone(result.scanner_failure_evidence_sha256)
        self.assert_unverified(self.reduce(interactions=(interaction({"exit_code": 1,
                                                                     "findings": []}),)),
                               "TOOL_FAILED")

    def test_synthetic_native_findings_denial_and_timeout_stay_distinct(self):
        for status, state in (("blocked", "NATIVE_BLOCKED"), ("denied", "NATIVE_DENIED"),
                              ("approval_timeout", "NATIVE_TIMEOUT")):
            with self.subTest(status=status):
                native = interaction({"status": status, "findings": [{"rule": "SYNTHETIC_RULE"}]})
                self.assert_unverified(self.reduce(interactions=(native,)), state)
                observed = self.reduce(interactions=(native,), scanner_failure=ScannerFailure(
                    IDENTITY, digest("synthetic independently observed scanner failure")))
                self.assert_unverified(observed, "SCANNER_OPERATIONAL_FAILURE")
                self.assertEqual(observed.native_states[0][1], state)

    def test_scanner_failure_requires_bound_identity_and_evidence(self):
        for failure, state in ((ScannerFailure(replace(IDENTITY, session_id="SYNTHETIC_WRONG"),
                                               digest("diagnostics")), "IDENTITY_MISMATCH"),
                               (ScannerFailure(IDENTITY, ""), "INVALID_SCANNER_EVIDENCE")):
            with self.subTest(state=state):
                self.assert_unverified(self.reduce(scanner_failure=failure), state)

    def test_model_scanner_claim_is_not_runtime_evidence(self):
        self.assert_unverified(self.reduce(model_text=("tirith GLIBC_2.34 missing",),
                                           process_exit_code=0), "PROCESS_EXIT_WITHOUT_VERDICT")

    def test_observer_failure_after_tool_execution_stays_failure(self):
        self.assert_unverified(self.reduce(launch_failure="OBSERVATION_FAILED",
                                           interactions=(interaction({"exit_code": 0}),)),
                               "OBSERVATION_FAILED")

    def test_preparation_or_approval_without_execution_cannot_pass(self):
        for status in ("ready", "approved"):
            with self.subTest(status=status):
                self.assert_unverified(self.reduce(interactions=(interaction({"status": status}),),
                                                   model_text=("SYNTHETIC ready/allow input",),
                                                   process_exit_code=0), "TOOL_RESULT_UNKNOWN")

    def test_multiple_scope_truths_do_not_close_unreceipted_claim(self):
        raw = receipt()
        result = self.reduce(receipts=(raw,), pins=synthetic_pins(raw),
                             claimed_pass_scopes=(OTHER_SCOPE.scope_id,))
        self.assertEqual(result.scopes[0].state, "VERIFIED_SCOPED_VERDICT")
        self.assertEqual(result.scopes[1].state, "CLAIMED_PASS_MISSING_BOUND_RECEIPT")
        self.assertIsNone(result.scopes[1].verdict)

    def test_standalone_verifier_validates_expected_bindings(self):
        bad_identity = replace(IDENTITY, request_sha256="")
        raw = receipt(identity=asdict(bad_identity))
        with self.assertRaisesRegex(InvalidObservation, "MISSING_IDENTITY"):
            verify_bound_receipt(raw, bad_identity, SCOPES,
                                 trusted_receipt_sha256s=synthetic_pins(raw))


if __name__ == "__main__":
    unittest.main()
