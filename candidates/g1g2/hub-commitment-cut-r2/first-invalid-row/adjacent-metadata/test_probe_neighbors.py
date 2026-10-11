"""Temporary-file fixtures only; never open the configured production ledger."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('probe_neighbors', HERE / 'probe_neighbors.py')
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)
helper = probe.load_helper()


def row(seq):
    return json.dumps(dict(_v8_commit_seq=seq, _v8_projection_ordinal=0,
        _v8_commit_sha256='a'*64, _v8_payload_sha256='b'*64,
        _v8_command_id='PRIVATE_COMMAND', _v8_writer_epoch='PRIVATE_EPOCH',
        task_id='PRIVATE_TASK', body='PRIVATE_BODY', path='/SECRET/PATH')).encode() + b'\n'


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.ledger = self.root / 'fixture.jsonl'
        self.lock = self.root / 'fixture.lock'
        self.lock.write_bytes(b'')
        self.bad = b'{not_json}\n'
        self.prepare(row(7), row(11))

    def prepare(self, previous, following):
        self.ledger.write_bytes(previous + self.bad + following)
        st = self.ledger.stat()
        self.reference = dict(dev=st.st_dev, ino=st.st_ino, original_physical_line=2,
            offset=len(previous), length=len(self.bad), sha256=probe.sha(self.bad))

    def inspect(self):
        return probe.inspect(self.ledger, self.lock, HERE / 'probe_neighbors.py', helper,
                             self.reference, noatime=False)

    def test_exact_binding_and_nonsecret_projection(self):
        value = self.inspect()
        self.assertEqual(value['status'], 'BOUNDED_NEIGHBOR_METADATA_ONLY')
        self.assertTrue(value['file_stable'])
        self.assertTrue(value['source_stable'])
        self.assertEqual(value['previous']['outbox_locator'], {'commit_seq': 7, 'ordinal': 0})
        self.assertEqual(value['following']['outbox_locator'], {'commit_seq': 11, 'ordinal': 0})
        self.assertEqual(value['bad_record_outbox_binding'], 'UNKNOWN')
        self.assertFalse(value['whole_ledger_qualified'])
        self.assertFalse(value['prefix_recounted'])
        encoded = helper.encoded(value)
        self.assertLess(len(encoded), 16384)
        for secret in (b'PRIVATE', b'SECRET', b'not_json', b'_v8_', b'task_id'):
            self.assertNotIn(secret, encoded)

    def test_hash_and_file_object_mismatch(self):
        self.reference['sha256'] = '0'*64
        self.assertEqual(self.inspect()['predicate'], 'KNOWN_BAD_LINE_BINDING_CHANGED')
        self.reference['ino'] += 1
        self.assertEqual(self.inspect()['predicate'], 'ORIGINAL_FILE_OBJECT_CHANGED')

    def test_legacy_and_malformed_neighbor_no_inferred_commit(self):
        self.prepare(b'{"legacy":true}\n', b'{bad}\n')
        value = self.inspect()
        self.assertEqual(value['previous']['binding_status'], 'NO_COMPLETE_TYPED_V8_BINDING')
        self.assertEqual(value['following']['binding_status'], 'ADJACENT_PARSE_UNPROVEN')
        self.assertIsNone(value['following']['outbox_locator'])
        self.assertNotIn('bad', json.dumps(value['following']))

    def test_partial_utf8_duplicate_and_surrogate(self):
        for raw, expected in ((b'{}', 'ADJACENT_PARTIAL'),
                (b'\xff\n', 'ADJACENT_PARSE_UNPROVEN'),
                (b'{"x":1,"x":2}\n', 'ADJACENT_PARSE_UNPROVEN'),
                (row(7).replace(b'PRIVATE_COMMAND', b'\\ud800'), 'NO_COMPLETE_TYPED_V8_BINDING')):
            with self.subTest(expected=expected):
                self.assertEqual(probe.metadata(raw, 0, helper)['binding_status'], expected)

    def test_neighbor_bound_is_not_skip_or_success_qualification(self):
        self.prepare(b'x'*(helper.MAX_LINE+2)+b'\n', b'x'*(helper.MAX_LINE+2)+b'\n')
        value = self.inspect()
        self.assertEqual(value['previous']['binding_status'], 'PREVIOUS_LINE_BOUND')
        self.assertEqual(value['following']['binding_status'], 'ADJACENT_LINE_BOUND')
        self.assertLessEqual(value['window_bytes_read'], 2*(helper.MAX_LINE+1)+len(self.bad))
        self.assertFalse(value['whole_ledger_qualified'])

    def test_symlink_and_busy_lock_refused(self):
        real = self.root / 'real.jsonl'
        self.ledger.rename(real)
        self.ledger.symlink_to(real)
        self.assertEqual(self.inspect()['predicate'], 'LEAF_NOT_SINGLE_REGULAR_FILE')
        self.ledger.unlink()
        real.rename(self.ledger)
        with self.lock.open('rb') as locked:
            helper.fcntl.flock(locked.fileno(), helper.fcntl.LOCK_EX | helper.fcntl.LOCK_NB)
            self.assertEqual(self.inspect()['predicate'], 'LOCK_BUSY')

    def test_mutation_and_deadline_are_held(self):
        original = os.pread
        calls = []
        def mutate(fd, count, offset):
            data = original(fd, count, offset)
            calls.append(offset)
            if len(calls) == 3:
                with self.ledger.open('ab') as stream:
                    stream.write(b'{}\n')
            return data
        with patch.object(probe.os, 'pread', mutate):
            self.assertEqual(self.inspect()['predicate'], 'SOURCE_LEDGER_OR_LOCK_CHANGED')
        with patch.object(helper, 'check', side_effect=helper.Deadline):
            value = self.inspect()
            self.assertEqual(value['status'], 'HELD')
            self.assertEqual(value['predicate'], 'COMPLETION_TIME_BOUND')


if __name__ == '__main__':
    unittest.main(verbosity=2)
