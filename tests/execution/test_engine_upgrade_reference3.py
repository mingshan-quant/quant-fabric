"""Account root engine upgrade reference 3: how the forward history reference for the F70 successor is tied to its
pinned bytes, the stopped F70 certificate, the original reference 2 and the new target record.  The Root source
module, the stop certificate check, the reference 2 rebuild, the target check and the wallet check are stand-ins over a
temporary folder; no account, venue, order, process, credential or real control file is touched."""
import copy
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import tempfile
import unittest

from executor import account_native_root as R

BASE = Path('/srv/qf-native/base')


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def post_bytes(value):
    # Stored control documents end with one line feed, as the Root source module writes them.
    return canonical(value) + b'\n'


def row(n):
    # The run id order is the reverse of the digest order, so only a sort by digest gives the expected rows.
    return {'digest': format(n, 'x') * 64, 'run_id': 'dry-' + format(15 - n, 'x') * 32, 'status': 'STOPPED'}


class Reference3(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.control = Path(folder.name) / 'control'
        self.control.mkdir()
        self.log = []
        self.p = SimpleNamespace(CONTROL=self.control, BASE=BASE, SCOPE='["TEST","binance","old-scope"]',
                                 root_tree=lambda path: self.log.append(('tree', path)), protected=self.protected,
                                 sha=lambda raw: hashlib.sha256(raw).hexdigest(), parse=json.loads,
                                 post_bytes=post_bytes)
        self.consumer = SimpleNamespace(directory=BASE, db=BASE / 'consumer.sqlite3')
        self.old = {'old': 'F70 record'}
        self.base = {'schema_version': 2, 'rows': [row(n) for n in (1, 2, 3, 4, 6, 7, 8, 9, 10, 11)],
                     'root_summary': 'old summary', 'target_record': {'run_id': 'dry-old'},
                     'target_prepared_at': '2026-10-27T00:00:00Z', 'databases': {'dry-1/trades.dryrun.sqlite': 'pin-1'},
                     'pid_births': {'100': 1}, 'inactive': {'kept': True}, 'scope': 'kept'}
        self.stop = {'row': row(5), 'databases': {'trades.dryrun.sqlite': 'pin-f70-t',
                                                  'entry_attempts.sqlite3': 'pin-f70-e'}, 'kind': 'stop'}
        self.record = {'freqtrade_version_required': '2026.10', 'run_id': 'dry-new'}
        self.ref = self.reference()
        self.files = {}
        self.write()
        for name, value in (('_isolated_source', lambda: self.p), ('_engine_upgrade_stop', self.check_stop),
                            ('_isolated_reference', self.rebuild), ('_isolated_target', self.target),
                            ('_engine_upgrade_wallet', self.wallet)):
            patcher = mock.patch.object(R, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(R.os, 'geteuid', lambda: 0)
        patcher.start()
        self.addCleanup(patcher.stop)

    def reference(self):
        databases = dict(self.base['databases'])
        databases.update({R._F70_RUN + '/' + name: item for name, item in self.stop['databases'].items()})
        births = dict(self.base['pid_births'])
        births.update(R._F70_BIRTHS)
        ref = copy.deepcopy(self.base)
        ref.update(schema_version=3, rows=sorted(self.base['rows'] + [self.stop['row']], key=lambda x: x['digest']),
                   root_summary='new summary', target_record=copy.deepcopy(self.record),
                   target_prepared_at='2026-11-02T04:00:00Z', databases=databases, pid_births=births,
                   engine_upgrade={'reference2': dict(R._F70_REF2_PIN), 'stop': copy.deepcopy(self.stop)})
        return ref

    def write(self, ref=None, pin=None, stopraw=None, original=None):
        raw = canonical(self.ref if ref is None else ref)
        self.files = {
            R._F70_REF3_NAME: raw,
            R._F70_REF3_NAME + '.sha256': (hashlib.sha256(raw).hexdigest() + '\n').encode() if pin is None else pin,
            R._F70_STOP_NAME: post_bytes(self.stop) if stopraw is None else stopraw,
            R._ISOLATED_NAME: canonical(self.base) if original is None else original}
        for name in (R._F70_REF3_NAME, R._F70_REF3_NAME + '.sha256'):
            (self.control / name).write_bytes(b'')

    def protected(self, path, limit, private=False, pin=None):
        self.log.append(('read', Path(path).name, limit, private, pin))
        return self.files[Path(path).name]

    def check_stop(self, consumer, stop):
        self.log.append(('stop', consumer, stop))
        return self.old

    def rebuild(self, consumer, old):
        self.log.append(('rebuild', consumer, old))
        return copy.deepcopy(self.base)

    def target(self, record, scope):
        self.log.append(('target', record, scope))

    def wallet(self, consumer, record, stop):
        self.log.append(('wallet', consumer, record, stop))

    def call(self, record=None):
        return R._engine_upgrade_reference(self.consumer, self.record if record is None else record)

    def refused(self, code, record=None):
        with self.assertRaises(R.ContractError) as caught:
            self.call(record)
        self.assertEqual(str(caught.exception), code)

    def with_ref(self, code, change):
        ref = copy.deepcopy(self.ref)
        change(ref)
        self.write(ref)
        self.refused(code)

    def names(self):
        return [entry[0] for entry in self.log]

    def test_complete_reference_is_returned_after_every_check_in_order(self):
        ref = self.call()
        self.assertEqual(ref, self.ref)
        self.assertEqual(self.log[0], ('tree', self.control))
        self.assertEqual(self.log[1], ('read', R._F70_REF3_NAME + '.sha256', 65, True, None))
        self.assertEqual(self.log[2], ('read', R._F70_REF3_NAME, 200000, True, None))
        self.assertEqual(self.log[3], ('read', R._F70_STOP_NAME, 200000, True, None))
        self.assertEqual(self.log[4], ('stop', self.consumer, self.stop))
        self.assertEqual(self.log[5], ('read', R._ISOLATED_NAME, 200000, True, R._F70_REF2_PIN))
        self.assertEqual(self.log[6], ('rebuild', self.consumer, self.old))
        self.assertIs(self.log[6][2], self.old)
        self.assertEqual(self.log[7:], [('target', self.record, self.p.SCOPE),
                                        ('wallet', self.consumer, self.record, self.stop)])

    def test_reference_and_its_pin_file_must_both_exist(self):
        for name in (R._F70_REF3_NAME, R._F70_REF3_NAME + '.sha256'):
            with self.subTest(name=name):
                (self.control / name).unlink()
                self.refused('ft10_forward_history_reference_required')
                self.assertEqual(self.log, [])
                (self.control / name).write_bytes(b'')

    def test_a_dangling_link_counts_as_present(self):
        name = R._F70_REF3_NAME + '.sha256'
        (self.control / name).unlink()
        (self.control / name).symlink_to(self.control / 'nowhere')
        self.assertEqual(self.call(), self.ref)

    def test_consumer_must_be_the_fixed_root_consumer(self):
        for consumer in (SimpleNamespace(directory=Path('/srv/other'), db=BASE / 'consumer.sqlite3'),
                         SimpleNamespace(directory=BASE, db=BASE / 'other.sqlite3'),
                         SimpleNamespace(directory=BASE, db=Path('/srv/other/consumer.sqlite3'))):
            with self.subTest(consumer=consumer):
                self.consumer = consumer
                self.refused('isolated_fixed_Root_consumer')
        self.consumer = SimpleNamespace(directory=str(BASE), db=str(BASE / 'consumer.sqlite3'))
        self.assertEqual(self.call(), self.ref)

    def test_consumer_must_run_as_root(self):
        with mock.patch.object(R.os, 'geteuid', lambda: 1000):
            self.refused('isolated_fixed_Root_consumer')
        self.assertEqual(self.log, [])

    def test_pin_file_must_be_one_lowercase_digest_line(self):
        digest = hashlib.sha256(canonical(self.ref)).hexdigest().encode()
        for pin in (digest, digest.upper() + b'\n', digest + b'\n\n', b' ' + digest + b'\n', digest[:-1] + b'\n'):
            with self.subTest(pin=pin):
                self.write(pin=pin)
                self.refused('isolated_reference_pin')

    def test_reference_bytes_must_match_the_pin(self):
        self.write(pin=(hashlib.sha256(b'other').hexdigest() + '\n').encode())
        self.refused('isolated_reference_bytes')
        self.assertNotIn('stop', self.names())

    def test_stop_certificate_must_be_stored_canonically(self):
        self.write(stopraw=json.dumps(self.stop).encode())
        self.refused('engine_upgrade_stop_canonical')
        self.assertNotIn('rebuild', self.names())

    def test_stop_certificate_must_end_with_exactly_one_line_feed(self):
        for name, raw in {'none': canonical(self.stop), 'two': post_bytes(self.stop) + b'\n',
                          'carriage return': canonical(self.stop) + b'\r\n'}.items():
            with self.subTest(name):
                self.write(stopraw=raw)
                self.refused('engine_upgrade_stop_canonical')
                self.assertNotIn('rebuild', self.names())

    def test_stop_certificate_is_checked_before_its_bytes(self):
        def refuse(consumer, stop):
            raise R.ContractError('stand_in_stop_refusal')
        self.write(stopraw=json.dumps(self.stop).encode())
        with mock.patch.object(R, '_engine_upgrade_stop', refuse):
            self.refused('stand_in_stop_refusal')

    def test_original_reference_two_must_rebuild_exactly(self):
        self.write(original=canonical(dict(self.base, scope='changed')))
        self.refused('engine_upgrade_original_ref2_required')
        self.base['schema_version'] = 3
        self.write(original=canonical(self.base))
        self.refused('engine_upgrade_original_ref2_required')

    def test_reference_three_contract(self):
        self.with_ref('engine_upgrade_reference3_contract', lambda ref: ref.update(schema_version=4))
        self.with_ref('engine_upgrade_reference3_contract', lambda ref: ref.update(extra=1))
        self.with_ref('engine_upgrade_reference3_contract', lambda ref: ref.pop('inactive'))
        self.with_ref('engine_upgrade_reference3_contract', lambda ref: ref.pop('engine_upgrade'))
        self.with_ref('engine_upgrade_reference3_contract',
                      lambda ref: ref['engine_upgrade'].update(reference2={'bytes': 1, 'sha256': 'a' * 64}))
        self.with_ref('engine_upgrade_reference3_contract',
                      lambda ref: ref['engine_upgrade'].update(stop=dict(self.stop, kind='other')))
        self.with_ref('engine_upgrade_reference3_contract', lambda ref: ref['engine_upgrade'].update(extra=1))
        self.with_ref('engine_upgrade_reference3_contract', lambda ref: ref.update(target_record={'run_id': 'x'}))

    def test_reference_three_must_be_an_object(self):
        self.write(ref=[1, 2])
        with self.assertRaises((R.ContractError, AttributeError)):
            self.call()
        self.write(ref='text')
        with self.assertRaises((R.ContractError, AttributeError)):
            self.call()

    def test_target_must_be_the_record_on_the_new_engine(self):
        record = dict(self.record, freqtrade_version_required='2026.9')
        self.ref['target_record'] = copy.deepcopy(record)
        self.write()
        self.refused('engine_upgrade_reference3_contract', record)
        record = {'run_id': 'dry-new'}
        self.ref['target_record'] = copy.deepcopy(record)
        self.write()
        self.refused('engine_upgrade_reference3_contract', record)

    def test_history_outside_the_changed_fields_must_be_kept(self):
        for key, value in (('inactive', {'kept': False}), ('scope', 'other')):
            with self.subTest(key=key):
                self.with_ref('engine_upgrade_original_history_changed', lambda ref: ref.update({key: value}))

    def test_changed_fields_may_differ_from_reference_two(self):
        self.assertEqual(self.ref['root_summary'], 'new summary')
        self.assertNotEqual(self.ref['target_prepared_at'], self.base['target_prepared_at'])
        self.assertEqual(self.call()['root_summary'], 'new summary')

    def test_rows_are_the_old_ten_and_the_f70_row_sorted_by_digest(self):
        self.with_ref('engine_upgrade_old_ten_and_F70_required', lambda ref: ref.update(rows=ref['rows'][::-1]))
        self.with_ref('engine_upgrade_old_ten_and_F70_required', lambda ref: ref.update(rows=ref['rows'][:-1]))
        self.with_ref('engine_upgrade_old_ten_and_F70_required',
                      lambda ref: ref.update(rows=[r for r in ref['rows'] if r != self.stop['row']]))
        self.with_ref('engine_upgrade_old_ten_and_F70_required', lambda ref: ref['rows'][0].update(status='RUNNING'))

    def test_rows_follow_digest_order_not_run_id_order(self):
        rows = self.call()['rows']
        self.assertEqual([r['digest'][0] for r in rows], list('123456789ab'))
        self.assertNotEqual(rows, sorted(rows, key=lambda r: r['run_id']))

    def test_exactly_eleven_rows_are_required(self):
        self.base['rows'] = self.base['rows'][:9]
        self.ref = self.reference()
        self.write()
        self.refused('engine_upgrade_old_ten_and_F70_required')

    def test_database_and_birth_pins_are_reference_two_plus_f70(self):
        self.with_ref('engine_upgrade_complete_history_pins',
                      lambda ref: ref['databases'].pop(R._F70_RUN + '/entry_attempts.sqlite3'))
        self.with_ref('engine_upgrade_complete_history_pins',
                      lambda ref: ref['databases'].pop('dry-1/trades.dryrun.sqlite'))
        self.with_ref('engine_upgrade_complete_history_pins',
                      lambda ref: ref['databases'].update({'trades.dryrun.sqlite': 'pin-f70-t'}))
        self.with_ref('engine_upgrade_complete_history_pins', lambda ref: ref['pid_births'].pop('100'))
        self.with_ref('engine_upgrade_complete_history_pins',
                      lambda ref: ref['pid_births'].pop(next(iter(R._F70_BIRTHS))))
        self.with_ref('engine_upgrade_complete_history_pins', lambda ref: ref['pid_births'].update({'7': 8}))
        self.with_ref('engine_upgrade_complete_history_pins',
                      lambda ref: ref['databases'].update({R._F70_RUN + '/trades.dryrun.sqlite': 'pin-other'}))
        self.with_ref('engine_upgrade_complete_history_pins',
                      lambda ref: ref['databases'].update({'dry-1/trades.dryrun.sqlite': 'pin-other'}))
        self.with_ref('engine_upgrade_complete_history_pins', lambda ref: ref['pid_births'].update({'100': 2}))
        self.with_ref('engine_upgrade_complete_history_pins',
                      lambda ref: ref['pid_births'].update({next(iter(R._F70_BIRTHS)): 1}))
        self.assertNotIn('target', self.names())

    def test_target_and_wallet_checks_can_refuse(self):
        def refuse(*args):
            raise R.ContractError('stand_in_refusal')
        for name in ('_isolated_target', '_engine_upgrade_wallet'):
            with self.subTest(name=name), mock.patch.object(R, name, refuse):
                self.refused('stand_in_refusal')


if __name__ == '__main__':
    unittest.main()
