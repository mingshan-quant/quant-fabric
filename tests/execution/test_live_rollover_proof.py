"""Freqtrade consumer rollover proof: how a live renewal binds to the run it replaces and which pair exports moved
forward.  The run table is an in-memory database and the checkpoint, package and receipt readers are stand-ins; no
account, venue, order, credential or real control file is touched."""
from datetime import datetime, timezone
import json
import sqlite3
from unittest import mock
import unittest

from executor import freqtrade_consumer as C
from producer.contract_v1 import ContractError, canonical, sha256

DIGEST = 'a' * 64
RUN = 'run-1'
NOW = datetime(2026, 12, 1, 12, 0, 30, 900000, tzinfo=timezone.utc)
PREPARED = '2026-11-30T08:00:00Z'


def identity(sha, generation, **trained):
    # Each generation exports different files, so a proof that takes the old generation's exports is told apart.
    return {'sha256': sha, 'checkpoints': {pair: {'trained_at': at} for pair, at in trained.items()},
            'exports': {pair: 'export-' + generation + '-' + pair for pair in trained}}


class RolloverProof(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(':memory:')
        self.addCleanup(self.c.close)
        self.c.execute('CREATE TABLE runs (digest TEXT, run_id TEXT, prepared_at TEXT, record TEXT, status TEXT)')
        self.before = {'run_id': RUN, 'freqtrade_version_required': '2026.11'}
        self.record = {'account_gate_scope': {'freqtrade_version_required': '2026.11'}}
        self.insert(DIGEST, RUN, 'RUNNING')
        self.current = identity('n' * 64, 'new', BTC=200, ETH=150, SOL=90)
        self.old = identity('n' * 64, 'old', BTC=100, ETH=150, SOL=100)
        self.legacy = None
        self.forward = True
        self.predecessor = (DIGEST, RUN)
        self.log = []
        self.consumer = object.__new__(C.Consumer)
        for target, name, value in (
                (self.consumer, '_current_rollover_predecessor', self.current_predecessor),
                (self.consumer, '_verified_package', self.verified_package),
                (self.consumer, '_check_prepared', lambda before: self.log.append(('check', before))),
                (self.consumer, '_renewal_root_holdout', self.root_holdout),
                (C, 'rolling_checkpoint_identity', self.identity),
                (C, 'is_forward_checkpoint', self.is_forward)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def insert(self, digest, run, status, record=None, prepared=PREPARED):
        self.c.execute('INSERT INTO runs VALUES (?,?,?,?,?)',
                       (digest, run, prepared, json.dumps(self.before if record is None else record), status))

    def current_predecessor(self, record):
        self.log.append(('predecessor', record))
        return self.predecessor

    def verified_package(self, digest, prepared):
        self.log.append(('package', digest, prepared))
        return 'old-manifest', 'old-files'

    def root_holdout(self, before):
        self.log.append(('root', before))
        return {'root': 'holdout'}

    def identity(self, manifest, files, record, with_exports=False, normalize_legacy_trainer=False):
        self.log.append(('identity', manifest, files, record, with_exports, normalize_legacy_trainer))
        if manifest == 'manifest':
            return self.current
        return self.legacy if normalize_legacy_trainer else self.old

    def is_forward(self, current, old, *, observed_at):
        self.log.append(('forward', current, old, observed_at))
        return self.forward

    def proof(self, previous=None):
        return self.consumer._rollover_proof(self.c, 'manifest', 'files', self.record, NOW, previous=previous)

    def names(self):
        return [entry[0] for entry in self.log]

    def test_a_forward_running_predecessor_gives_the_decision_and_advanced_exports(self):
        decision, advanced = self.proof()
        self.assertEqual(decision, {'previous_digest': DIGEST, 'previous_run_id': RUN,
                                    'previous_record_sha256': sha256(canonical(self.before)),
                                    'lineage_sha256': 'n' * 64, 'checkpoints': self.current['checkpoints'],
                                    'root_holdout': {'root': 'holdout'}})
        self.assertEqual(advanced, {'BTC': 'export-new-BTC'})
        self.assertEqual(self.names(), ['identity', 'predecessor', 'package', 'check', 'root', 'identity', 'forward'])

    def test_the_readers_get_the_right_inputs(self):
        self.proof()
        self.assertEqual(self.log[0], ('identity', 'manifest', 'files', self.record, True, False))
        self.assertEqual(self.log[1], ('predecessor', self.record))
        self.assertEqual(self.log[2], ('package', DIGEST, datetime(2026, 11, 30, 8, tzinfo=timezone.utc)))
        self.assertEqual(self.log[3], ('check', self.before))
        self.assertEqual(self.log[4], ('root', self.before))
        self.assertEqual(self.log[5], ('identity', 'old-manifest', 'old-files', self.before, False, False))
        self.assertEqual(self.log[6], ('forward', self.current, self.old, int(NOW.timestamp())))
        self.assertIs(type(self.log[6][3]), int)

    def test_no_current_lineage_reads_nothing_else(self):
        self.current = None
        self.assertIsNone(self.proof())
        self.assertIsNone(self.proof(previous=(DIGEST, RUN)))
        self.assertEqual(self.names(), ['identity', 'identity'])

    def test_no_predecessor_means_no_proof(self):
        self.predecessor = None
        self.assertIsNone(self.proof())
        self.assertEqual(self.names(), ['identity', 'predecessor'])

    def test_a_named_previous_run_skips_the_receipt_lookup(self):
        self.predecessor = ('f' * 64, 'other')
        decision, _ = self.proof(previous=(DIGEST, RUN))
        self.assertEqual((decision['previous_digest'], decision['previous_run_id']), (DIGEST, RUN))
        self.assertNotIn('predecessor', self.names())

    def test_the_run_must_match_digest_and_run_id(self):
        self.c.execute('DELETE FROM runs')
        self.insert(DIGEST, 'run-2', 'RUNNING')
        self.insert('b' * 64, RUN, 'RUNNING')
        for previous in (None, (DIGEST, RUN)):
            with self.subTest(previous=previous):
                self.assertIsNone(self.proof(previous))
        self.assertNotIn('package', self.names())

    def test_a_current_predecessor_must_still_be_running(self):
        for status in ('STOPPED', 'PREPARED', 'FAILED', 'running', ''):
            with self.subTest(status=status):
                self.c.execute('UPDATE runs SET status=?', (status,))
                self.assertIsNone(self.proof())
        self.assertNotIn('package', self.names())

    def test_a_named_previous_run_may_be_running_or_stopped(self):
        for status in ('RUNNING', 'STOPPED'):
            with self.subTest(status=status):
                self.c.execute('UPDATE runs SET status=?', (status,))
                self.assertIsNotNone(self.proof(previous=(DIGEST, RUN)))
        for status in ('PREPARED', 'FAILED', 'stopped'):
            with self.subTest(status=status):
                self.c.execute('UPDATE runs SET status=?', (status,))
                self.assertIsNone(self.proof(previous=(DIGEST, RUN)))

    def test_the_freqtrade_version_must_not_change(self):
        for before, scope in (({'freqtrade_version_required': '2026.10'}, {'freqtrade_version_required': '2026.11'}),
                              ({}, {'freqtrade_version_required': '2026.11'}),
                              ({'freqtrade_version_required': '2026.11'}, {})):
            with self.subTest(before=before, scope=scope):
                self.c.execute('UPDATE runs SET record=?', (json.dumps(before),))
                self.record = {'account_gate_scope': scope}
                self.log.clear()
                self.assertIsNone(self.proof())
                self.assertNotIn('package', self.names())

    def test_a_version_missing_on_both_sides_still_matches(self):
        self.before = {'status': 'running'}
        self.c.execute('UPDATE runs SET record=?', (json.dumps(self.before),))
        self.record = {'account_gate_scope': {}}
        decision, _ = self.proof()
        self.assertEqual(decision['previous_record_sha256'], sha256(canonical(self.before)))
        self.assertEqual((decision['previous_digest'], decision['previous_run_id']), (DIGEST, RUN))

    def test_a_missing_gate_scope_is_not_hidden(self):
        self.record = {}
        with self.assertRaises(KeyError):
            self.proof()

    def test_package_and_prepared_checks_are_not_hidden(self):
        def refuse(*args):
            raise ContractError('stand_in_refusal')
        for name in ('_verified_package', '_check_prepared', '_renewal_root_holdout'):
            with self.subTest(name=name), mock.patch.object(self.consumer, name, refuse):
                with self.assertRaisesRegex(ContractError, '^stand_in_refusal$'):
                    self.proof()

    def test_a_bad_prepared_time_is_refused(self):
        self.c.execute('UPDATE runs SET prepared_at=?', ('2026-11-30 08:00:00',))
        with self.assertRaisesRegex(ContractError, '^utc_z_required$'):
            self.proof()

    def test_a_backward_checkpoint_gives_no_proof(self):
        self.forward = False
        self.assertIsNone(self.proof())
        self.assertEqual(self.names()[-1], 'forward')

    def test_a_changed_lineage_reads_the_legacy_trainer_normalization(self):
        self.old = identity('o' * 64, 'old', BTC=300, ETH=300, SOL=300)
        self.legacy = identity('l' * 64, 'legacy', BTC=100, ETH=200, SOL=90)
        decision, advanced = self.proof()
        self.assertEqual(decision['trainer_observation_transition'], C.R1314_TRAINER_OBSERVATION)
        self.assertEqual(decision['lineage_sha256'], 'n' * 64)
        self.assertEqual(decision['checkpoints'], self.current['checkpoints'])
        self.assertIsNot(decision['trainer_observation_transition'], C.R1314_TRAINER_OBSERVATION)
        self.assertEqual(self.log[6], ('identity', 'old-manifest', 'old-files', self.before, False, True))
        self.assertEqual(self.log[7], ('forward', self.current, self.legacy, int(NOW.timestamp())))
        self.assertEqual(advanced, {'BTC': 'export-new-BTC'})

    def test_an_unchanged_lineage_is_not_normalized(self):
        decision, _ = self.proof()
        self.assertNotIn('trainer_observation_transition', decision)
        self.assertEqual(self.names().count('identity'), 2)

    def test_an_unreadable_old_lineage_is_not_normalized(self):
        self.old = None
        self.forward = False
        self.assertIsNone(self.proof())
        self.assertEqual(self.names().count('identity'), 2)
        self.assertEqual(self.log[-1][2], None)

    def test_only_strictly_later_training_counts_as_advanced(self):
        self.current = identity('n' * 64, 'new', BTC=101, ETH=150, SOL=99, XRP=5)
        self.old = identity('n' * 64, 'old', BTC=100, ETH=150, SOL=100, XRP=4)
        _, advanced = self.proof()
        self.assertEqual(advanced, {'BTC': 'export-new-BTC', 'XRP': 'export-new-XRP'})

    def test_nothing_advanced_is_still_a_proof(self):
        self.current = identity('n' * 64, 'new', BTC=100)
        self.old = identity('n' * 64, 'old', BTC=100)
        decision, advanced = self.proof()
        self.assertEqual(advanced, {})
        self.assertEqual(decision['checkpoints'], {'BTC': {'trained_at': 100}})


if __name__ == '__main__':
    unittest.main()
