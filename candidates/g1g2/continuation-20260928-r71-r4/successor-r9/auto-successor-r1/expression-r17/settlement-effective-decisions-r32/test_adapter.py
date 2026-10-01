"""Adapter unit boundaries; production proof is separately recorded in review."""
import copy
import os
from pathlib import Path
import unittest

import adapter as A


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.base = {'path': 'requests/002/decision.json', 'sha256': 'a' * 64}
        self.effective = {'path': 'requests/002/corrections/layout-v1/q/decision.json', 'sha256': 'b' * 64}
        self.stable = {'schema_version': 'research_settlement_event_v1',
                       'policy': {'path': 'policy.json', 'sha256': 'c' * 64},
                       'allocation': {'decision_id': 'd', 'resource_id': 'r'},
                       'kind': 'FINITE_ALLOCATION_SETTLED'}
        self.event_id = A.sha(A.encoded(self.stable))
        self.old = dict(self.stable, event_id=self.event_id, decisions=[self.base])
        self.old_raw = A.encoded(self.old)
        self.old_ref = {'path': 'event.json', 'sha256': A.sha(self.old_raw)}
        self.lineage = [{'original_decision': self.base, 'effective_decision': self.effective}]

    def test_same_identity_frozen_base_kept_sourcequalification_missing(self):
        before = copy.deepcopy(self.lineage)
        draft = A.make_draft(self.old_raw, self.old_ref, self.lineage, {})
        self.assertEqual(draft['logical_event_id'], self.event_id)
        self.assertEqual(draft['original_decisions'], [self.base])
        self.assertEqual(draft['effective_decisions'], [self.effective])
        self.assertIsNone(draft['source_qualification'])
        self.assertEqual(draft['effects']['new_event_quota'], 0)
        self.assertEqual(draft['effects']['production_writes'], 0)
        self.assertEqual(self.lineage, before)
        self.assertEqual(A.encoded(self.old), self.old_raw)
        self.assertIn('independently signed/accepted', draft['remaining_authority_dependency'])

    def test_payload_hash_is_deterministic_without_authorizing_replay(self):
        first = A.make_draft(self.old_raw, self.old_ref, self.lineage, {})
        second = A.make_draft(self.old_raw, self.old_ref, self.lineage, {})
        self.assertEqual(first['builder_payload_sha256'], second['builder_payload_sha256'])
        self.assertNotIn('event_id', first)
        self.assertNotIn('signed', first)

    def test_old_hash_mismatch(self):
        with self.assertRaisesRegex(ValueError, 'old_event_hash'):
            A.make_draft(self.old_raw, dict(self.old_ref, sha256='wrong'), self.lineage, {})

    def test_base_lineage_mismatch(self):
        with self.assertRaisesRegex(ValueError, 'base_event_identity'):
            A.make_draft(self.old_raw, self.old_ref,
                         [{'original_decision': self.effective, 'effective_decision': self.base}], {})

    def test_unchanged_not_a_supplement(self):
        with self.assertRaisesRegex(ValueError, 'no_effective_delta'):
            A.make_draft(self.old_raw, self.old_ref,
                         [{'original_decision': self.base, 'effective_decision': self.base}], {})

    def test_production_root_cannot_be_substituted_with_fixture(self):
        with self.assertRaisesRegex(ValueError, 'production_root_only'):
            A.inspect(Path('/fake-production'))

    def test_no_duplicate_or_nonfinite_json(self):
        for raw, reason in [(b'{"x":1,"x":2}', 'duplicate_json_key'), (b'{"x":NaN}', 'nonfinite_json')]:
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, reason):
                A.decode(raw)

    def test_read_opens_allowed(self):
        A.audit_read_only('open', ('file', 'rb', 0))
        A.audit_read_only('sqlite3.connect', ('file:/opt/quant-fabric/14_ledgers/v8_canonical_core.sqlite3?mode=ro',))

    def test_write_and_readwrite_sqlite_denied(self):
        for args in [('file', 'wb', 0), ('file', None, os.O_RDWR), ('file', 'a', os.O_APPEND)]:
            with self.subTest(args=args), self.assertRaisesRegex(ValueError, 'write_open_denied'):
                A.audit_read_only('open', args)
        for database in ['/tmp/example.db', 'file:example.db?mode=rw']:
            with self.subTest(database=database), self.assertRaisesRegex(ValueError, 'sqlite_not_readonly'):
                A.audit_read_only('sqlite3.connect', (database,))

    def test_external_effects_denied(self):
        for event in ['os.mkdir', 'os.rename', 'subprocess.Popen', 'socket.connect', 'os.system']:
            with self.subTest(event=event), self.assertRaisesRegex(ValueError, 'mutation_or_external_execution'):
                A.audit_read_only(event, ())


if __name__ == '__main__':
    unittest.main()
