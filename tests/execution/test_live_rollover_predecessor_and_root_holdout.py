"""Freqtrade consumer live renewal predecessor: the running LIVE run named by the local switch and runtime selection,
and the root holdout admission that a renewal chain must keep.  The protected reader, the recorded admission check and
the receipt paths are stand-ins backed by in-memory bytes; no account, venue, order, credential or real control file
is touched."""
import json
from pathlib import Path
import tempfile
from unittest import mock
import unittest

from executor import freqtrade_consumer as C
from executor import native_prepare_profile
from producer.contract_v1 import ContractError, canonical, sha256

DIGEST = 'a' * 64
RUN = 'live-' + '1' * 32
CONTROL = Path('/srv/qf-control')
ADMISSION = '^live_renewal_predecessor_admission$'
DEFAULT = object()


def raw(value):
    return json.dumps(value).encode()


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.consumer = object.__new__(C.Consumer)
        self.consumer.directory = Path(folder.name)
        self.consumer.db = Path(folder.name) / 'consumer.sqlite3'
        self.consumer.db.write_bytes(b'')
        self.owner = self.consumer.db.stat().st_uid
        self.files, self.reads = {}, []
        patcher = mock.patch.object(native_prepare_profile, 'protected', self.protected)
        patcher.start()
        self.addCleanup(patcher.stop)

    def protected(self, path, *, owner, maximum):
        self.reads.append((Path(path), owner, maximum))
        if Path(path) not in self.files:
            raise FileNotFoundError(path)
        return self.files[Path(path)]


class Predecessor(Base):
    def setUp(self):
        super().setUp()
        self.switch = {'phase': 'ON', 'enabled': True, 'manage_existing': True, 'package_sha256': DIGEST, 'run_id': RUN}
        self.runtime = {'selected_package_sha256': DIGEST, 'other': 1}
        self.record = {'account_gate_scope': {'live_switch_file': str(CONTROL / 'live_switch.json')}}
        self.write()

    def write(self):
        self.files[CONTROL / 'live_switch.json'] = raw(self.switch)
        self.files[CONTROL / 'native_live_runtime.json'] = raw(self.runtime)

    def predecessor(self):
        return self.consumer._current_rollover_predecessor(self.record)

    def test_the_switched_on_selected_live_run_is_the_predecessor(self):
        self.assertEqual(self.predecessor(), (DIGEST, RUN))
        self.assertEqual(self.reads, [(CONTROL / 'live_switch.json', self.owner, 8192),
                                      (CONTROL / 'native_live_runtime.json', self.owner, 50000)])

    def test_the_runtime_file_sits_beside_the_switch_named_by_the_record(self):
        other = Path('/srv/other-control')
        self.record['account_gate_scope']['live_switch_file'] = str(other / 'switch-v2.json')
        self.files[other / 'switch-v2.json'] = raw(self.switch)
        self.files[other / 'native_live_runtime.json'] = raw(self.runtime)
        self.assertEqual(self.predecessor(), (DIGEST, RUN))
        self.assertEqual([read[0] for read in self.reads], [other / 'switch-v2.json', other / 'native_live_runtime.json'])

    def test_a_missing_switch_or_runtime_means_no_predecessor(self):
        del self.files[CONTROL / 'native_live_runtime.json']
        self.assertIsNone(self.predecessor())
        del self.files[CONTROL / 'live_switch.json']
        self.assertIsNone(self.predecessor())
        self.assertEqual(self.reads[-1][0], CONTROL / 'live_switch.json')

    def test_other_read_errors_are_not_hidden(self):
        self.files[CONTROL / 'live_switch.json'] = b'{"phase": "ON", "phase": "OFF"}'
        with self.assertRaises(ContractError):
            self.predecessor()
        self.write()
        with mock.patch.object(native_prepare_profile, 'protected', side_effect=PermissionError('owner')):
            with self.assertRaises(PermissionError):
                self.predecessor()

    def test_the_switch_must_be_on_enabled_and_managing_the_existing_run(self):
        for key, value in (('phase', 'OFF'), ('phase', 'on'), ('phase', None), ('enabled', 1), ('enabled', 'true'),
                           ('enabled', None), ('manage_existing', 1), ('manage_existing', False),
                           ('manage_existing', None)):
            with self.subTest(key=key, value=value):
                self.setUp()
                if value is None:
                    del self.switch[key]
                else:
                    self.switch[key] = value
                self.write()
                self.assertIsNone(self.predecessor())

    def test_the_package_and_run_must_be_well_formed(self):
        for key, value in (('package_sha256', 'A' * 64), ('package_sha256', 'a' * 63), ('package_sha256', 1),
                           ('package_sha256', None), ('run_id', 'dry-' + '1' * 32), ('run_id', 'live-' + '1' * 31),
                           ('run_id', 'live-' + 'A' * 32), ('run_id', 'live-' + '1' * 33), ('run_id', 7),
                           ('run_id', None)):
            with self.subTest(key=key, value=value):
                self.setUp()
                if value is None:
                    del self.switch[key]
                else:
                    self.switch[key] = value
                self.write()
                self.assertIsNone(self.predecessor())

    def test_an_upper_case_package_is_refused_even_when_selected(self):
        self.switch['package_sha256'] = self.runtime['selected_package_sha256'] = 'A' * 64
        self.write()
        self.assertIsNone(self.predecessor())

    def test_the_switch_path_is_read_as_the_record_names_it(self):
        named = CONTROL / '..' / 'qf-control' / 'live_switch.json'
        self.record['account_gate_scope']['live_switch_file'] = str(named)
        self.files = {named: raw(self.switch), named.with_name('native_live_runtime.json'): raw(self.runtime)}
        self.assertEqual(self.predecessor(), (DIGEST, RUN))
        self.assertEqual(self.reads[0][0], named)

    def test_the_runtime_must_select_the_switched_package(self):
        for selected in ('b' * 64, 1, 'A' * 64):
            with self.subTest(selected=selected):
                self.runtime['selected_package_sha256'] = selected
                self.write()
                self.assertIsNone(self.predecessor())
        del self.runtime['selected_package_sha256']
        self.write()
        self.assertIsNone(self.predecessor())


class RootHoldout(Base):
    def setUp(self):
        super().setUp()
        self.admitted = []
        patcher = mock.patch.object(self.consumer, '_recorded_live_admission', self.recorded)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.object(self.consumer, 'live_entry_receipt_path', lambda digest: CONTROL / f'{digest}.json')
        patcher.start()
        self.addCleanup(patcher.stop)
        self.holdout = {'kind': 'FROZEN_HOLDOUT_MINIMUM_V1', 'package_sha256': 'b' * 64, 'decision': {'evaluation': 'x'}}
        self.renewal = {'kind': 'ROLLING_MINIMUM_RENEWAL_V1', 'package_sha256': DIGEST,
                        'decision': {'root_holdout': {}}}

    def recorded(self, before):
        self.admitted.append(before)

    def receipt(self, document):
        body = json.dumps(document, indent=1).encode()
        self.files[CONTROL / f"{document['package_sha256']}.json"] = body
        return sha256(body)

    def holdout_before(self):
        self.holdout['package_sha256'] = DIGEST
        pin = self.receipt(self.holdout)
        return {'package_sha256': DIGEST, 'live_entry_admission': {'kind': C.HOLDOUT, 'receipt_sha256': pin}}

    def renewal_before(self, anchor=DEFAULT):
        root_pin = self.receipt(self.holdout)
        anchor = {'package_sha256': 'b' * 64, 'receipt_sha256': root_pin} if anchor is DEFAULT else anchor
        self.renewal['decision']['root_holdout'] = dict(anchor) if isinstance(anchor, dict) else anchor
        pin = self.receipt(self.renewal)
        return {'package_sha256': DIGEST,
                'live_entry_admission': {'kind': C.RENEWAL, 'receipt_sha256': pin, 'root_holdout': anchor}}

    def root(self, before):
        return self.consumer._renewal_root_holdout(before)

    def test_the_kinds_are_the_holdout_and_renewal_constants(self):
        self.assertEqual((C.HOLDOUT, C.RENEWAL), ('FROZEN_HOLDOUT_MINIMUM_V1', 'ROLLING_MINIMUM_RENEWAL_V1'))

    def test_a_holdout_predecessor_is_its_own_root(self):
        before = self.holdout_before()
        self.assertNotEqual(self.files[CONTROL / f'{DIGEST}.json'], canonical(self.holdout))
        self.assertEqual(self.root(before), {'package_sha256': DIGEST,
                                             'receipt_sha256': before['live_entry_admission']['receipt_sha256']})
        self.assertEqual(self.admitted, [before])
        self.assertEqual(self.reads, [(CONTROL / f'{DIGEST}.json', self.owner, 8192)])

    def test_a_renewal_predecessor_carries_its_root_forward(self):
        before = self.renewal_before()
        anchor = before['live_entry_admission']['root_holdout']
        self.assertIs(self.root(before), anchor)
        self.assertEqual([read[0] for read in self.reads], [CONTROL / f'{DIGEST}.json', CONTROL / f"{'b' * 64}.json"])

    def test_the_prior_admission_must_be_a_holdout_or_renewal(self):
        for prior in (None, [], 'FROZEN_HOLDOUT_MINIMUM_V1', {'kind': C.PROBE, 'receipt_sha256': 'c' * 64},
                      {'receipt_sha256': 'c' * 64}):
            with self.subTest(prior=prior):
                with self.assertRaisesRegex(ContractError, ADMISSION):
                    self.root({'package_sha256': DIGEST, 'live_entry_admission': prior})
        with self.assertRaisesRegex(ContractError, ADMISSION):
            self.root({'package_sha256': DIGEST})
        self.assertEqual((self.admitted, self.reads), ([], []))

    def test_the_recorded_admission_is_checked_before_any_receipt(self):
        def refuse(before):
            raise ContractError('live_entry_admission_record')
        with mock.patch.object(self.consumer, '_recorded_live_admission', refuse):
            with self.assertRaisesRegex(ContractError, '^live_entry_admission_record$'):
                self.root(self.holdout_before())
        self.assertEqual(self.reads, [])

    def test_the_receipt_bytes_must_match_the_recorded_pin(self):
        before = self.holdout_before()
        self.files[CONTROL / f'{DIGEST}.json'] += b' '
        with self.assertRaisesRegex(ContractError, '^live_renewal_predecessor_receipt_changed$'):
            self.root(before)
        self.holdout['package_sha256'] = 'b' * 64
        before = self.renewal_before()
        self.files[CONTROL / f"{'b' * 64}.json"] += b' '
        with self.assertRaisesRegex(ContractError, '^live_renewal_predecessor_receipt_changed$'):
            self.root(before)

    def test_the_receipt_must_name_the_package_and_the_recorded_kind(self):
        self.holdout['package_sha256'] = DIGEST
        for change in ({'package_sha256': 'c' * 64}, {'kind': C.RENEWAL}):
            with self.subTest(change=change):
                document = dict(self.holdout, **change)
                body = json.dumps(document, indent=1).encode()
                self.files[CONTROL / f'{DIGEST}.json'] = body
                before = {'package_sha256': DIGEST,
                          'live_entry_admission': {'kind': C.HOLDOUT, 'receipt_sha256': sha256(body)}}
                with self.assertRaisesRegex(ContractError, ADMISSION):
                    self.root(before)

    def test_a_holdout_receipt_needs_a_decision_without_self_declared_exposure(self):
        for decision, reason in (([], ADMISSION), ('x', ADMISSION), (1, ADMISSION),
                                 ({'exposure_sha256': ''}, '^live_holdout_first_exposure_needs_independent_evidence$'),
                                 ({'exposure_sha256': 'c' * 64},
                                  '^live_holdout_first_exposure_needs_independent_evidence$')):
            with self.subTest(decision=decision):
                self.holdout['decision'] = decision
                with self.assertRaisesRegex(ContractError, reason):
                    self.root(self.holdout_before())
        self.holdout.pop('decision')
        with self.assertRaisesRegex(ContractError, ADMISSION):
            self.root(self.holdout_before())

    def test_a_renewal_anchor_has_exactly_two_hex_pins(self):
        root_pin = self.receipt(self.holdout)
        for anchor in ({'package_sha256': 'b' * 64}, {'package_sha256': 'b' * 64, 'receipt_sha256': root_pin, 'x': 'c' * 64},
                       {'package_sha256': 'B' * 64, 'receipt_sha256': root_pin},
                       {'package_sha256': 'b' * 64, 'receipt_sha256': root_pin[:-1]},
                       {'package_sha256': 'b' * 64, 'receipt_sha256': 7}, 'b' * 64, ['b' * 64, root_pin]):
            with self.subTest(anchor=anchor):
                self.reads.clear()
                with self.assertRaisesRegex(ContractError, ADMISSION):
                    self.root(self.renewal_before(anchor))
                self.assertEqual(len(self.reads), 1)

    def test_the_renewal_receipt_must_carry_the_same_anchor(self):
        before = self.renewal_before()
        self.renewal['decision']['root_holdout'] = {'package_sha256': 'b' * 64, 'receipt_sha256': 'c' * 64}
        before['live_entry_admission']['receipt_sha256'] = self.receipt(self.renewal)
        with self.assertRaisesRegex(ContractError, ADMISSION):
            self.root(before)
        self.assertEqual(len(self.reads), 1)

    def test_the_root_receipt_must_be_a_holdout_of_the_anchor_package(self):
        for change in ({'kind': C.RENEWAL}, {'package_sha256': 'c' * 64}):
            with self.subTest(change=change):
                self.holdout = {'kind': 'FROZEN_HOLDOUT_MINIMUM_V1', 'package_sha256': 'b' * 64, 'decision': {'evaluation': 'x'}}
                body = json.dumps(dict(self.holdout, **change), indent=1).encode()
                self.files[CONTROL / f"{'b' * 64}.json"] = body
                anchor = {'package_sha256': 'b' * 64, 'receipt_sha256': sha256(body)}
                self.renewal['decision']['root_holdout'] = anchor
                pin = self.receipt(self.renewal)
                before = {'package_sha256': DIGEST,
                          'live_entry_admission': {'kind': C.RENEWAL, 'receipt_sha256': pin, 'root_holdout': anchor}}
                with self.assertRaisesRegex(ContractError, ADMISSION):
                    self.root(before)

    def test_a_root_with_self_declared_exposure_is_refused(self):
        self.holdout['decision'] = {'exposure_sha256': 'c' * 64}
        with self.assertRaisesRegex(ContractError, '^live_holdout_first_exposure_needs_independent_evidence$'):
            self.root(self.renewal_before())

    def test_a_missing_receipt_is_not_hidden(self):
        before = self.holdout_before()
        del self.files[CONTROL / f'{DIGEST}.json']
        with self.assertRaises(FileNotFoundError):
            self.root(before)


if __name__ == '__main__':
    unittest.main()
