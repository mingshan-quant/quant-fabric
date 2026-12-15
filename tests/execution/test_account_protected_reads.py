"""Protected control files are read once, from one owned regular file.

read_fixed_bytes takes an absolute path under a real parent, never
follows a final link, and reads only a regular file of the given owner
with no group or other write bit, one link and at most the limit in
bytes. A file replaced between open and fstat is read again from
scratch once; missing on that second look is a protected-file refusal.
read_fixed parses the bytes as JSON without duplicate keys or non-finite
numbers. The live target order and the signal context strip read the
position plan without changing the body they were given. Temporary
files only; no exchange, key or order.
"""
import copy
import errno
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
import executor.account_native_client as client
from executor.account_native_client import read_fixed, read_fixed_bytes
from executor.daily_probe_ctl import Blocked

UID = os.getuid()


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        self.path = self.write('control.json', b'{"a":1}')

    def write(self, name, data, mode=0o644):
        path = self.dir / name
        path.write_bytes(data)
        path.chmod(mode)
        return path

    def refused(self, why, path, owner=UID, limit=100):
        with self.assertRaisesRegex(Blocked, '^' + why + '$'):
            read_fixed_bytes(path, owner, limit)


class ReadFixedBytes(Files):
    def test_owned_regular_file_is_read_whole(self):
        self.assertEqual(read_fixed_bytes(self.path, UID, 100), b'{"a":1}')
        self.assertEqual(read_fixed_bytes(str(self.path), UID, 7), b'{"a":1}')
        for mode in (0o400, 0o600, 0o644, 0o444, 0o755):
            with self.subTest(oct(mode)):
                self.path.chmod(mode)
                self.assertEqual(read_fixed_bytes(self.path, UID, 100), b'{"a":1}')

    def test_default_limit_is_the_message_bound(self):
        big = self.write('big.json', b'x' * client.MAX_MESSAGE_BYTES)
        self.assertEqual(len(read_fixed_bytes(big, UID)), client.MAX_MESSAGE_BYTES)
        self.write('big.json', b'x' * (client.MAX_MESSAGE_BYTES + 1))
        self.refused('account_protected_file', big, limit=client.MAX_MESSAGE_BYTES)
        with self.assertRaisesRegex(Blocked, '^account_protected_file$'):
            read_fixed_bytes(big, UID)

    def test_file_over_the_limit_is_refused(self):
        self.refused('account_protected_file', self.path, limit=6)

    def test_group_or_other_write_is_refused(self):
        for mode in (0o664, 0o646, 0o666, 0o622):
            with self.subTest(oct(mode)):
                self.path.chmod(mode)
                self.refused('account_protected_file', self.path)

    def test_other_owner_is_refused(self):
        self.refused('account_protected_file', self.path, owner=UID + 1)

    def test_path_must_be_absolute_under_a_real_parent(self):
        real = self.dir / 'real'
        real.mkdir()
        (real / 'control.json').write_bytes(b'{}')
        link = self.dir / 'linked'
        link.symlink_to(real)
        cases = dict(relative=Path('control.json'), linked_parent=link / 'control.json',
                     dotted_parent=self.dir / 'real' / '..' / 'real' / 'control.json')
        for name, path in cases.items():
            with self.subTest(name):
                self.refused('account_physical_parent', path)

    def test_final_link_is_not_followed(self):
        link = self.dir / 'link.json'
        link.symlink_to(self.path)
        with self.assertRaises(OSError) as caught:
            read_fixed_bytes(link, UID, 100)
        self.assertEqual(caught.exception.errno, errno.ELOOP)

    def test_other_file_kinds_are_refused(self):
        fifo = self.dir / 'fifo.json'
        os.mkfifo(fifo, 0o600)
        self.refused('account_protected_file', fifo)
        folder = self.dir / 'folder.json'
        folder.mkdir(mode=0o700)
        self.refused('account_protected_file', folder)

    def test_second_link_is_refused(self):
        os.link(self.path, self.dir / 'second.json')
        self.refused('account_protected_file', self.path)

    def test_missing_file_is_missing(self):
        with self.assertRaises(FileNotFoundError):
            read_fixed_bytes(self.dir / 'missing.json', UID, 100)

    def fstat_once(self, **change):
        real = os.fstat
        calls = []

        def fake(fd):
            st = real(fd)
            calls.append(fd)
            if len(calls) == 1:
                values = list(st)
                values[stat.ST_NLINK] = change.get('nlink', 0)
                return os.stat_result(values)
            return st
        return patch.object(client.os, 'fstat', side_effect=fake), calls

    def test_replaced_file_is_read_again_from_scratch(self):
        replaced, calls = self.fstat_once()
        with replaced:
            self.assertEqual(read_fixed_bytes(self.path, UID, 100), b'{"a":1}')
        self.assertEqual(len(calls), 2)

    def test_detached_twice_is_refused(self):
        real = os.fstat

        def detached(fd):
            values = list(real(fd))
            values[stat.ST_NLINK] = 0
            return os.stat_result(values)
        with patch.object(client.os, 'fstat', side_effect=detached) as fstat:
            self.refused('account_protected_file', self.path)
        self.assertEqual(fstat.call_count, 2)

    def test_missing_on_the_second_look_is_refused(self):
        real = os.fstat

        def detach_and_remove(fd):
            values = list(real(fd))
            values[stat.ST_NLINK] = 0
            self.path.unlink()
            return os.stat_result(values)
        with patch.object(client.os, 'fstat', side_effect=detach_and_remove):
            self.refused('account_protected_file', self.path)

    def test_descriptors_are_closed(self):
        before = len(os.listdir('/proc/self/fd'))
        for _ in range(3):
            read_fixed_bytes(self.path, UID, 100)
            with self.assertRaises(Blocked):
                read_fixed_bytes(self.path, UID, 3)
        replaced, _ = self.fstat_once()
        with replaced:
            read_fixed_bytes(self.path, UID, 100)
        self.assertEqual(len(os.listdir('/proc/self/fd')), before)

    def test_short_read_is_refused(self):
        with patch.object(client.os, 'read', side_effect=lambda fd, n: b'{"a"'):
            self.refused('account_file_bound', self.path)

    def test_read_asks_for_one_byte_over_the_limit(self):
        real = os.read
        asked = []

        def spy(fd, n):
            asked.append(n)
            return real(fd, n)
        with patch.object(client.os, 'read', side_effect=spy):
            read_fixed_bytes(self.path, UID, 50)
        self.assertEqual(asked, [51])


class ReadFixed(Files):
    def read(self, data):
        self.write('control.json', data)
        return read_fixed(self.path, UID, 200)

    def test_json_document_is_parsed(self):
        self.assertEqual(self.read(b'{"a":{"b":[1,2.5,"x",null,true]}}'), dict(a=dict(b=[1, 2.5, 'x', None, True])))

    def test_duplicate_keys_are_refused_at_any_depth(self):
        for data in (b'{"a":1,"a":2}', b'{"a":{"b":1,"b":1}}', b'[{"x":1,"x":1}]'):
            with self.subTest(data):
                with self.assertRaisesRegex(Blocked, '^account_duplicate_key$'):
                    self.read(data)

    def test_non_finite_numbers_are_refused(self):
        for data in (b'{"a":NaN}', b'{"a":Infinity}', b'[-Infinity]'):
            with self.subTest(data):
                with self.assertRaisesRegex(Blocked, '^account_nonfinite$'):
                    self.read(data)

    def test_protected_file_rules_apply(self):
        self.path.chmod(0o666)
        with self.assertRaisesRegex(Blocked, '^account_protected_file$'):
            read_fixed(self.path, UID, 200)


class PositionPlan(unittest.TestCase):
    def test_live_target_order_is_read_from_the_position_plan(self):
        target = dict(amount='0.2')
        self.assertIs(client._live_target_order(dict(position_plan=dict(live_target_order=target))), target)
        for body in (dict(), dict(position_plan=None), dict(position_plan=[('live_target_order', 1)]),
                     dict(position_plan=dict(other=1)), dict(live_target_order=target)):
            with self.subTest(body):
                self.assertIsNone(client._live_target_order(body))
        for value in (None, [], 'x'):
            with self.subTest(value):
                with self.assertRaisesRegex(Blocked, '^account_live_target_order_invalid$'):
                    client._live_target_order(dict(position_plan=dict(live_target_order=value)))

    def test_signal_context_is_stripped_from_a_copy(self):
        inputs = dict(ETH=dict(close='1', signal_context_json='{}', signal_context_sha256='a' * 64,
                               signal_context_status='OK'),
                      BNB=dict(close='2'))
        body = dict(pair='ETH', position_plan=dict(margin='4', signal_inputs=inputs))
        original = copy.deepcopy(body)
        stripped = client._without_signal_context(body)
        self.assertEqual(stripped, dict(pair='ETH', position_plan=dict(margin='4', signal_inputs=dict(
            ETH=dict(close='1'), BNB=dict(close='2')))))
        self.assertEqual(body, original)

    def test_bodies_without_signal_inputs_are_copied_as_they_are(self):
        for body in (dict(pair='ETH'), dict(position_plan=None), dict(position_plan=dict(margin='4')),
                     dict(position_plan=dict(signal_inputs=None)), dict(position_plan=dict(signal_inputs=[1]))):
            with self.subTest(body):
                original = copy.deepcopy(body)
                stripped = client._without_signal_context(body)
                self.assertEqual(stripped, original)
                self.assertIsNot(stripped, body)
                self.assertEqual(body, original)


if __name__ == '__main__':
    unittest.main()
