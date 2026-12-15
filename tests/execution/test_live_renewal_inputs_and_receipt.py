"""Freqtrade consumer live renewal: the inputs gathered for a renewal (package hash, verified package, LIVE run id,
candidate profile, record, commission policy, no existing run, rolling proof) and the receipt bytes built from them
(training original, earliest validity, canonical body, protected first entry check).  The intake, package check,
profile builder, commission policy, rolling proof, training digest and first entry check are stand-ins; the
consumer database is a temporary SQLite file.  No account, venue, order, credential or real control file is touched."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
from unittest import mock
import unittest

from executor import freqtrade_consumer as C
from executor import native_prepare_profile, native_renewal_custody
from producer.contract_v1 import ContractError, canonical, sha256

NOW = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
DIGEST = 'a' * 64
EVIDENCE = json.dumps({'freqtrade_version': '2026.11', 'metric': 1.25}).encode()
FRAGMENT = json.dumps({'pairs': ['BTC/USDT:USDT', 'ETH/USDT:USDT']}).encode()


def stamp(text):
    return int(datetime.fromisoformat(text.replace('Z', '+00:00')).timestamp())


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)
        self.consumer = object.__new__(C.Consumer)
        self.consumer.directory = self.directory
        self.consumer.db = self.directory / 'consumer.sqlite3'
        with sqlite3.connect(self.consumer.db) as c:
            c.execute('CREATE TABLE runs (digest TEXT PRIMARY KEY, run_id TEXT UNIQUE NOT NULL, status TEXT NOT NULL, '
                      'prepared_at TEXT NOT NULL, record BLOB NOT NULL)')
        c.close()
        self.log = []

    def patch(self, target, name, value):
        patcher = mock.patch.object(target, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)


class Receipt(Base):
    def setUp(self):
        super().setUp()
        self.record = {'expires_at': '2026-12-09T00:00:00Z', 'native_profile_sha256': 'b' * 64, 'mode': 'LIVE'}
        self.files = {'evidence.json': EVIDENCE, 'config_fragment.json': FRAGMENT}
        self.decision = {'previous_digest': 'c' * 64, 'previous_run_id': 'live-old',
                         'checkpoints': {'BTC/USDT:USDT': {'valid_until': stamp('2026-12-10T00:00:00Z')},
                                         'ETH/USDT:USDT': {'valid_until': stamp('2026-12-11T00:00:00Z')}}}
        self.originals = {'BTC/USDT:USDT': {'export': 'one'}}
        self.patch(native_renewal_custody, 'original_training_sha256', self.training)
        self.patch(C, 'protected_first_entry', self.first_entry)
        self.first_entry_error = None

    def training(self, directory, owner, originals, **kwargs):
        self.log.append(('training', directory, owner, originals, kwargs))
        return 'd' * 64

    def first_entry(self, raw, record, files, now, **kwargs):
        self.log.append(('first_entry', raw, record, files, now, kwargs))
        if self.first_entry_error:
            raise self.first_entry_error
        return {'ignored': True}

    def receipt(self):
        return self.consumer._live_renewal_receipt(DIGEST, self.record, self.files, self.decision, self.originals, NOW)

    def body(self, raw):
        return json.loads(raw)

    def test_the_receipt_is_the_canonical_renewal_body(self):
        raw = self.receipt()
        self.assertEqual(raw, canonical({'schema_version': 1, 'kind': 'ROLLING_MINIMUM_RENEWAL_V1',
                                         'package_sha256': DIGEST, 'profile_sha256': 'b' * 64,
                                         'evidence_sha256': sha256(EVIDENCE), 'original_sha256': 'd' * 64,
                                         'valid_until': '2026-12-09T00:00:00Z', 'decision': self.decision}))
        self.assertIsInstance(raw, bytes)

    def test_the_training_original_is_read_from_this_consumer_with_no_observer_by_default(self):
        self.receipt()
        owner = self.consumer.db.stat().st_uid
        self.assertEqual(self.log[0], ('training', self.directory, owner, self.originals, {'observer_pin': None}))

    def test_a_trainer_transition_passes_its_observer_pin(self):
        self.decision['trainer_observation_transition'] = {'observer': 'e' * 64, 'other': 'x'}
        raw = self.receipt()
        self.assertEqual(self.log[0][4], {'observer_pin': 'e' * 64})
        self.assertEqual(self.body(raw)['decision']['trainer_observation_transition']['observer'], 'e' * 64)
        self.log.clear()
        self.decision['trainer_observation_transition'] = {'other': 'x'}
        self.receipt()
        self.assertEqual(self.log[0][4], {'observer_pin': None})

    def test_the_receipt_is_valid_until_the_earliest_expiry_or_checkpoint(self):
        cases = (('2026-12-09T00:00:00Z', ('2026-12-10T00:00:00Z', '2026-12-11T00:00:00Z'), '2026-12-09T00:00:00Z'),
                 ('2026-12-12T00:00:00Z', ('2026-12-10T00:00:00Z', '2026-12-11T00:00:00Z'), '2026-12-10T00:00:00Z'),
                 ('2026-12-12T00:00:00Z', ('2026-12-11T06:30:00Z', '2026-12-10T12:15:00Z'), '2026-12-10T12:15:00Z'),
                 ('2026-12-10T00:00:00Z', ('2026-12-10T00:00:00Z', '2026-12-10T00:00:00Z'), '2026-12-10T00:00:00Z'))
        for expires, checkpoints, expected in cases:
            with self.subTest(expires=expires, checkpoints=checkpoints):
                self.record['expires_at'] = expires
                for (pair, point), at in zip(self.decision['checkpoints'].items(), checkpoints):
                    point['valid_until'] = stamp(at)
                self.assertEqual(self.body(self.receipt())['valid_until'], expected)

    def test_a_single_checkpoint_still_counts_to_the_second(self):
        self.decision['checkpoints'] = {'BTC/USDT:USDT': {'valid_until': stamp('2026-12-02T03:04:05Z')}}
        self.assertEqual(self.body(self.receipt())['valid_until'], '2026-12-02T03:04:05Z')

    def test_the_evidence_and_profile_digests_come_from_the_inputs(self):
        self.files['evidence.json'] = EVIDENCE + b' '
        self.record['native_profile_sha256'] = 'f' * 64
        body = self.body(self.receipt())
        self.assertEqual((body['evidence_sha256'], body['profile_sha256']), (sha256(EVIDENCE + b' '), 'f' * 64))
        self.assertEqual(body['package_sha256'], DIGEST)

    def test_the_first_entry_check_sees_the_exact_bytes_and_renewal(self):
        raw = self.receipt()
        self.assertEqual(self.log[1], ('first_entry', raw, self.record, self.files, NOW,
                                       {'renewal': self.decision, 'renewal_original_sha256': 'd' * 64}))
        self.assertEqual([event[0] for event in self.log], ['training', 'first_entry'])

    def test_a_refused_first_entry_check_returns_no_receipt(self):
        self.first_entry_error = ContractError('live_first_entry_refused')
        with self.assertRaisesRegex(ContractError, '^live_first_entry_refused$'):
            self.receipt()

    def test_a_training_failure_stops_before_the_first_entry_check(self):
        def failing(*args, **kwargs):
            raise ContractError('renewal_original_training')
        self.patch(native_renewal_custody, 'original_training_sha256', failing)
        with self.assertRaisesRegex(ContractError, '^renewal_original_training$'):
            self.receipt()
        self.assertEqual(self.log, [])


class Inputs(Base):
    def setUp(self):
        super().setUp()
        self.manifest = {'producer_id': 'producer-1', 'strategy_class': 'RollingStrategy',
                         'expires_at': '2026-12-09T00:00:00Z'}
        self.files = {'evidence.json': EVIDENCE, 'config_fragment.json': FRAGMENT}
        self.profile = {'account_gate_scope': {'environment': 'LIVE', 'signal_ttl_seconds': 120},
                        'native_profile_sha256': 'b' * 64, 'mode': 'DRYRUN', 'pairs': ['stale'],
                        'run_id': 'live-new'}
        self.commission = {'policy': 'current'}
        self.rolling = ({'previous_digest': 'c' * 64}, {'BTC/USDT:USDT': {'export': 'one'}})
        self.patch(self.consumer, '_verified_package', self.verified)
        self.patch(self.consumer, '_candidate_profile', self.candidate)
        self.patch(self.consumer, '_rollover_proof', self.rollover)
        self.patch(native_prepare_profile, 'execution_run_id', self.run_id)
        self.patch(C, '_current_commission_policy', self.policy)

    def verified(self, digest, at):
        self.log.append(('verified', digest, at))
        return self.manifest, self.files

    def run_id(self, digest, version, mode):
        self.log.append(('run_id', digest, version, mode))
        return 'live-new'

    def candidate(self, *args):
        self.log.append(('profile',) + args)
        return dict(self.profile), ['artifact']

    def policy(self, manifest, files, scope, **kwargs):
        self.log.append(('policy', manifest, files, scope, kwargs))
        return self.commission

    def rollover(self, c, manifest, files, record, now, **kwargs):
        self.assertIsInstance(c, sqlite3.Connection)
        c.execute('SELECT 1').fetchone()
        self.log.append(('rollover', manifest, files, dict(record), now, kwargs))
        return self.rolling

    def inputs(self, digest=DIGEST, native=Path('/srv/native-profile.json')):
        return self.consumer._live_renewal_inputs(digest, native, NOW)

    def names(self):
        return [event[0] for event in self.log]

    def expected_record(self, **changes):
        record = dict(self.profile, package_sha256=DIGEST, mode='LIVE', producer_id='producer-1',
                      strategy_class='RollingStrategy', expires_at='2026-12-09T00:00:00Z',
                      pairs=['BTC/USDT:USDT', 'ETH/USDT:USDT'], execution_commission_read={'policy': 'current'})
        record.update(changes)
        return record

    def test_the_inputs_are_the_live_record_files_and_rolling_proof(self):
        record, files, decision, originals = self.inputs()
        self.assertEqual(record, self.expected_record())
        self.assertIs(files, self.files)
        self.assertIs(decision, self.rolling[0])
        self.assertIs(originals, self.rolling[1])
        self.assertEqual(self.names(), ['verified', 'run_id', 'profile', 'policy', 'rollover'])

    def test_the_package_hash_is_checked_before_anything_is_read(self):
        class Text(str):
            pass
        for digest in ('A' * 64, 'a' * 63, 'a' * 65, 'g' * 64, 'a' * 64 + '\n', None, b'a' * 64, 1, Text(DIGEST)):
            with self.subTest(digest=digest):
                with self.assertRaisesRegex(ContractError, '^consumer_package_hash$'):
                    self.inputs(digest)
        self.assertEqual(self.log, [])

    def test_the_verified_package_is_read_at_now(self):
        self.inputs()
        self.assertEqual(self.log[0], ('verified', DIGEST, NOW))

    def test_the_run_id_is_the_live_id_for_the_evidence_engine_version(self):
        self.files['evidence.json'] = json.dumps({'freqtrade_version': '2026.12'}).encode()
        self.inputs()
        self.assertEqual(self.log[1], ('run_id', DIGEST, '2026.12', 'LIVE'))

    def test_the_candidate_profile_is_built_for_live_without_a_pin(self):
        native = Path('/srv/other-profile.json')
        self.inputs(native=native)
        self.assertEqual(self.log[2], ('profile', DIGEST, self.manifest, self.files, native, 'live-new', 'LIVE',
                                       '2026.11', NOW, None))

    def test_the_record_overrides_profile_fields_with_the_signed_package(self):
        record = self.inputs()[0]
        self.assertEqual((record['mode'], record['pairs'], record['package_sha256']),
                         ('LIVE', ['BTC/USDT:USDT', 'ETH/USDT:USDT'], DIGEST))
        self.assertEqual(record['account_gate_scope'], self.profile['account_gate_scope'])

    def test_the_commission_policy_reads_the_profile_scope(self):
        self.inputs()
        self.assertEqual(self.log[3], ('policy', self.manifest, self.files, self.profile['account_gate_scope'], {}))
        self.assertEqual(self.log[4][3]['execution_commission_read'], {'policy': 'current'})

    def test_an_empty_commission_policy_is_still_recorded_as_returned(self):
        self.commission = {}
        record = self.inputs()[0]
        self.assertIs(record['execution_commission_read'], self.commission)

    def test_no_commission_policy_leaves_the_field_out(self):
        self.commission = None
        record = self.inputs()[0]
        self.assertNotIn('execution_commission_read', record)
        self.assertNotIn('execution_commission_read', self.log[4][3])

    def test_the_rolling_proof_sees_the_finished_record(self):
        self.inputs()
        self.assertEqual(self.log[4], ('rollover', self.manifest, self.files, self.expected_record(), NOW, {}))

    def test_an_existing_run_of_the_package_is_refused_before_the_proof(self):
        for status in ('RUNNING', 'STOPPED', 'PREPARED'):
            with self.subTest(status=status):
                self.log.clear()
                with sqlite3.connect(self.consumer.db) as c:
                    c.execute('DELETE FROM runs')
                    c.execute('INSERT INTO runs VALUES (?,?,?,?,?)', (DIGEST, 'run-' + status, status,
                                                                      '2026-11-30T00:00:00Z', b'{}'))
                c.close()
                with self.assertRaisesRegex(ContractError, '^live_renewal_receipt_existing_run$'):
                    self.inputs()
                self.assertNotIn('rollover', self.names())

    def test_a_run_of_another_package_does_not_block(self):
        with sqlite3.connect(self.consumer.db) as c:
            c.execute('INSERT INTO runs VALUES (?,?,?,?,?)', ('b' * 64, 'run-other', 'RUNNING',
                                                              '2026-11-30T00:00:00Z', b'{}'))
        c.close()
        self.assertEqual(self.inputs()[0], self.expected_record())

    def test_no_rolling_proof_is_refused(self):
        self.rolling = None
        with self.assertRaisesRegex(ContractError, '^live_renewal_training_binding$'):
            self.inputs()

    def test_a_package_or_profile_failure_stops_the_renewal(self):
        def refuse(*args):
            raise ContractError('verified_package_required')
        self.patch(self.consumer, '_verified_package', refuse)
        with self.assertRaisesRegex(ContractError, '^verified_package_required$'):
            self.inputs()
        self.assertEqual(self.log, [])

    def test_the_consumer_database_is_closed_after_the_check(self):
        opened = []
        real = self.consumer.connect

        def connect():
            opened.append(real())
            return opened[-1]
        self.patch(self.consumer, 'connect', connect)
        self.inputs()
        with self.assertRaises(sqlite3.ProgrammingError):
            opened[0].execute('SELECT 1')


if __name__ == '__main__':
    unittest.main()
