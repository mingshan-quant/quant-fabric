"""Freqtrade consumer renewal publication: the reviewed predecessor, the receipt directory checks, the captured
trainer originals and the single protected receipt write.  The renewal inputs, receipt builder, originals custody,
protected reader and atomic writer are stand-ins over a temporary directory; no account, venue, order, credential or
real control file is touched."""
from datetime import datetime, timezone
import copy
import json
import os
from pathlib import Path
import tempfile
from unittest import mock
import unittest

from executor import freqtrade_consumer as C
from executor import native_prepare_profile, native_renewal_custody, native_test_rotation
from producer.contract_v1 import ContractError, sha256

DIGEST = 'a' * 64
ORIGINAL = 'b' * 64
NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
PREDECESSOR = ('c' * 64, 'run-0', 'd' * 64)


class PublishRenewal(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        # Resolved, so a temporary folder that itself sits under a link does not trip the link refusal.
        self.home = Path(folder.name).resolve()
        self.consumer = object.__new__(C.Consumer)
        self.consumer.directory = self.home / 'consumer'
        self.consumer.directory.mkdir()
        self.consumer.db = self.consumer.directory / 'consumer.sqlite3'
        self.consumer.db.write_bytes(b'')
        self.owner = os.stat(self.consumer.db).st_uid
        self.root = self.consumer.directory / 'live_entry_receipts'
        self.root.mkdir()
        os.chmod(self.root, 0o750)
        self.target = self.root / (DIGEST + '.json')
        self.decision = {'previous_digest': PREDECESSOR[0], 'previous_run_id': PREDECESSOR[1],
                         'previous_record_sha256': PREDECESSOR[2]}
        self.originals = {'BTC': {'export': 1}, 'ETH': {'export': 2}}
        self.raw = json.dumps({'original_sha256': ORIGINAL, 'kind': 'renewal'}).encode()
        self.saved = None
        self.log = []
        for target, name, value in ((self.consumer, '_live_renewal_inputs', self.inputs),
                                    (self.consumer, '_live_renewal_receipt', self.receipt),
                                    (native_prepare_profile, 'protected', self.protected),
                                    (native_test_rotation, 'atomic', self.atomic),
                                    (native_renewal_custody, 'retain_trainer_originals', self.retain)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def inputs(self, digest, native_profile, now):
        self.log.append(('inputs', digest, native_profile, now))
        return 'record', 'files', self.decision, self.originals

    def receipt(self, *args):
        self.log.append(('receipt',) + copy.deepcopy(args))
        return self.raw

    def protected(self, path, *, owner, maximum):
        self.log.append(('read', Path(path), owner, maximum))
        if self.saved is None:
            raise FileNotFoundError(path)
        return self.saved

    def atomic(self, path, raw):
        self.log.append(('write', Path(path), raw))
        self.saved = raw

    def retain(self, directory, owner, captures, *, expected_sha256=None):
        # Recorded as a copy, so a later change to the caller's captures cannot also change what was retained.
        self.log.append(('retain', directory, owner, copy.deepcopy(captures), expected_sha256))

    def publish(self, expected=ORIGINAL, predecessor=PREDECESSOR, captures=None):
        return self.consumer.publish_live_renewal(DIGEST, 'native-profile', now=NOW, expected_original_sha256=expected,
                                                  expected_predecessor=predecessor, captures=captures)

    def names(self):
        return [entry[0] for entry in self.log]

    def refused(self, reason, **kwargs):
        with self.assertRaisesRegex(ContractError, '^' + reason + '$') as caught:
            self.publish(**kwargs)
        return caught.exception

    def captures(self):
        return {pair: (json.dumps(export).encode(), 'meta-' + pair) for pair, export in self.originals.items()}

    def test_a_reviewed_renewal_is_written_once_and_read_back(self):
        self.assertEqual(self.publish(), sha256(self.raw))
        self.assertEqual(self.log, [
            ('inputs', DIGEST, 'native-profile', NOW),
            ('receipt', DIGEST, 'record', 'files', {'previous_digest': PREDECESSOR[0], 'previous_run_id': PREDECESSOR[1],
                                                    'previous_record_sha256': PREDECESSOR[2]},
             {'BTC': {'export': 1}, 'ETH': {'export': 2}}, NOW),
            ('read', self.target, self.owner, 8192), ('write', self.target, self.raw),
            ('read', self.target, self.owner, 8192)])

    def test_an_identical_saved_receipt_is_not_written_again(self):
        self.saved = self.raw
        self.assertEqual(self.publish(), sha256(self.raw))
        self.assertNotIn('write', self.names())

    def test_a_different_saved_receipt_conflicts(self):
        self.saved = b'{"other": 1}'
        self.refused('live_renewal_protected_receipt_conflict')
        self.assertNotIn('write', self.names())

    def test_a_write_that_reads_back_differently_conflicts(self):
        def write(path, raw):
            self.log.append(('write', Path(path), raw))
            self.saved = raw + b' '
        with mock.patch.object(native_test_rotation, 'atomic', write):
            self.refused('live_renewal_protected_receipt_conflict')

    def test_the_expected_original_must_be_a_lowercase_digest(self):
        class Text(str):
            pass
        for expected in ('B' * 64, 'b' * 63, 'b' * 64 + '\n', None, b'b' * 64, 'g' * 64, Text(ORIGINAL)):
            with self.subTest(expected=expected):
                self.refused('live_renewal_expected_original', expected=expected)
        self.assertEqual(self.log, [])

    def test_the_receipt_must_name_the_expected_original(self):
        self.refused('live_renewal_expected_original', expected='e' * 64)
        self.assertNotIn('read', self.names())

    def test_a_receipt_without_its_original_is_not_accepted(self):
        self.raw = json.dumps({'kind': 'renewal'}).encode()
        with self.assertRaises(KeyError):
            self.publish()
        self.assertNotIn('write', self.names())

    def test_the_receipt_must_be_strict_json_to_check_its_original(self):
        self.raw = b'{"original_sha256": "' + ORIGINAL.encode() + b'", "original_sha256": "x"}'
        with self.assertRaisesRegex(ContractError, '^duplicate_key$'):
            self.publish()

    def test_the_predecessor_must_not_have_changed(self):
        for index in range(3):
            with self.subTest(index=index):
                predecessor = list(PREDECESSOR)
                predecessor[index] = 'changed'
                self.log.clear()
                self.refused('live_renewal_publisher_predecessor_changed', predecessor=tuple(predecessor))
                self.assertEqual(self.names(), ['inputs'])
        self.refused('live_renewal_publisher_predecessor_changed', predecessor=list(PREDECESSOR))

    def test_a_missing_receipt_directory_is_refused(self):
        os.rmdir(self.root)
        error = self.refused('live_entry_receipt_directory')
        self.assertIsInstance(error.__cause__, FileNotFoundError)
        self.assertNotIn('receipt', self.names())

    def test_the_directory_must_belong_to_this_process(self):
        with mock.patch.object(C.os, 'geteuid', lambda: self.owner + 1):
            self.refused('live_entry_receipt_directory')
        real = Path.lstat

        def other_owner(path):
            result = real(path)
            if path == self.root:
                values = list(result)
                values[4] = self.owner + 1
                return os.stat_result(values)
            return result
        with mock.patch.object(Path, 'lstat', other_owner):
            self.refused('live_entry_receipt_directory')
        real_stat = Path.stat

        def database_owner(path, *args, **kwargs):
            result = real_stat(path, *args, **kwargs)
            if path == self.consumer.db:
                values = list(result)
                values[4] = self.owner + 1
                return os.stat_result(values)
            return result
        with mock.patch.object(Path, 'stat', database_owner):
            self.refused('live_entry_receipt_directory')

    def test_the_directory_must_not_be_group_or_world_writable(self):
        for mode in (0o770, 0o757, 0o777, 0o720, 0o702):
            with self.subTest(mode=oct(mode)):
                os.chmod(self.root, mode)
                self.refused('live_entry_receipt_directory')
        for mode in (0o700, 0o755, 0o750):
            with self.subTest(mode=oct(mode)):
                os.chmod(self.root, mode)
                self.saved = None
                self.assertEqual(self.publish(), sha256(self.raw))

    def test_the_directory_must_be_a_real_directory(self):
        os.rmdir(self.root)
        self.root.write_bytes(b'')
        self.refused('live_entry_receipt_directory')
        self.root.unlink()
        elsewhere = self.home / 'elsewhere'
        elsewhere.mkdir(mode=0o750)
        self.root.symlink_to(elsewhere)
        self.refused('live_entry_receipt_directory')
        self.assertNotIn('write', self.names())

    def test_the_directory_must_not_be_reached_through_a_link(self):
        real = self.home / 'real'
        self.consumer.directory.rename(real)
        self.consumer.directory.symlink_to(real)
        self.refused('live_entry_receipt_directory')

    def test_captured_originals_are_retained_before_the_receipt(self):
        captures = self.captures()
        self.assertEqual(self.publish(captures=captures), sha256(self.raw))
        self.assertEqual(self.names(), ['inputs', 'retain', 'receipt', 'read', 'write', 'read'])
        self.assertEqual(self.log[1], ('retain', self.consumer.directory, self.owner, self.captures(), ORIGINAL))
        self.assertEqual(captures, self.captures())

    def test_captures_skip_the_receipt_original_check(self):
        self.raw = json.dumps({'original_sha256': 'e' * 64}).encode()
        self.assertEqual(self.publish(captures=self.captures()), sha256(self.raw))

    def test_captures_may_hold_more_pairs(self):
        captures = dict(self.captures(), SOL=(b'{"export": 3}', 'meta-SOL'))
        self.publish(captures=captures)
        self.assertIn('retain', self.names())

    def test_every_export_must_be_captured_unchanged(self):
        missing = self.captures()
        del missing['ETH']
        changed = self.captures()
        changed['BTC'] = (b'{"export": 9}', 'meta-BTC')
        for name, captures in (('missing', missing), ('changed', changed)):
            with self.subTest(name=name):
                self.log.clear()
                self.refused('live_renewal_export_original_changed', captures=captures)
                self.assertEqual(self.names(), ['inputs'])

    def test_an_empty_capture_set_still_checks_the_exports(self):
        self.refused('live_renewal_export_original_changed', captures={})
        self.originals.clear()
        self.raw = json.dumps({'original_sha256': 'e' * 64}).encode()
        self.assertEqual(self.publish(captures={}), sha256(self.raw))
        self.assertIn('retain', self.names())

    def test_custody_and_receipt_refusals_are_not_hidden(self):
        def refuse(*args, **kwargs):
            raise ContractError('stand_in_refusal')
        for target, name in ((native_renewal_custody, 'retain_trainer_originals'),
                             (self.consumer, '_live_renewal_receipt'), (self.consumer, '_live_renewal_inputs')):
            with self.subTest(name=name), mock.patch.object(target, name, refuse):
                self.log.clear()
                with self.assertRaisesRegex(ContractError, '^stand_in_refusal$'):
                    self.publish(captures=self.captures())
                self.assertNotIn('write', self.names())


if __name__ == '__main__':
    unittest.main()
