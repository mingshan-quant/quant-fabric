"""Freqtrade consumer live first entry receipt: how the signed receipt beside a LIVE package is read and routed to its
holdout, probe or renewal originals before the protected first entry check, and the recorded admission bound to the
prepared input binding.  Every reader, original loader, rolling proof, training digest and the first entry check are
stand-ins; no account, venue, order, credential or real control file is touched."""
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
from unittest import mock
import unittest

from executor import freqtrade_consumer as C
from executor import native_prepare_profile, native_renewal_custody
from producer.contract_v1 import ContractError, canonical

NOW = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
DIGEST = 'a' * 64
RECEIPTS = Path('/srv/qf-receipts')


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)
        self.consumer = object.__new__(C.Consumer)
        self.consumer.directory = self.directory
        self.consumer.db = self.directory / 'consumer.sqlite3'
        self.consumer.db.write_bytes(b'')
        self.owner = self.consumer.db.stat().st_uid
        self.files, self.log = {}, []
        self.patch(native_prepare_profile, 'protected', self.protected)

    def patch(self, target, name, value):
        patcher = mock.patch.object(target, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def protected(self, path, *, owner, maximum):
        self.log.append(('read', Path(path), owner, maximum))
        if Path(path) not in self.files:
            raise FileNotFoundError(path)
        return self.files[Path(path)]


class Receipt(Base):
    def setUp(self):
        super().setUp()
        self.record = {'package_sha256': DIGEST, 'mode': 'LIVE'}
        self.manifest = {'strategy_class': 'S'}
        self.package_files = {'evidence.json': b'{}'}
        self.connection = object()
        self.rolling = ({'previous_digest': 'b' * 64, 'lineage': 'x'}, {'BTC/USDT:USDT': {'export': 1}})
        self.receipt_dir_error = None
        self.patch(self.consumer, 'live_entry_receipt_path', lambda digest: RECEIPTS / f'{digest}.json')
        self.patch(self.consumer, '_receipt_directory', self.receipt_directory)
        self.patch(self.consumer, '_holdout_originals', self.holdout_originals)
        self.patch(self.consumer, '_probe_originals', self.probe_originals)
        self.patch(self.consumer, '_bind_return_probe_drawdown', self.drawdown)
        self.patch(self.consumer, '_probe_package_time', self.package_time)
        self.patch(self.consumer, '_rollover_proof', self.rollover)
        self.patch(native_renewal_custody, 'original_training_sha256', self.training)
        self.patch(C, 'protected_first_entry', self.first_entry)

    def receipt_directory(self, owner):
        self.log.append(('directory', owner))
        if self.receipt_dir_error:
            raise self.receipt_dir_error

    def holdout_originals(self, path, owner, pin, *, kind):
        self.log.append(('holdout', path, owner, pin, kind))
        return ('holdout-originals', kind)

    def probe_originals(self, pin, now):
        self.log.append(('probe', pin, now))
        return 'probe-originals'

    def drawdown(self, record, files, probe):
        self.log.append(('drawdown', record, files, probe))

    def package_time(self, manifest):
        self.log.append(('signed_at', manifest))
        return 'signed-time'

    def rollover(self, c, manifest, files, record, now, *, previous):
        self.log.append(('rollover', c, manifest, files, record, now, previous))
        return self.rolling

    def training(self, directory, owner, originals, *, observer_pin):
        self.log.append(('training', directory, owner, originals, observer_pin))
        return 'c' * 64

    def first_entry(self, raw, record, files, now, **kwargs):
        self.log.append(('first_entry', raw, record, files, now, kwargs))
        return {'proof': 'admitted'}

    def write(self, document):
        raw = json.dumps(document).encode()
        self.files[RECEIPTS / f'{DIGEST}.json'] = raw
        return raw

    def receipt(self, saved=None):
        return self.consumer._first_entry_receipt(self.connection, self.manifest, self.package_files, self.record,
                                                  NOW, saved)

    def names(self):
        return [event[0] for event in self.log]

    def check(self, raw, **kwargs):
        expected = dict(renewal=None, renewal_original_sha256=None, holdout=None, probe=None, signed_at=None)
        expected.update(kwargs)
        self.assertEqual(self.log[-1], ('first_entry', raw, self.record, self.package_files, NOW, expected))

    def test_no_receipt_means_none_yet(self):
        self.assertIsNone(self.receipt())
        self.assertEqual(self.log, [('directory', self.owner), ('read', RECEIPTS / f'{DIGEST}.json', self.owner, 8192)])

    def test_a_missing_receipt_directory_also_means_none_yet(self):
        self.write({'kind': 'OTHER'})
        self.receipt_dir_error = FileNotFoundError('receipts')
        self.assertIsNone(self.receipt())
        self.assertEqual(self.names(), ['directory'])

    def test_other_directory_errors_are_not_hidden(self):
        self.receipt_dir_error = ContractError('live_receipt_directory')
        with self.assertRaisesRegex(ContractError, '^live_receipt_directory$'):
            self.receipt()
        self.receipt_dir_error = PermissionError('receipts')
        with self.assertRaises(PermissionError):
            self.receipt()
        self.receipt_dir_error = None
        with mock.patch.object(native_prepare_profile, 'protected', side_effect=PermissionError('owner')):
            with self.assertRaises(PermissionError):
                self.receipt()

    def test_the_receipt_is_read_for_the_record_package(self):
        self.record['package_sha256'] = 'd' * 64
        raw = json.dumps({'kind': 'OTHER'}).encode()
        self.files[RECEIPTS / f"{'d' * 64}.json"] = raw
        self.assertEqual(self.receipt(), {'proof': 'admitted'})
        self.assertEqual(self.log[1], ('read', RECEIPTS / f"{'d' * 64}.json", self.owner, 8192))
        self.check(raw)

    def test_the_receipt_must_be_strict_json(self):
        self.files[RECEIPTS / f'{DIGEST}.json'] = b'{"kind": "A", "kind": "B"}'
        with self.assertRaises(ContractError):
            self.receipt()
        self.assertNotIn('first_entry', self.names())

    def test_an_unknown_kind_or_shape_goes_to_the_check_with_no_originals(self):
        for document in ({'kind': 'OTHER'}, {}, ['FROZEN_HOLDOUT_MINIMUM_V1'], 'FROZEN_HOLDOUT_MINIMUM_V1',
                         {'kind': 'frozen_holdout_minimum_v1'}):
            with self.subTest(document=document):
                self.log.clear()
                raw = self.write(document)
                self.receipt()
                self.assertEqual(self.names(), ['directory', 'read', 'first_entry'])
                self.check(raw)

    def test_evaluated_minimum_receipts_load_their_holdout_originals(self):
        for kind in ('FROZEN_HOLDOUT_MINIMUM_V1', 'FROZEN_DEVELOPMENT_MINIMUM_V1'):
            with self.subTest(kind=kind):
                self.log.clear()
                raw = self.write({'kind': kind, 'original_sha256': 'e' * 64})
                self.receipt({'kind': 'ANY'})
                self.assertEqual(self.log[2], ('holdout', RECEIPTS / f'{DIGEST}.json', self.owner, 'e' * 64, kind))
                self.check(raw, holdout=('holdout-originals', kind))
                self.assertEqual(self.names(), ['directory', 'read', 'holdout', 'first_entry'])

    def test_a_holdout_receipt_without_a_pin_passes_none_to_the_loader(self):
        self.write({'kind': 'FROZEN_HOLDOUT_MINIMUM_V1'})
        self.receipt()
        self.assertIsNone(self.log[2][3])

    def test_a_probe_receipt_loads_its_plan_binds_drawdown_and_uses_the_package_time(self):
        raw = self.write({'kind': 'OWNER_EXECUTION_COST_PROBE_NOT_ECONOMIC', 'original_sha256': 'f' * 64})
        self.receipt()
        self.assertEqual(self.log[2:5], [('probe', 'f' * 64, NOW),
                                         ('drawdown', self.record, self.package_files, 'probe-originals'),
                                         ('signed_at', self.manifest)])
        self.check(raw, probe='probe-originals', signed_at='signed-time')

    def test_a_first_renewal_finds_its_predecessor_itself(self):
        raw = self.write({'kind': 'ROLLING_MINIMUM_RENEWAL_V1', 'decision': self.rolling[0]})
        self.receipt()
        self.assertEqual(self.log[2], ('rollover', self.connection, self.manifest, self.package_files, self.record,
                                       NOW, None))
        self.assertEqual(self.log[3], ('training', self.directory, self.owner, self.rolling[1], None))
        self.check(raw, renewal=self.rolling[0], renewal_original_sha256='c' * 64)

    def test_a_saved_renewal_pins_the_predecessor(self):
        self.write({'kind': 'ROLLING_MINIMUM_RENEWAL_V1', 'decision': self.rolling[0]})
        self.receipt({'kind': 'ROLLING_MINIMUM_RENEWAL_V1', 'previous_digest': 'b' * 64, 'previous_run_id': 'live-1'})
        self.assertEqual(self.log[2][6], ('b' * 64, 'live-1'))
        self.log.clear()
        self.receipt({})
        self.assertIsNone(self.log[2][6])

    def test_a_saved_admission_of_another_kind_cannot_become_a_renewal(self):
        self.write({'kind': 'ROLLING_MINIMUM_RENEWAL_V1', 'decision': self.rolling[0]})
        for saved in ({'kind': 'FROZEN_HOLDOUT_MINIMUM_V1'}, {'previous_digest': 'b' * 64, 'previous_run_id': 'x'}):
            with self.subTest(saved=saved):
                self.log.clear()
                with self.assertRaisesRegex(ContractError, '^live_first_entry_admission_required$'):
                    self.receipt(saved)
                self.assertNotIn('rollover', self.names())

    def test_the_renewal_decision_must_be_the_current_rolling_proof(self):
        self.write({'kind': 'ROLLING_MINIMUM_RENEWAL_V1', 'decision': dict(self.rolling[0], lineage='y')})
        with self.assertRaisesRegex(ContractError, '^live_renewal_training_binding$'):
            self.receipt()
        self.write({'kind': 'ROLLING_MINIMUM_RENEWAL_V1'})
        with self.assertRaisesRegex(ContractError, '^live_renewal_training_binding$'):
            self.receipt()
        self.write({'kind': 'ROLLING_MINIMUM_RENEWAL_V1', 'decision': self.rolling[0]})
        self.rolling = None
        with self.assertRaisesRegex(ContractError, '^live_renewal_training_binding$'):
            self.receipt()
        self.assertNotIn('training', self.names())
        self.assertNotIn('first_entry', self.names())

    def test_a_trainer_transition_passes_its_observer(self):
        self.rolling = (dict(self.rolling[0], trainer_observation_transition={'observer': '9' * 64}), self.rolling[1])
        self.write({'kind': 'ROLLING_MINIMUM_RENEWAL_V1', 'decision': self.rolling[0]})
        self.receipt()
        self.assertEqual(self.log[3][4], '9' * 64)

    def test_the_first_entry_result_is_returned_and_its_errors_pass_through(self):
        self.write({'kind': 'OTHER'})
        self.assertEqual(self.receipt(), {'proof': 'admitted'})

        def refuse(*args, **kwargs):
            raise ContractError('live_first_entry_refused')
        self.patch(C, 'protected_first_entry', refuse)
        with self.assertRaisesRegex(ContractError, '^live_first_entry_refused$'):
            self.receipt()


class RecordedAdmission(Base):
    def setUp(self):
        super().setUp()
        self.record = {'package_sha256': DIGEST, 'mode': 'LIVE',
                       'live_entry_admission': {'kind': 'FROZEN_HOLDOUT_MINIMUM_V1', 'receipt_sha256': 'b' * 64}}
        self.binding = self.directory / DIGEST / 'input/binding.json'
        self.files[self.binding] = canonical(self.record)

    def admitted(self):
        return self.consumer._recorded_live_admission(self.record)

    def test_each_admitted_kind_returns_the_recorded_proof(self):
        for kind in ('FROZEN_HOLDOUT_MINIMUM_V1', 'FROZEN_DEVELOPMENT_MINIMUM_V1',
                     'OWNER_EXECUTION_COST_PROBE_NOT_ECONOMIC', 'ROLLING_MINIMUM_RENEWAL_V1'):
            with self.subTest(kind=kind):
                self.record['live_entry_admission'] = {'kind': kind, 'receipt_sha256': 'b' * 64}
                self.files[self.binding] = canonical(self.record)
                self.assertIs(self.admitted(), self.record['live_entry_admission'])
        self.assertEqual(self.log[-1], ('read', self.binding, self.owner, 50000))

    def test_a_missing_or_unknown_admission_is_refused_before_the_binding_is_read(self):
        for proof in (None, 'FROZEN_HOLDOUT_MINIMUM_V1', ['FROZEN_HOLDOUT_MINIMUM_V1'], {}, {'kind': 'OTHER'},
                      {'kind': 'frozen_holdout_minimum_v1'}):
            with self.subTest(proof=proof):
                self.record['live_entry_admission'] = proof
                with self.assertRaisesRegex(ContractError, '^live_prepared_admission_missing$'):
                    self.admitted()
        del self.record['live_entry_admission']
        with self.assertRaisesRegex(ContractError, '^live_prepared_admission_missing$'):
            self.admitted()
        self.assertEqual(self.log, [])

    def test_the_prepared_binding_must_be_the_canonical_record(self):
        for body in (canonical(self.record) + b'\n', json.dumps(self.record).encode(),
                     canonical(dict(self.record, mode='DRYRUN'))):
            with self.subTest(body=body[:20]):
                self.files[self.binding] = body
                with self.assertRaisesRegex(ContractError, '^live_prepared_admission_binding_changed$'):
                    self.admitted()

    def test_the_binding_belongs_to_the_record_package(self):
        self.record['package_sha256'] = 'c' * 64
        self.files = {self.directory / ('c' * 64) / 'input/binding.json': canonical(self.record)}
        self.assertEqual(self.admitted()['kind'], 'FROZEN_HOLDOUT_MINIMUM_V1')
        self.files = {self.binding: canonical(self.record)}
        with self.assertRaises(FileNotFoundError):
            self.admitted()


if __name__ == '__main__':
    unittest.main()
