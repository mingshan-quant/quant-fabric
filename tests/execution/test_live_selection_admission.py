"""Freqtrade consumer live selection: the admission of a prepared live run and the check made before a predecessor is
retired or the run is started.  The package, prepared-record, receipt and recorded-admission readers are stand-ins
over a temporary run table; no account, venue, order, credential or real control file is touched."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
from unittest import mock
import unittest

from executor import freqtrade_consumer as C
from producer.contract_v1 import ContractError, canonical, sha256

DIGEST = 'a' * 64
NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
PREPARED = '2026-11-30T08:00:00Z'


class Admission(unittest.TestCase):
    def setUp(self):
        self.consumer = object.__new__(C.Consumer)
        self.record = {'expires_at': '2026-12-08T00:00:00Z'}
        self.saved = {'kind': C.HOLDOUT, 'receipt_sha256': 'b' * 64}
        self.proof = dict(self.saved)
        self.log = []
        for name, value in (('_recorded_live_admission', self.recorded), ('_first_entry_receipt', self.receipt)):
            patcher = mock.patch.object(self.consumer, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def recorded(self, record):
        self.log.append(('recorded', record))
        return self.saved

    def receipt(self, c, manifest, files, record, now, saved):
        self.log.append(('receipt', c, manifest, files, record, now, saved))
        return self.proof

    def admit(self, existing=False, now=NOW):
        return self.consumer._admit_live_preparation('c', 'manifest', 'files', self.record, now, existing=existing)

    def test_a_new_preparation_reads_its_receipt(self):
        self.assertIs(self.admit(), self.proof)
        self.assertEqual(self.log, [('receipt', 'c', 'manifest', 'files', self.record, NOW, None)])

    def test_an_existing_preparation_compares_its_recorded_admission(self):
        self.assertIs(self.admit(existing=True), self.proof)
        self.assertEqual(self.log, [('recorded', self.record),
                                    ('receipt', 'c', 'manifest', 'files', self.record, NOW, self.saved)])

    def test_an_existing_preparation_must_keep_its_admission(self):
        self.proof = dict(self.saved, receipt_sha256='c' * 64)
        with self.assertRaisesRegex(ContractError, '^live_first_entry_admission_required$'):
            self.admit(existing=True)
        self.assertIs(self.admit(), self.proof)

    def test_a_missing_receipt_is_pending(self):
        self.proof = None
        for existing in (False, True):
            with self.subTest(existing=existing):
                with self.assertRaises(C.LiveEntryReceiptPending):
                    self.admit(existing=existing)

    def test_an_empty_receipt_is_not_pending(self):
        self.proof = {}
        self.assertEqual(self.admit(), {})

    def test_an_expired_package_is_refused_first(self):
        for now in (datetime(2026, 12, 8, tzinfo=timezone.utc), datetime(2026, 12, 9, tzinfo=timezone.utc)):
            with self.subTest(now=now):
                with self.assertRaisesRegex(ContractError, '^live_first_entry_expired$'):
                    self.admit(existing=True, now=now)
        self.assertEqual(self.log, [])
        self.assertIs(self.admit(now=datetime(2026, 12, 7, 23, 59, 59, 999999, tzinfo=timezone.utc)), self.proof)

    def test_the_expiry_must_be_a_utc_time(self):
        self.record['expires_at'] = '2026-12-08 00:00:00'
        with self.assertRaisesRegex(ContractError, '^utc_z_required$'):
            self.admit()


class Selection(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.consumer = object.__new__(C.Consumer)
        self.consumer.db = Path(folder.name) / 'consumer.sqlite3'
        self.record = {'mode': 'LIVE', 'package_sha256': DIGEST, 'live_entry_admission': 'recorded'}
        self.connection = sqlite3.connect(self.consumer.db)
        self.addCleanup(self.connection.close)
        self.connection.execute('CREATE TABLE runs (digest TEXT, prepared_at TEXT, record TEXT, status TEXT)')
        self.connection.execute('INSERT INTO runs VALUES (?,?,?,?)', (DIGEST, PREPARED, json.dumps(self.record),
                                                                       'PREPARED'))
        self.connection.commit()
        self.proof = {'kind': C.HOLDOUT, 'receipt_sha256': 'b' * 64}
        self.recorded_proof = dict(self.proof)
        self.log = []
        for name, value in (('_verified_package', self.package), ('_check_prepared', self.check),
                            ('_recorded_live_admission', self.recorded), ('_admit_live_preparation', self.admit)):
            patcher = mock.patch.object(self.consumer, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def package(self, digest, prepared):
        self.log.append(('package', digest, prepared))
        return 'manifest', 'files'

    def check(self, record):
        self.log.append(('check', record))

    def recorded(self, record):
        self.log.append(('recorded', record))
        return self.recorded_proof

    def admit(self, c, manifest, files, record, now, *, existing=False):
        self.log.append(('admit', c, manifest, files, record, now, existing))
        return self.proof

    def update(self, **fields):
        for key, value in fields.items():
            if key == 'record':
                value = json.dumps(value)
            self.connection.execute('UPDATE runs SET %s=?' % key, (value,))
        self.connection.commit()

    def verified(self, digest=DIGEST, predecessor=None, committed=None):
        return self.consumer._verified_live_selection(self.connection, digest, now=NOW, predecessor=predecessor,
                                                      committed_proof_sha256=committed)

    def refused(self, reason, **kwargs):
        with self.assertRaisesRegex(ContractError, '^' + reason + '$'):
            self.verified(**kwargs)

    def names(self):
        return [entry[0] for entry in self.log]

    def test_a_prepared_live_run_is_admitted_again(self):
        record, manifest, files, proof = self.verified()
        self.assertEqual((record, manifest, files), (self.record, 'manifest', 'files'))
        self.assertIs(proof, self.proof)
        self.assertEqual(self.log, [('package', DIGEST, datetime(2026, 11, 30, 8, tzinfo=timezone.utc)),
                                    ('check', self.record),
                                    ('admit', self.connection, 'manifest', 'files', self.record, NOW, True)])

    def test_only_a_prepared_run_is_selectable(self):
        for status in ('RUNNING', 'STOPPED', 'prepared', ''):
            with self.subTest(status=status):
                self.update(status=status)
                self.refused('live_first_entry_not_prepared')
        self.connection.execute('DELETE FROM runs')
        self.refused('live_first_entry_not_prepared')
        self.assertEqual(self.log, [])

    def test_another_package_is_not_this_run(self):
        self.refused('live_first_entry_not_prepared', digest='f' * 64)

    def test_the_prepared_record_must_be_this_live_package(self):
        for record in (dict(self.record, mode='DRYRUN'), dict(self.record, mode='live'),
                       {k: v for k, v in self.record.items() if k != 'mode'},
                       dict(self.record, package_sha256='f' * 64),
                       {k: v for k, v in self.record.items() if k != 'package_sha256'}):
            with self.subTest(record=record):
                self.update(record=record)
                self.refused('live_first_entry_prepared_identity')
        self.assertEqual(self.log, [])

    def test_a_bad_prepared_time_is_refused(self):
        self.update(prepared_at='2026-11-30 08:00:00')
        self.refused('utc_z_required')

    def test_reader_refusals_are_not_hidden(self):
        def refuse(*args, **kwargs):
            raise ContractError('stand_in_refusal')
        for name in ('_verified_package', '_check_prepared', '_admit_live_preparation'):
            with self.subTest(name=name), mock.patch.object(self.consumer, name, refuse):
                self.refused('stand_in_refusal')

    def test_a_committed_admission_is_read_back_not_admitted_again(self):
        committed = sha256(canonical(self.recorded_proof))
        self.assertEqual(self.verified(committed=committed)[3], self.recorded_proof)
        self.assertEqual(self.names(), ['package', 'check', 'recorded'])
        self.assertEqual(self.log[2], ('recorded', self.record))

    def test_a_committed_admission_must_not_have_changed(self):
        for committed in ('c' * 64, sha256(json.dumps(self.recorded_proof).encode()), ''):
            with self.subTest(committed=committed):
                self.refused('live_committed_admission_changed', committed=committed)
        self.assertNotIn('admit', self.names())

    def test_a_renewal_must_still_follow_the_expected_predecessor(self):
        self.proof = {'kind': C.RENEWAL, 'previous_digest': 'p' * 64}
        self.assertEqual(self.verified(predecessor='p' * 64)[3], self.proof)
        for predecessor in ('q' * 64, None):
            with self.subTest(predecessor=predecessor):
                self.refused('live_renewal_selection_predecessor_changed', predecessor=predecessor)
        self.recorded_proof = dict(self.proof)
        self.refused('live_renewal_selection_predecessor_changed', predecessor='q' * 64,
                     committed=sha256(canonical(self.recorded_proof)))

    def test_other_kinds_ignore_the_predecessor(self):
        for kind in (C.HOLDOUT, C.PROBE, C.DEVELOPMENT):
            with self.subTest(kind=kind):
                self.proof = {'kind': kind, 'previous_digest': 'p' * 64}
                self.assertEqual(self.verified(predecessor='q' * 64)[3], self.proof)

    def test_check_live_selection_returns_the_proof_hash(self):
        result = self.consumer.check_live_selection(DIGEST, now=NOW, predecessor=None, connection=self.connection)
        self.assertEqual(result, sha256(canonical(self.proof)))
        self.assertEqual(self.log[-1][5], NOW)

    def test_check_live_selection_passes_its_arguments(self):
        self.proof = {'kind': C.RENEWAL, 'previous_digest': 'p' * 64}
        self.recorded_proof = dict(self.proof)
        committed = sha256(canonical(self.recorded_proof))
        self.assertEqual(self.consumer.check_live_selection(DIGEST, now=NOW, predecessor='p' * 64,
                                                            connection=self.connection,
                                                            committed_proof_sha256=committed), committed)
        self.assertEqual(self.names()[-1], 'recorded')
        with self.assertRaisesRegex(ContractError, '^live_renewal_selection_predecessor_changed$'):
            self.consumer.check_live_selection(DIGEST, now=NOW, predecessor='q' * 64, connection=self.connection)

    def test_check_live_selection_defaults_to_the_current_time(self):
        before = datetime.now(timezone.utc)
        self.consumer.check_live_selection(DIGEST, connection=self.connection)
        after = datetime.now(timezone.utc)
        used = self.log[-1][5]
        self.assertEqual(used.tzinfo, timezone.utc)
        self.assertTrue(before <= used <= after)

    def test_check_live_selection_opens_its_own_connection(self):
        self.assertEqual(self.consumer.check_live_selection(DIGEST, now=NOW), sha256(canonical(self.proof)))
        used = self.log[-1][1]
        self.assertIsNot(used, self.connection)
        self.assertEqual(self.log[-1][-1], True)
        # The given decision time reaches the check made on the new connection, not the current time.
        self.assertEqual(self.log[-1][0], 'admit')
        self.assertEqual(self.log[-1][5], NOW)
        with self.assertRaises(sqlite3.ProgrammingError):
            used.execute('SELECT 1')

    def test_its_own_connection_keeps_the_predecessor_and_commitment(self):
        self.proof = {'kind': C.RENEWAL, 'previous_digest': 'p' * 64}
        self.recorded_proof = dict(self.proof)
        committed = sha256(canonical(self.recorded_proof))
        self.assertEqual(self.consumer.check_live_selection(DIGEST, now=NOW, predecessor='p' * 64,
                                                            committed_proof_sha256=committed), committed)
        self.assertEqual(self.names()[-1], 'recorded')
        with self.assertRaisesRegex(ContractError, '^live_renewal_selection_predecessor_changed$'):
            self.consumer.check_live_selection(DIGEST, now=NOW, predecessor='q' * 64)
        with self.assertRaisesRegex(ContractError, '^live_committed_admission_changed$'):
            self.consumer.check_live_selection(DIGEST, now=NOW, predecessor='p' * 64,
                                               committed_proof_sha256='c' * 64)


if __name__ == '__main__':
    unittest.main()
