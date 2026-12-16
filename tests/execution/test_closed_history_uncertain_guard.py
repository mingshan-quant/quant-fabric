"""Closed history prefetch: an interrupted public candle request leaves an "uncertain" receipt so no repeat can leave
until the outcome is known.  The receipt is cleared only by its exact copy, and on restart only when a rate-limit guard
is bound to that exact interrupted request.  Real files in a temporary folder; the public fetch is a stand-in that is
never called.  No venue, account or order is touched."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
import unittest

from executor import account_native_ordinary as L
from executor.account_native_client import h

PAIR = 'BTC/USDT:USDT'
HOUR = 3_600_000


def padded(value):
    # Valid JSON for the same value, but longer than the 4096 byte bound.
    return json.dumps(value).encode()[:-1] + b' ' * 5000 + b'}'


class Base(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state = Path(directory.name).resolve()
        self.prefetch = self.make(self.state)
        self.uncertain = self.state / 'closed_history_uncertain.json'
        self.guard_path = self.state / 'closed_history_rate_guard.json'
        self.intent = {'pair': PAIR, 'boundary': 5 * HOUR, 'revision_sha256': 'a' * 64, 'required': 300,
                       'since': 5 * HOUR - 301 * HOUR, 'request_id': '0123456789abcdef' * 2}

    def make(self, state):
        return L.ClosedHistoryPrefetch({PAIR: 'BTCUSDT'}, 200, lambda: 0, None,
                                       fetch=lambda *a: self.fail('fetch'), state_dir=state)

    def write(self, path, value, mode=0o600):
        path.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode())
        os.chmod(path, mode)

    def synced(self, call):
        seen = []
        real = os.fsync

        def fsync(fd):
            meta = os.fstat(fd)
            seen.append((meta.st_dev, meta.st_ino))
            return real(fd)
        with mock.patch.object(L.os, 'fsync', fsync):
            result = call()
        return result, seen

    def folder(self):
        meta = self.state.stat()
        return [(meta.st_dev, meta.st_ino)]


class FinishUncertain(Base):
    def test_exact_receipt_is_removed_and_the_folder_synced(self):
        self.write(self.uncertain, self.intent)
        before = len(os.listdir('/dev/fd'))
        result, seen = self.synced(lambda: self.prefetch._finish_uncertain(dict(self.intent)))
        self.assertIs(result, True)
        self.assertFalse(self.uncertain.exists())
        self.assertEqual(seen, self.folder())
        self.assertEqual(len(os.listdir('/dev/fd')), before)

    def test_a_different_receipt_is_kept(self):
        for change in ({'request_id': 'f' * 32}, {'boundary': 6 * HOUR}, {'extra': 1}):
            with self.subTest(change=change):
                self.write(self.uncertain, dict(self.intent, **change))
                self.assertIs(self.prefetch._finish_uncertain(self.intent), False)
                self.assertTrue(self.uncertain.exists())

    def test_a_missing_or_unreadable_receipt_is_not_finished(self):
        self.assertIs(self.prefetch._finish_uncertain(self.intent), False)
        for raw, mode in ((json.dumps(self.intent).encode(), 0o620), (b'{', 0o600), (b' ' * 5000, 0o600),
                          (padded(self.intent), 0o600)):
            with self.subTest(mode=oct(mode), size=len(raw)):
                self.write(self.uncertain, raw, mode)
                self.assertIs(self.prefetch._finish_uncertain(self.intent), False)
                self.assertTrue(self.uncertain.exists())

    def test_a_receipt_that_cannot_be_removed_is_not_finished(self):
        self.write(self.uncertain, self.intent)
        with mock.patch.object(Path, 'unlink', side_effect=OSError('stand_in')):
            self.assertIs(self.prefetch._finish_uncertain(self.intent), False)
        self.assertTrue(self.uncertain.exists())

    def test_a_failed_folder_sync_is_not_finished(self):
        self.write(self.uncertain, self.intent)
        with mock.patch.object(L.os, 'fsync', side_effect=OSError('stand_in')):
            self.assertIs(self.prefetch._finish_uncertain(self.intent), False)

    def test_without_a_state_folder_it_is_finished(self):
        self.assertIs(self.make(None)._finish_uncertain(self.intent), True)


class RecoverGuard(Base):
    def setUp(self):
        super().setUp()
        self.guard = {'intent_sha256': h(self.intent), 'boundary': 5 * HOUR, 'status': 429, 'until_ms': 5 * HOUR}
        self.write(self.uncertain, self.intent)
        self.write(self.guard_path, self.guard)
        self.calls = []

    def recover(self):
        def finish(intent):
            self.calls.append(intent)
            return L.ClosedHistoryPrefetch._finish_uncertain(self.prefetch, intent)
        self.prefetch._finish_uncertain = finish
        self.assertIsNone(self.prefetch._recover_uncertain_guard())

    def cleared(self):
        return not self.uncertain.exists()

    def test_a_bound_rate_guard_clears_the_receipt_and_keeps_the_guard(self):
        self.recover()
        self.assertTrue(self.cleared())
        self.assertEqual(self.calls, [self.intent])
        self.assertEqual(json.loads(self.guard_path.read_bytes()), self.guard)

    def test_each_rate_status_counts(self):
        for status in (403, 418, 429, 503):
            with self.subTest(status=status):
                self.write(self.uncertain, self.intent)
                self.write(self.guard_path, dict(self.guard, status=status))
                self.recover()
                self.assertTrue(self.cleared())

    def test_other_statuses_do_not_count(self):
        for status in (200, 404, 500, 502, 504, '429', 429.0, True, None):
            with self.subTest(status=status):
                self.write(self.guard_path, dict(self.guard, status=status))
                self.recover()
                self.assertFalse(self.cleared())
        self.assertEqual(self.calls, [])

    def test_guard_must_last_until_at_least_the_boundary(self):
        self.write(self.guard_path, dict(self.guard, until_ms=5 * HOUR - 1))
        self.recover()
        self.assertFalse(self.cleared())
        for until in (float(5 * HOUR), str(5 * HOUR), None):
            with self.subTest(until=until):
                self.write(self.guard_path, dict(self.guard, until_ms=until))
                self.recover()
                self.assertFalse(self.cleared())
        self.write(self.guard_path, dict(self.guard, until_ms=9 * HOUR))
        self.recover()
        self.assertTrue(self.cleared())

    def test_guard_must_be_bound_to_this_exact_request(self):
        other = dict(self.intent, request_id='f' * 32)
        for guard in (dict(self.guard, intent_sha256=h(other)), dict(self.guard, boundary=6 * HOUR),
                      dict(self.guard, boundary=4 * HOUR), dict(self.guard, boundary=5 * HOUR - 1),
                      dict(self.guard, boundary=str(5 * HOUR)),
                      {k: v for k, v in self.guard.items() if k != 'intent_sha256'},
                      {k: v for k, v in self.guard.items() if k != 'boundary'}, [self.guard], 'text'):
            with self.subTest(guard=guard):
                self.write(self.guard_path, guard)
                self.recover()
                self.assertFalse(self.cleared())
        self.assertEqual(self.calls, [])

    def test_extra_guard_fields_are_allowed(self):
        self.write(self.guard_path, dict(self.guard, retry_after=60))
        self.recover()
        self.assertTrue(self.cleared())

    def test_receipt_must_have_exactly_the_request_fields(self):
        for intent in (dict(self.intent, extra=1), {k: v for k, v in self.intent.items() if k != 'since'},
                       [self.intent]):
            with self.subTest(intent=intent):
                self.write(self.uncertain, intent)
                self.write(self.guard_path, dict(self.guard, intent_sha256=h(intent)))
                self.recover()
                self.assertFalse(self.cleared())
        self.assertEqual(self.calls, [])

    def test_receipt_boundary_and_request_id_shapes(self):
        cases = (dict(self.intent, boundary=float(5 * HOUR)), dict(self.intent, boundary=str(5 * HOUR)),
                 dict(self.intent, request_id='0123456789ABCDEF' * 2), dict(self.intent, request_id='a' * 31),
                 dict(self.intent, request_id='a' * 33), dict(self.intent, request_id=7),
                 dict(self.intent, request_id=' ' + 'a' * 31))
        for intent in cases:
            with self.subTest(intent=intent):
                self.write(self.uncertain, intent)
                self.write(self.guard_path, dict(self.guard, intent_sha256=h(intent), boundary=intent['boundary']))
                self.recover()
                self.assertFalse(self.cleared())
        self.assertEqual(self.calls, [])

    def test_the_guard_only_reads_the_listed_receipt_fields(self):
        intent = dict(self.intent, pair='', revision_sha256='x', required='300', since=None)
        self.write(self.uncertain, intent)
        self.write(self.guard_path, dict(self.guard, intent_sha256=h(intent)))
        self.recover()
        self.assertTrue(self.cleared())

    def test_missing_or_unreadable_files_leave_the_receipt(self):
        self.guard_path.unlink()
        self.recover()
        self.assertFalse(self.cleared())
        self.write(self.guard_path, self.guard, mode=0o602)
        self.recover()
        self.assertFalse(self.cleared())
        self.write(self.guard_path, b' ' * 5000)
        self.recover()
        self.assertFalse(self.cleared())
        self.write(self.guard_path, padded(self.guard))
        self.recover()
        self.assertFalse(self.cleared())
        self.write(self.guard_path, self.guard)
        self.write(self.uncertain, padded(self.intent))
        self.prefetch._finish_uncertain = lambda intent: self.calls.append(intent)
        self.assertIsNone(self.prefetch._recover_uncertain_guard())
        self.assertEqual(self.calls, [])
        self.write(self.guard_path, self.guard)
        self.write(self.uncertain, json.dumps(self.intent).encode(), mode=0o620)
        self.recover()
        self.assertFalse(self.cleared())
        self.uncertain.unlink()
        self.recover()
        self.assertEqual(self.calls, [])

    def test_without_a_state_folder_nothing_happens(self):
        bare = self.make(None)
        bare._finish_uncertain = lambda intent: self.fail('finish')
        self.assertIsNone(bare._recover_uncertain_guard())


if __name__ == '__main__':
    unittest.main()
