"""Freqtrade consumer candidate profile: the record handed to the native profile preparer and the strategy policy
check that follows it.  The preparer and the policy check are stand-ins; no account, venue, order, credential or real
control file is touched."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
from unittest import mock
import unittest

from executor import freqtrade_consumer as C
from executor import native_prepare_profile
from producer.contract_v1 import ContractError

DIGEST = 'a' * 64
PIN = 'b' * 64
NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
PATH = Path('/srv/qf-profiles/run-1')


class CandidateProfile(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.consumer = object.__new__(C.Consumer)
        self.consumer.db = Path(folder.name) / 'consumer.sqlite3'
        self.consumer.db.write_bytes(b'')
        self.manifest = {'expires_at': '2026-12-08T00:00:00Z', 'strategy_class': 'Minimum'}
        self.fragment = {'pairs': ['ETH/USDT:USDT', 'BTC/USDT:USDT']}
        self.evidence = {'score': 1.25, 'execution_commission_read': {'maker': '0.0002'}}
        self.profile = {'account_gate_scope': {'scope': 'gate'}, 'name': 'profile'}
        self.artifacts = ('artifact',)
        self.log = []
        for target, name, value in ((native_prepare_profile, 'prepare_profile', self.prepare),
                                    (C, '_policy_strategy', self.policy)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def files(self):
        return {'config_fragment.json': json.dumps(self.fragment).encode(),
                'evidence.json': json.dumps(self.evidence).encode(), 'strategy.py': b'class Minimum: pass\n'}

    def prepare(self, path, *, owner, record, manifest, now, expected_sha256):
        self.log.append(('prepare', path, owner, record, manifest, now, expected_sha256))
        return self.profile, self.artifacts

    def policy(self, source, strategy_class, scope, *, fragment=None, evidence=None):
        self.log.append(('policy', source, strategy_class, scope, fragment, evidence))

    def candidate(self, mode='live', version='2026.11', pin=PIN):
        return self.consumer._candidate_profile(DIGEST, self.manifest, self.files(), PATH, 'run-1', mode, version,
                                                NOW, pin)

    def test_the_profile_is_prepared_then_the_strategy_is_checked(self):
        profile, artifacts = self.candidate()
        self.assertIs(profile, self.profile)
        self.assertIs(artifacts, self.artifacts)
        self.assertEqual([entry[0] for entry in self.log], ['prepare', 'policy'])
        _, path, owner, record, manifest, now, pin = self.log[0]
        self.assertEqual((path, owner, manifest, now, pin),
                         (PATH, os.stat(self.consumer.db).st_uid, self.manifest, NOW, PIN))
        self.assertEqual(record, {'run_id': 'run-1', 'package_sha256': DIGEST, 'mode': 'live',
                                  'freqtrade_version_required': '2026.11', 'expires_at': '2026-12-08T00:00:00Z',
                                  'pairs': ['ETH/USDT:USDT', 'BTC/USDT:USDT'],
                                  'execution_commission_read': {'maker': '0.0002'}})
        self.assertEqual(self.log[1], ('policy', b'class Minimum: pass\n', 'Minimum', {'scope': 'gate'},
                                       self.fragment, self.evidence))

    def test_the_owner_is_the_database_owner(self):
        database = Path(self.consumer.db)

        def stat(path, *args, **kwargs):
            # Only the database file itself reports the expected owner; any other path, such as its folder, differs.
            uid = 7321 if Path(path) == database else 6543
            return os.stat_result((0o100600, 0, 0, 1, uid, 0, 0, 0, 0, 0))
        with mock.patch.object(Path, 'stat', stat):
            self.candidate()
        self.assertEqual(self.log[0][2], 7321)

    def test_the_inputs_reach_the_record(self):
        self.candidate(mode='dry', version='2026.12', pin=None)
        record = self.log[0][3]
        self.assertEqual((record['mode'], record['freqtrade_version_required']), ('dry', '2026.12'))
        self.assertIsNone(self.log[0][6])

    def test_no_commission_read_leaves_the_key_out(self):
        for evidence in ({'score': 1.25}, {'execution_commission_read': None}):
            with self.subTest(evidence=evidence):
                self.evidence = evidence
                self.log.clear()
                self.candidate()
                self.assertNotIn('execution_commission_read', self.log[0][3])
                self.assertEqual(self.log[1][5], evidence)

    def test_an_empty_commission_read_is_still_passed(self):
        for value in ({}, '', 0, False):
            with self.subTest(value=value):
                self.evidence = {'execution_commission_read': value}
                self.log.clear()
                self.candidate()
                self.assertEqual(repr(self.log[0][3]['execution_commission_read']), repr(value))

    def test_the_fragment_must_be_strict_json(self):
        for raw in (b'{"pairs": [1.5]}', b'{"pairs": [], "pairs": []}', b'{"pairs": null}'):
            with self.subTest(raw=raw):
                files = self.files()
                files['config_fragment.json'] = raw
                with self.assertRaises(ContractError):
                    self.consumer._candidate_profile(DIGEST, self.manifest, files, PATH, 'run-1', 'live',
                                                     '2026.11', NOW, PIN)
        self.assertEqual(self.log, [])

    def test_the_evidence_may_hold_real_numbers_but_no_duplicates(self):
        self.evidence = {'score': 0.75, 'nested': {'x': 1e-3}}
        self.candidate()
        self.assertEqual(self.log[1][5], self.evidence)
        files = self.files()
        files['evidence.json'] = b'{"score": 1, "score": 2}'
        self.log.clear()
        with self.assertRaisesRegex(ContractError, '^duplicate_data_key$'):
            self.consumer._candidate_profile(DIGEST, self.manifest, files, PATH, 'run-1', 'live', '2026.11', NOW, PIN)
        self.assertEqual(self.log, [])

    def test_a_fragment_without_pairs_is_refused_before_preparing(self):
        self.fragment = {}
        with self.assertRaises(KeyError):
            self.candidate()
        self.assertEqual(self.log, [])

    def test_preparer_and_policy_refusals_are_not_hidden(self):
        def refuse(*args, **kwargs):
            raise ContractError('stand_in_refusal')
        with mock.patch.object(native_prepare_profile, 'prepare_profile', refuse):
            with self.assertRaisesRegex(ContractError, '^stand_in_refusal$'):
                self.candidate()
        self.assertEqual(self.log, [])
        with mock.patch.object(C, '_policy_strategy', refuse):
            with self.assertRaisesRegex(ContractError, '^stand_in_refusal$'):
                self.candidate()
        self.assertEqual([entry[0] for entry in self.log], ['prepare'])

    def test_the_policy_reads_the_prepared_gate_scope(self):
        self.profile = {'account_gate_scope': {'scope': 'other'}}
        self.candidate()
        self.assertEqual(self.log[1][3], {'scope': 'other'})
        self.profile = {}
        with self.assertRaises(KeyError):
            self.candidate()


if __name__ == '__main__':
    unittest.main()
