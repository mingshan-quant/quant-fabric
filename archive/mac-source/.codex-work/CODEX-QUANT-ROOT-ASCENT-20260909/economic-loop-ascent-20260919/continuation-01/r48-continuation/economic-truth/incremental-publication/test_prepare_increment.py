"""Offline tests only; fixtures are not deployment or acceptance evidence."""
import copy
import json
import unittest
from datetime import datetime, timezone

import prepare_increment as p


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 9, 22, tzinfo=timezone.utc)
        self.base = {name: (p.BASE / name).read_bytes() for name in
                     [p.DOC, p.MANIFEST, "source-reference.json", "coordination.json", "checkpoint.json"]}
        self.facts = {
            "delta_id": "abstention-test-only", "publication_requested": True,
            "fact_cutoff": "2026-09-21T00:00:00Z",
            "appendix_markdown": "## Synthetic preparation test only\nNot an actual verdict.",
            "state": "TEST_ONLY_NOT_ACCEPTED", "preferred_successor": "existing consumer; test only",
            "references": {key: {"path": "04_reports/test-only/" + key + ".json", "sha256": "0" * 64}
                           for key in ["deployment", "independent_verdict"]},
        }

    def test_history_is_exact_prefix_and_economics_unchanged(self):
        original = copy.deepcopy(self.base)
        files = p.build(self.base, self.facts, self.now)
        self.assertTrue(files[p.DOC].decode().split("\n", 1)[1].startswith(
            self.base[p.DOC].decode().split("\n", 1)[1]))
        self.assertEqual(self.base, original)
        before = json.loads(self.base["coordination.json"])
        after = json.loads(files["coordination.json"])
        self.assertEqual(before["corrected_reconciliation"], after["corrected_reconciliation"])

    def test_other_roles_capacity_and_source_timestamp_preserved(self):
        files = p.build(self.base, self.facts, self.now)
        old = json.loads(self.base["checkpoint.json"]); new = json.loads(files["checkpoint.json"])
        unaffected = lambda j: [e for e in j["entries"] if e["role"] not in {"source_record", "coordination"}]
        self.assertEqual(unaffected(old), unaffected(new))
        before = json.loads(self.base["source-reference.json"]); after = json.loads(files["source-reference.json"])
        self.assertEqual(before["frozen_capacity"], after["frozen_capacity"])
        self.assertEqual(before["at"], after["at"])

    def test_missing_verdict_stops(self):
        del self.facts["references"]["independent_verdict"]
        with self.assertRaisesRegex(ValueError, "missing_deployment_or_verdict"):
            p.build(self.base, self.facts, self.now)

    def test_main_facts_required(self):
        self.facts["publication_requested"] = False
        with self.assertRaisesRegex(ValueError, "await_main_exact_facts"):
            p.build(self.base, self.facts, self.now)

    def test_blocked_review_uses_actual_return_and_registry_not_fake_verdict(self):
        del self.facts["references"]["independent_verdict"]
        self.facts["review_status"] = "BLOCKED"
        for key in ("native_return", "registry_state"):
            self.facts["references"][key] = {
                "path": "04_reports/test-only/" + key + ".json", "sha256": "0" * 64}
        files = p.build(self.base, self.facts, self.now)
        delta = json.loads(files["source-reference.json"])["publication_delta"]
        self.assertEqual(delta["review_status"], "BLOCKED")
        self.assertNotIn("independent_verdict", delta["references"])
        del self.facts["references"]["registry_state"]
        with self.assertRaisesRegex(ValueError, "missing_blocked_review_evidence"):
            p.build(self.base, self.facts, self.now)

    def test_wrong_before_hash_stops(self):
        self.base[p.DOC] += b"\n"
        with self.assertRaisesRegex(ValueError, "r29_byte_identity_changed"):
            p.build(self.base, self.facts, self.now)

    def test_future_scope_and_hash_errors_stop(self):
        cases = [lambda f: f.update(fact_cutoff="2099-01-01T00:00:00Z"),
                 lambda f: f["references"]["deployment"].update(path="../secret"),
                 lambda f: f["references"]["deployment"].update(sha256="bad")]
        for mutate in cases:
            with self.subTest(mutate=mutate):
                facts = copy.deepcopy(self.facts); mutate(facts)
                with self.assertRaises(ValueError):
                    p.build(self.base, facts, self.now)

    def test_replay_deterministic_and_json_stable(self):
        a = p.build(self.base, self.facts, self.now)
        b = p.build(self.base, self.facts, self.now)
        self.assertEqual(a, b)
        for name, raw in a.items():
            if name.endswith(".json"):
                value = json.loads(raw)
                self.assertEqual(value, json.loads(json.dumps(value)))
        plan = json.loads(a["plan.json"])
        self.assertEqual(plan["machine_baseline_not_a_write_target"]["revision"], 645)
        self.assertEqual(plan["status"], "LOCAL_PREPARED_NOT_PUBLISHED")


if __name__ == "__main__":
    unittest.main()
