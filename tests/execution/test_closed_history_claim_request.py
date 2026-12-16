"""Closed history prefetch claim: before one public candle request leaves, the attempt for that pair and decision
boundary is written to the state folder under an exclusive lock, so a restart can never repeat it; and a request that
is known not to have left gives back exactly the attempt it replaced.  Real files in a temporary folder; the public
fetch is a stand-in that is never called.  No venue, account or order is touched."""
import fcntl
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


def raw(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


class Base(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state = Path(directory.name).resolve()
        self.prefetch = self.make(self.state)
        self.path = self.state / ('closed_history_attempt_' + h(PAIR) + '.json')
        self.lock = self.state / 'closed_history_attempt.lock'

    def make(self, state):
        return L.ClosedHistoryPrefetch({PAIR: 'BTCUSDT'}, 1, lambda: 0, None,
                                       fetch=lambda *a: self.fail('fetch'), state_dir=state)

    def write(self, value, mode=0o600):
        self.path.write_bytes(value if isinstance(value, bytes) else raw(value))
        os.chmod(self.path, mode)

    def claim(self, boundary=3 * HOUR, pair=PAIR, prefetch=None):
        return (self.prefetch if prefetch is None else prefetch)._claim_request(pair, boundary)


class ClaimRequest(Base):
    def test_first_claim_writes_the_attempt_and_remembers_no_prior(self):
        self.assertIs(self.claim(), True)
        self.assertEqual(self.path.read_bytes(), b'{"boundary":10800000,"pair":"BTC/USDT:USDT"}')
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.prefetch._claim_priors, {(PAIR, 3 * HOUR): None})
        self.assertEqual(self.lock.stat().st_mode & 0o777, 0o600)

    def test_an_earlier_attempt_is_replaced_and_kept_as_the_prior(self):
        for earlier in (HOUR, 2 * HOUR):
            with self.subTest(earlier=earlier):
                self.write({'pair': PAIR, 'boundary': earlier})
                self.prefetch._claim_priors.clear()
                self.assertIs(self.claim(), True)
                self.assertEqual(json.loads(self.path.read_bytes()), {'pair': PAIR, 'boundary': 3 * HOUR})
                self.assertEqual(self.prefetch._claim_priors, {(PAIR, 3 * HOUR): {'pair': PAIR, 'boundary': earlier}})

    def test_an_attempt_for_this_or_a_later_boundary_is_not_repeated(self):
        for boundary in (3 * HOUR, 4 * HOUR):
            with self.subTest(boundary=boundary):
                self.write({'pair': PAIR, 'boundary': boundary})
                before = self.path.read_bytes()
                self.assertIs(self.claim(), False)
                self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.prefetch._claim_priors, {})

    def test_a_malformed_prior_blocks_the_claim(self):
        cases = {'other pair': {'pair': 'ETH/USDT:USDT', 'boundary': HOUR},
                 'extra key': {'pair': PAIR, 'boundary': HOUR, 'x': 1},
                 'missing key': {'pair': PAIR},
                 'text boundary': {'pair': PAIR, 'boundary': str(HOUR)},
                 'bool boundary': {'pair': PAIR, 'boundary': True},
                 'float boundary': {'pair': PAIR, 'boundary': float(HOUR)},
                 'zero': {'pair': PAIR, 'boundary': 0},
                 'negative': {'pair': PAIR, 'boundary': -HOUR},
                 'not on the hour': {'pair': PAIR, 'boundary': HOUR + 1},
                 'list': [PAIR, HOUR]}
        for name, value in cases.items():
            with self.subTest(name):
                self.write(value)
                self.assertIs(self.claim(), False)
                self.assertEqual(self.path.read_bytes(), raw(value))
        self.assertEqual(self.prefetch._claim_priors, {})

    def test_an_unreadable_prior_blocks_the_claim(self):
        cases = {'bad json': (b'{', 0o600),
                 'group writable': (raw({'pair': PAIR, 'boundary': HOUR}), 0o620),
                 'too large': (b'{"pair":"BTC/USDT:USDT","boundary":3600000' + b' ' * 5000 + b'}', 0o600)}
        for name, (value, mode) in cases.items():
            with self.subTest(name):
                self.write(value, mode)
                self.assertIs(self.claim(), False)
                self.assertEqual(self.path.read_bytes(), value)
        self.path.unlink()
        os.symlink(self.state / 'elsewhere', self.path)
        (self.state / 'elsewhere').write_bytes(raw({'pair': PAIR, 'boundary': HOUR}))
        self.assertIs(self.claim(), False)
        self.assertTrue(self.path.is_symlink())

    def test_boundary_must_be_a_positive_whole_hour_integer(self):
        for boundary in (0, -HOUR, HOUR + 1, HOUR // 2, float(3 * HOUR), str(3 * HOUR), True, None):
            with self.subTest(boundary=boundary):
                self.assertIs(self.claim(boundary), False)
        self.assertFalse(self.path.exists())
        self.assertFalse(self.lock.exists())
        bare = self.make(None)
        self.assertIs(self.claim(HOUR + 1, prefetch=bare), False)

    def test_without_a_state_folder_the_claim_passes_and_records_nothing(self):
        bare = self.make(None)
        self.assertIs(self.claim(prefetch=bare), True)
        self.assertEqual(bare._claim_priors, {})

    def test_state_folder_must_be_absolute_and_physical(self):
        link = self.state.parent / (self.state.name + '-link')
        os.symlink(self.state, link)
        self.addCleanup(link.unlink)
        for state in (link, Path(os.path.relpath(self.state))):
            with self.subTest(state=str(state)):
                self.assertIs(self.claim(prefetch=self.make(state)), False)
        here = os.getcwd()
        os.chdir(self.state.parent)
        try:
            self.assertIs(self.claim(prefetch=self.make(Path(self.state.name))), False)
        finally:
            os.chdir(here)
        self.assertFalse(self.lock.exists())
        self.assertFalse(self.path.exists())

    def test_lock_must_be_a_private_plain_file_with_one_link(self):
        cases = []
        os.symlink(self.state / 'target', self.lock)
        cases.append('link')
        self.assertIs(self.claim(), False)
        self.lock.unlink()
        self.lock.mkdir()
        self.assertIs(self.claim(), False)
        self.lock.rmdir()
        os.mkfifo(self.lock, 0o600)
        self.assertIs(self.claim(), False)
        self.lock.unlink()
        for mode in (0o620, 0o602):
            with self.subTest(mode=oct(mode)):
                self.lock.write_bytes(b'')
                os.chmod(self.lock, mode)
                self.assertIs(self.claim(), False)
                self.lock.unlink()
        self.lock.write_bytes(b'')
        os.chmod(self.lock, 0o600)
        os.link(self.lock, self.state / 'second')
        self.assertIs(self.claim(), False)
        os.unlink(self.state / 'second')
        self.assertFalse(self.path.exists())
        self.assertIs(self.claim(), True)

    def test_lock_owner_must_be_this_user(self):
        real = os.geteuid()
        with mock.patch.object(L.os, 'geteuid', lambda: real + 1):
            self.assertIs(self.claim(), False)
        self.assertFalse(self.path.exists())

    def test_a_held_lock_blocks_the_claim(self):
        fd = os.open(self.lock, os.O_RDWR | os.O_CREAT, 0o600)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        self.assertIs(self.claim(), False)
        self.assertFalse(self.path.exists())
        fcntl.flock(fd, fcntl.LOCK_UN)
        self.assertIs(self.claim(), True)

    def test_a_shared_lock_also_blocks_the_claim(self):
        fd = os.open(self.lock, os.O_RDWR | os.O_CREAT, 0o600)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_SH)
        self.assertIs(self.claim(), False)
        self.assertFalse(self.path.exists())

    def test_the_lock_descriptor_is_closed_every_time(self):
        def count():
            return len(os.listdir('/dev/fd'))
        before = count()
        self.claim()
        self.write({'pair': PAIR, 'boundary': 9 * HOUR})
        self.claim()
        self.write(b'{')
        self.claim()
        self.assertEqual(count(), before)

    def test_a_failed_write_blocks_the_claim_and_records_nothing(self):
        def fail(*args, **kwargs):
            raise OSError('stand_in_write')
        with mock.patch.object(L, 'atomic_bytes', fail):
            self.assertIs(self.claim(), False)
        self.assertEqual(self.prefetch._claim_priors, {})

    def test_the_write_is_bounded_to_the_attempt_size(self):
        calls = []
        with mock.patch.object(L, 'atomic_bytes', lambda path, data, **kw: calls.append((path, data, kw))):
            self.assertIs(self.claim(), True)
        self.assertEqual(calls, [(self.path, b'{"boundary":10800000,"pair":"BTC/USDT:USDT"}', {'maximum': 4096})])

    def test_pairs_have_their_own_attempt_files(self):
        other = 'ETH/USDT:USDT'
        self.write({'pair': PAIR, 'boundary': 3 * HOUR})
        self.assertIs(self.claim(pair=other), True)
        self.assertEqual(json.loads((self.state / ('closed_history_attempt_' + h(other) + '.json')).read_bytes()),
                         {'pair': other, 'boundary': 3 * HOUR})
        self.assertEqual(json.loads(self.path.read_bytes()), {'pair': PAIR, 'boundary': 3 * HOUR})


class ReleaseUnissued(Base):
    def release(self, boundary=3 * HOUR, prefetch=None):
        self.assertIsNone((self.prefetch if prefetch is None else prefetch)._release_unissued_claim(PAIR, boundary))

    def test_first_claim_is_removed_and_the_folder_is_synced(self):
        self.assertIs(self.claim(), True)
        synced = []
        real = os.fsync

        def fsync(fd):
            meta = os.fstat(fd)
            synced.append((meta.st_dev, meta.st_ino))
            return real(fd)
        with mock.patch.object(L.os, 'fsync', fsync):
            self.release()
        self.assertFalse(self.path.exists())
        meta = self.state.stat()
        self.assertEqual(synced, [(meta.st_dev, meta.st_ino)])
        self.assertEqual(self.prefetch._claim_priors, {})
        self.assertIs(self.claim(), True)

    def test_a_replaced_attempt_is_given_back_exactly(self):
        self.write({'pair': PAIR, 'boundary': HOUR})
        self.assertIs(self.claim(), True)
        self.release()
        self.assertEqual(self.path.read_bytes(), b'{"boundary":3600000,"pair":"BTC/USDT:USDT"}')
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.prefetch._claim_priors, {})

    def test_only_a_claim_this_lease_made_is_released(self):
        self.write({'pair': PAIR, 'boundary': 3 * HOUR})
        self.release()
        self.assertEqual(json.loads(self.path.read_bytes()), {'pair': PAIR, 'boundary': 3 * HOUR})
        self.assertIs(self.claim(), False)
        self.release()
        self.assertTrue(self.path.exists())

    def test_release_is_for_the_same_pair_and_boundary(self):
        self.assertIs(self.claim(), True)
        self.release(4 * HOUR)
        self.assertTrue(self.path.exists())
        self.assertEqual(self.prefetch._claim_priors, {(PAIR, 3 * HOUR): None})

    def test_a_changed_attempt_file_is_left_alone(self):
        for value in ({'pair': PAIR, 'boundary': 4 * HOUR}, {'pair': PAIR, 'boundary': 3 * HOUR, 'x': 1}):
            with self.subTest(value=value):
                self.prefetch._claim_priors.clear()
                if self.path.exists():
                    self.path.unlink()
                self.assertIs(self.claim(), True)
                self.write(value)
                self.release()
                self.assertEqual(self.path.read_bytes(), raw(value))
                self.assertEqual(self.prefetch._claim_priors, {})

    def test_an_unreadable_or_missing_attempt_file_is_left_alone_quietly(self):
        self.assertIs(self.claim(), True)
        os.chmod(self.path, 0o620)
        self.release()
        self.assertTrue(self.path.exists())
        self.prefetch._claim_priors[(PAIR, 3 * HOUR)] = {'pair': PAIR, 'boundary': HOUR}
        self.path.unlink()
        self.release()
        self.assertFalse(self.path.exists())

    def test_the_reread_before_release_is_bounded_to_the_attempt_size(self):
        exact = raw({'pair': PAIR, 'boundary': 3 * HOUR})
        for prior in (None, {'pair': PAIR, 'boundary': HOUR}):
            for size, released in ((4096, True), (4097, False), (len(exact) + 5000, False)):
                with self.subTest(prior=prior, size=size):
                    self.prefetch._claim_priors.clear()
                    if self.path.exists():
                        self.path.unlink()
                    if prior is not None:
                        self.write(prior)
                    self.assertIs(self.claim(), True)
                    padded = exact + b' ' * (size - len(exact))
                    self.write(padded)
                    self.release()
                    self.assertEqual(self.prefetch._claim_priors, {})
                    if not released:
                        self.assertEqual(self.path.read_bytes(), padded)
                    elif prior is None:
                        self.assertFalse(self.path.exists())
                    else:
                        self.assertEqual(self.path.read_bytes(), raw(prior))

    def test_a_failed_restore_is_quiet(self):
        self.write({'pair': PAIR, 'boundary': HOUR})
        self.assertIs(self.claim(), True)

        def fail(*args, **kwargs):
            raise OSError('stand_in_write')
        with mock.patch.object(L, 'atomic_bytes', fail):
            self.release()
        self.assertEqual(json.loads(self.path.read_bytes()), {'pair': PAIR, 'boundary': 3 * HOUR})

    def test_the_restore_is_bounded_to_the_attempt_size(self):
        self.write({'pair': PAIR, 'boundary': HOUR})
        self.assertIs(self.claim(), True)
        calls = []
        with mock.patch.object(L, 'atomic_bytes', lambda path, data, **kw: calls.append((path, data, kw))):
            self.release()
        self.assertEqual(calls, [(self.path, b'{"boundary":3600000,"pair":"BTC/USDT:USDT"}', {'maximum': 4096})])

    def test_without_a_state_folder_nothing_happens(self):
        bare = self.make(None)
        bare._claim_priors[(PAIR, 3 * HOUR)] = None
        self.release(prefetch=bare)
        self.assertEqual(bare._claim_priors, {(PAIR, 3 * HOUR): None})

    def test_the_folder_descriptor_is_closed(self):
        before = len(os.listdir('/dev/fd'))
        self.assertIs(self.claim(), True)
        self.release()
        self.assertEqual(len(os.listdir('/dev/fd')), before)


if __name__ == '__main__':
    unittest.main()
