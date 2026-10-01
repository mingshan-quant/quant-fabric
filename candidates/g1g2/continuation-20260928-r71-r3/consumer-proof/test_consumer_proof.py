"""Builder tests only. All files stay beneath this candidate directory."""
import contextlib
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

import legacy_guard as legacy
import pre_mutation_consumer_proof as guard
import semantic_edges as semantic

BASE = Path(__file__).resolve().parent


class SemanticProofTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="fixture-", dir=BASE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.a = self.root / "cache" / "a"
        self.b = self.root / "cache" / "b"
        for target in (self.a, self.b):
            self.write(target / "bytes", b"cache fixture")
        self.data = self.root / "audit" / "inventory.json"
        self.reader = self.root / "10_scripts" / "reader.py"
        self.write(self.reader, 'data_path = %r\n' % str(self.data))
        self.payload = {"observations": [{"path": str(self.a), "sha256": "a" * 64}]}
        self.roots = [self.reader]
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        regex = re.compile(re.escape(str(self.root)) + r"/[A-Za-z0-9_./+:-]+")
        for module in (guard, legacy):
            self.stack.enter_context(patch.object(module, "ABSOLUTE_ROOT_RE", regex))
            def seed(records, unknowns, module=module):
                for path in self.roots:
                    module._add_file(records, path, unknowns, "test_live_root")
            self.stack.enter_context(patch.object(module, "_system_control_files", side_effect=seed))
            self.stack.enter_context(patch.object(module, "_hermes_job_files", return_value=None))
            for name in ("_process_references", "_open_references", "_symlink_references"):
                self.stack.enter_context(patch.object(module, name, return_value=([], [])))
        self.trust = self.fixture_policy()

    def write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode())
        path.chmod(0o600)
        return path

    def digest(self, path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def ref(self, path):
        return {"path": str(path), "sha256": self.digest(path)}

    def fixture_policy(self, payload=None, dependencies=(), raw_data=None, policy_edit=None, review_edit=None):
        # Synthetic trust anchors, never production policy or actual acceptance.
        self.write(self.data, raw_data if raw_data is not None else json.dumps(
            self.payload if payload is None else payload, ensure_ascii=False))
        policy_path = self.root / "trust" / "policy.json"
        review_path = self.root / "trust" / "review.json"
        source_path = self.root / "trust" / "reviewer-source.txt"
        self.write(source_path, "SYNTHETIC TEST REVIEWER SOURCE; NOT AN ACCEPTANCE\n")
        policy = {
            "schema_version": semantic.POLICY_SCHEMA,
            "allowed_mutations": [{"target": str(p), "operation": "retire_cache", "classification": "CACHE"}
                                  for p in (self.a, self.b)],
            "edges": [{"reader": self.ref(self.reader), "data": self.ref(self.data),
                       "mode": semantic.MODE,
                       "reader_contract": "ALL_USES_OF_EXACT_DATA_ARE_AUDIT_ONLY",
                       "reviewed_callsite": "synthetic fixture: all uses of data_path are passive",
                       "semantic_dependencies": [self.ref(p) for p in dependencies]}],
        }
        if policy_edit:
            policy_edit(policy)
        self.write(policy_path, json.dumps(policy, sort_keys=True))
        review = {"schema_version": semantic.REVIEW_SCHEMA,
                  "verdict": "APPROVED_FOR_EXACT_AUDIT_EDGES", "independent_review": True,
                  "reviewer_id": "SYNTHETIC_REVIEWER", "builder_id": "SYNTHETIC_BUILDER",
                  "policy_sha256": self.digest(policy_path), "reviewer_source": self.ref(source_path),
                  "audit_only_data_reviewed": True, "all_reader_modes_reviewed": True,
                  "no_live_preservation_or_execution_obligations": True,
                  "semantic_dependencies_complete": True}
        if review_edit:
            review_edit(review)
        self.write(review_path, json.dumps(review, sort_keys=True))
        return semantic.SemanticTrust(str(policy_path), self.digest(policy_path), str(review_path),
                                      self.digest(review_path), str(source_path), self.digest(source_path))

    def proof(self, path=None, trust=True, **kwargs):
        return guard.prove_before_mutate(path or self.a, "retire_cache", self.root,
                                         classification="CACHE",
                                         semantic_trust=self.trust if trust else None, **kwargs)

    def assertBlocked(self, result):
        self.assertFalse(result["safe"], result)
        self.assertIn(result["status"], ("BLOCK_MUTATION", "ABSTAIN_UNKNOWN", "REVALIDATION_BLOCKED"))

    def test_01_no_policy_decisions_match_legacy_on_complete_observations(self):
        for path in (self.a, self.b):
            expected = legacy.prove_before_mutate(path, "retire_cache", self.root, classification="CACHE")
            actual = self.proof(path, trust=False)
            # F1-F4 intentionally strengthen collection and snapshot identity.
            for value in (expected, actual):
                for key in ("generated_at", "proof_id", "target_snapshot"):
                    value.pop(key)
            self.assertEqual(expected, actual)

    def test_02_exact_audit_edge_does_not_make_nested_cache_a_consumer(self):
        self.assertBlocked(self.proof(trust=False))
        self.assertTrue(self.proof()["safe"])

    def test_03_data_reader_and_parent_remain_read_required(self):
        for path in (self.data, self.reader, self.data.parent, self.root / "trust"):
            with self.subTest(path=path):
                result = self.proof(path)
                self.assertBlocked(result)
                self.assertTrue(result["consumers"]["read_required"])

    def test_04_mixed_nested_plans_restore_commands_are_never_terminal(self):
        for key in ("future_plan", "next_action", "restore_contract", "rollback", "retained", "command", "script"):
            with self.subTest(key=key):
                mixed = copy.deepcopy(self.payload)
                mixed["history"] = [{key: {"path": str(self.a)}}]
                self.trust = self.fixture_policy(mixed)
                result = self.proof()
                self.assertBlocked(result)
                self.assertIn("mixed_audit", str(result["unknowns"]))

    def test_05_historical_executable_value_is_unknown_not_audit(self):
        self.trust = self.fixture_policy({"observations": [{"path": str(self.a / "run.py")}]})
        self.assertBlocked(self.proof())

    def test_06_current_json_historical_label_cannot_hide_script(self):
        script = self.write(self.root / "10_scripts" / "run.py", 'runtime = %r\n' % str(self.a))
        config = self.write(self.root / "09_configs" / "current.json", json.dumps({
            "registry_role": "HISTORICAL_ATTACHMENT", "script": str(script)}))
        self.roots.append(config)
        result = self.proof()
        self.assertBlocked(result)
        self.assertIn(str(script), result["consumers"]["text"])

    def test_07_root_json_is_strong_even_if_exact_audit_policy_exists(self):
        self.roots.append(self.data)
        self.assertBlocked(self.proof())

    def test_08_strong_edge_wins_in_both_orders_and_merges_origins(self):
        other = self.write(self.root / "10_scripts" / "other.py", 'active = %r\n' % str(self.data))
        for order in ([self.reader, other], [other, self.reader]):
            with self.subTest(order=order):
                self.roots = order
                control = guard.capture_control_snapshot(self.root, semantic_trust=self.trust)
                result = guard.prove_from_snapshot(control, self.a, "retire_cache", "CACHE")
                self.assertBlocked(result)
                record = next(x for x in control.index()["files"] if x["path"] == str(self.data))
                self.assertEqual(record["strength"], "CONTROL")
                self.assertEqual(len(record["origins"]), 2)

    def test_09_alias_strong_entry_overrides_terminal(self):
        alias = self.root / "audit" / "alias.json"
        alias.symlink_to(self.data)
        other = self.write(self.root / "10_scripts" / "other.py", 'active = %r\n' % str(alias))
        self.roots.append(other)
        self.assertBlocked(self.proof())

    def test_10_cleanup_script_is_not_blanket_excluded(self):
        cleaner = self.write(self.root / "10_scripts" / "maintenance_retention_v2.py",
                             'import subprocess\nsubprocess.run([%r])\n' % str(self.a / "bin" / "tool"))
        self.roots.append(cleaner)
        self.assertBlocked(self.proof())

    def test_11_unknown_field_or_schema_cannot_self_authorize(self):
        self.write(self.data, json.dumps({"registry_role": "HISTORICAL_ATTACHMENT", "schema_version": "audit", "path": str(self.a)}, ensure_ascii=False))
        self.assertBlocked(self.proof())
        self.assertBlocked(self.proof(trust=False))

    def test_12_live_json_escaped_path_is_not_hidden(self):
        config = self.write(self.root / "09_configs" / "current.json",
                            json.dumps({"path": str(self.a)}).replace("/", "\\u002f"))
        self.roots.append(config)
        self.assertBlocked(self.proof())

    def test_13_invalid_large_or_duplicate_json_is_not_silently_audit(self):
        for data in (b'{"path": 1, "path": 2}', b'\xff', b'{', b'NaN'):
            with self.subTest(data=data):
                self.trust = self.fixture_policy(raw_data=data)
                self.assertBlocked(self.proof())
        with patch.object(semantic, "MAX_DATA_BYTES", 16):
            self.trust = self.fixture_policy()
            self.assertBlocked(self.proof())

    def test_14_data_reader_review_source_and_policy_pins_invalidate(self):
        for field in ("policy_path", "review_path", "reviewer_source_path", "data", "reader"):
            with self.subTest(field=field):
                self.trust = self.fixture_policy()
                before = self.proof()
                self.assertTrue(before["safe"])
                path = getattr(self, field) if field in ("data", "reader") else Path(getattr(self.trust, field))
                original = path.read_bytes()
                self.write(path, original + b" ")
                checked = guard.revalidate_before_mutate(before, self.root, semantic_trust=self.trust)
                self.assertBlocked(checked)
                self.assertFalse(checked["control_unchanged"])
                self.write(path, original)

    def test_15_bound_semantic_dependency_changes_block(self):
        dependency = self.write(self.root / "10_scripts" / "helper.py", "value = 1\n")
        self.trust = self.fixture_policy(dependencies=[dependency])
        before = self.proof()
        self.assertTrue(before["safe"])
        self.write(dependency, "value = 2\n")
        self.assertBlocked(guard.revalidate_before_mutate(before, self.root, semantic_trust=self.trust))

    def test_16_policy_path_symlink_or_writable_file_is_rejected(self):
        path = Path(self.trust.policy_path)
        alias = path.with_name("alias.json")
        alias.symlink_to(path)
        trust = semantic.SemanticTrust(str(alias), self.trust.policy_sha256, self.trust.review_path,
                                       self.trust.review_sha256, self.trust.reviewer_source_path,
                                       self.trust.reviewer_source_sha256)
        result = guard.prove_before_mutate(self.a, "retire_cache", self.root, "CACHE", semantic_trust=trust)
        self.assertBlocked(result)
        path.chmod(0o666)
        self.assertBlocked(self.proof())

    def test_17_missing_independent_review_or_fake_runtime_mode_blocks(self):
        for change in ("review", "mode"):
            if change == "review":
                self.trust = self.fixture_policy(review_edit=lambda r: r.update(independent_review=False))
            else:
                self.trust = self.fixture_policy(policy_edit=lambda p: p["edges"][0].update(reader_contract="DISPLAY_MODE_ONLY"))
            self.assertBlocked(self.proof())

    def test_18_batch_uses_one_graph_and_one_index(self):
        with patch.object(guard, "capture_control_snapshot", wraps=guard.capture_control_snapshot) as capture:
            result = guard.prove_many([{"path": p, "operation": "retire_cache", "classification": "CACHE"}
                                       for p in (self.a, self.b)], self.root, semantic_trust=self.trust)
        self.assertEqual(capture.call_count, 1)
        self.assertEqual(len(result["proofs"]), 2)
        for proof in result["proofs"]:
            self.assertTrue(proof["safe"])
            self.assertNotIn("control_files", proof)
            self.assertEqual(proof["control_files_ref"], result["control_snapshot"]["generation"])
        self.assertNotIn('"text":', json.dumps(result["control_snapshot"]))

    def test_19_index_cannot_mutate_captured_surface(self):
        control = guard.capture_control_snapshot(self.root, semantic_trust=self.trust)
        index = control.index()
        index["files"].clear()
        index["semantic_binding"]["allowed_mutations"].clear()
        self.assertTrue(guard.prove_from_snapshot(control, self.a, "retire_cache", "CACHE")["safe"])

    def test_20_revalidation_recaptures_graph_and_never_uses_saved_index(self):
        before = self.proof()
        self.roots.append(self.write(self.root / "09_configs" / "late.json", json.dumps({"path": str(self.a)})))
        with patch.object(guard, "capture_control_snapshot", wraps=guard.capture_control_snapshot) as capture:
            checked = guard.revalidate_before_mutate(before, self.root, semantic_trust=self.trust)
        self.assertEqual(capture.call_count, 1)
        self.assertBlocked(checked)

    def test_21_revalidation_without_trusted_pins_cannot_reuse_terminal(self):
        self.assertBlocked(guard.revalidate_before_mutate(self.proof(), self.root))

    def test_22_other_gates_survive_audit_terminal(self):
        for name in ("_process_references", "_open_references", "_symlink_references"):
            with self.subTest(name=name), patch.object(guard, name, return_value=(["live"], [])):
                self.assertBlocked(self.proof())
        with patch.object(guard, "_protected_reasons", return_value=["protected_surface"]):
            self.assertBlocked(self.proof())
        with patch.object(guard, "_open_references", return_value=([], [{"origin": "test", "reason": "unknown"}])):
            self.assertBlocked(self.proof())

    def test_23_scope_does_not_expand_to_environments(self):
        env = self.root / "hermes-0.21.5"
        self.write(env / "keep", "retained")
        self.assertBlocked(self.proof(env))
        self.assertTrue((env / "keep").exists())

    def test_24_graph_budget_abstains(self):
        with patch.object(semantic, "MAX_NODES", 0):
            self.assertBlocked(self.proof())

    def test_25_snapshot_and_lock_contract_stay_present(self):
        self.assertEqual(guard.mutation_lock.__wrapped__.__code__.co_code,
                         legacy.mutation_lock.__wrapped__.__code__.co_code)
        path = self.root / "lock"
        with patch.dict(os.environ, {"QF_PRE_MUTATION_LOCK": str(path)}):
            with guard.mutation_lock(self.root) as actual:
                self.assertEqual(actual, str(path))

    def test_26_large_bounded_audit_json_does_not_need_legacy_text_expansion(self):
        self.trust = self.fixture_policy({"observations": [{"path": str(self.a)}], "padding": "x" * 2048})
        with patch.object(guard, "MAX_CONTROL_TEXT_BYTES", 1024):
            self.assertBlocked(self.proof(trust=False))
            self.assertTrue(self.proof()["safe"])

    def test_27_review_must_cover_data_obligations_and_all_modes(self):
        for field in ("audit_only_data_reviewed", "all_reader_modes_reviewed",
                      "no_live_preservation_or_execution_obligations", "semantic_dependencies_complete"):
            with self.subTest(field=field):
                self.trust = self.fixture_policy(review_edit=lambda r: r.update({field: False}))
                self.assertBlocked(self.proof())


if __name__ == "__main__":
    unittest.main(verbosity=2)
