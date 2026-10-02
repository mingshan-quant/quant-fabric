"""Mapped retained dependency tests through candidate call sites; synthetic offline only.

The admission policy-reader is stubbed to expose the real candidate verifier
call with malformed frozen inputs. No accepted policy, signature, projection,
VerifiedFinder qualification, dispatch or successful admission is claimed.
"""
import copy
import inspect
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_loader_interface as T


class RetainedInterface(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="source24-retained-SYNTHETIC-")
        self.addCleanup(self.tmp.cleanup)
        self.f = T.Fixture(Path(self.tmp.name).resolve())

    def test_retained_pin_in_exact24_remains_outside_three_replacements(self):
        f = self.f
        pin = "eebf006288be1cef340723396951bb993d6477381c90bd6b345db6d05ca5ddb2"
        self.assertEqual(f.old["research_development_material_reopen.py"], pin)
        self.assertEqual(f.new["research_development_material_reopen.py"], pin)
        self.assertEqual(len(f.new), 24)
        self.assertTrue(T.M.transport_source_binding(f.policy, f.scope, f.old))
        inspect.signature(T.R.verify_initial_context).bind(
            f.root, f.policy, {}, for_admission=True)
        self.assertTrue(callable(T.R.prospective_request_grammar))

    def test_baseline_mismatch_remains_a_negative_counterexample(self):
        baseline = T.load("_offline_retained_negative_baseline",
            T.P.parent / "transition/baseline/research_development_material_reopen.py")
        with self.assertRaisesRegex(TypeError, "unexpected keyword argument 'for_admission'"):
            inspect.signature(baseline.verify_initial_context).bind(
                self.f.root, self.f.policy, {}, for_admission=True)
        self.assertFalse(hasattr(baseline, "prospective_request_grammar"))

    def test_real_candidate_grammar_call_without_optin_returns_no_marker(self):
        policy = copy.deepcopy(self.f.policy)
        policy.pop("proposal_interface")
        context = {}
        T.S.bind_prospective_request_grammar(self.f.root, policy, context, {})
        self.assertEqual(context, {})

    def test_real_candidate_grammar_rejects_preexisting_marker(self):
        with self.assertRaisesRegex(ValueError, "supply_new_context_preexisting_grammar"):
            T.S.bind_prospective_request_grammar(
                self.f.root, self.f.policy, {"request_grammar_projection": {}}, {})

    def test_real_candidate_grammar_optin_fails_nonaccepted_v4_before_import(self):
        f = self.f
        with patch.object(T.M, "accepted_source60", side_effect=f.source_authority_stub), \
                patch.object(T.M.importlib, "import_module") as imports:
            with self.assertRaisesRegex(ValueError, "acceptance_receipt"):
                T.S.bind_prospective_request_grammar(f.root, f.policy, {}, {})
            imports.assert_not_called()

    def test_real_candidate_admission_call_reaches_retained_fail_closed_checks(self):
        f = self.f
        policy = copy.deepcopy(f.policy)
        policy["mission_source"] = f.ref("fixture/SYNTHETIC-authority.json", {"accepted": False})
        policy["expires_at"] = "2026-01-04T00:00:00Z"
        pref = f.ref("11_packages/research_supply/" + policy["policy_id"] + "/policy.json", policy)
        descriptor = {
            "schema_version": T.R.INITIAL_SCHEMA,
            "policy_sha256": T.C.digest(policy), "policy_reference": pref,
            "authority_reference": policy["mission_source"],
            "expires_at": policy["expires_at"],
            "material_role": "REUSED_EXPOSED_INPUT_NOT_NEW_INFORMATION",
            "source_inputs": {"bundle": {"synthetic": "incomplete"}},
        }
        for mutation, expected in (
                ("schema", "material_reopen:initial_schema"),
                ("pin", "material_reopen:reference_hash"),
                ("feedback", "material_reopen:initial_correction_requires_explicit_contract"),
                ("source_set", "material_reopen:initial_source_set")):
            d = copy.deepcopy(descriptor)
            if mutation == "schema":
                d["schema_version"] = "SYNTHETIC_INCOMPATIBLE"
            ref = f.ref("fixture/SYNTHETIC-initial-" + mutation + ".json", d)
            if mutation == "pin":
                ref["sha256"] = "0" * 64
            context = {"material_initial": {"descriptor_reference": ref}}
            if mutation == "feedback":
                context["feedback_correction"] = {"synthetic": True}
            task = {
                "task_id": policy["policy_id"] + "-idea-02",
                "source_metric": "research_development_supply",
                "params": {"supply_sequence": 2, "supply_policy_sha256": T.C.digest(policy)},
            }
            f.ref("11_packages/research_supply/" + policy["policy_id"] +
                  "/requests/002/request.json", {
                      "task": task, "context": context,
                      "context_sha256": T.C.digest(context)})
            registry = {"development_supply": {"initial_material": ref}}
            # This stub supplies an explicitly synthetic policy only; the
            # retained verifier and candidate validate_request are unmodified.
            with self.subTest(mutation=mutation), \
                    patch.object(T.S, "policy_from_registry", return_value=(policy, registry)), \
                    patch.object(T.M, "verify_initial_transport") as marker, \
                    patch.object(T.S, "_proposal_interface") as builder:
                with self.assertRaisesRegex(ValueError, expected):
                    T.S.validate_request(task, f.root, for_admission=True)
                marker.assert_not_called()
                builder.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
