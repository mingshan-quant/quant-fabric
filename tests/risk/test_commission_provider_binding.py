"""Binding tests for live_account_v1.CommissionProvider publish, failure state and tick.

A capture is published only when every policy identity field and the raw
bytes still match; the failure counter and its backoff are capped (6 and
300 seconds); and tick waits on a reader release, backs off until exactly
the stored time, and treats a cache as current only before its half-life.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import executor.live_account_v1 as L  # noqa: E402
from executor.account_gate_v1 import digest, encoded, stamp  # noqa: E402
from executor.live_venue_v1 import ReadError  # noqa: E402

NOW = datetime(2026, 12, 15, 3, 0, tzinfo=timezone.utc)
POLICY = {'producer_id': 'p1', 'account_scope': ['LIVE', 'binance', 'acct'], 'reader_source_commit': 'a' * 40,
          'max_age_seconds': 600,
          'coverage': {'pairs': ['ETH/USDT:USDT'], 'source_refs': [{'path': 'x', 'bytes': 1, 'sha256': 'b' * 64}]}}
RECORD = {'mode': 'LIVE', 'account_gate_scope': {'environment': 'LIVE', 'exchange': 'binance', 'account_id': 'acct',
                                                 'credentials_file': '/c', 'credentials_identity': 'id'}}
CONTEXT = digest([POLICY, '/c', 'id'])


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = NOW
        self.current = dict(POLICY)
        self.provider = L.CommissionProvider(Path(self.tmp.name).resolve(), dict(POLICY), clock=lambda: self.now,
                                             current_policy=self.current_policy)
        self.directory = self.provider.directory

    def current_policy(self):
        return self.current

    def captured(self, *, errors=None, before=None, **packet_over):
        packet = dict({'schema_version': 1, 'producer_id': 'p1', 'account_scope': ['LIVE', 'binance', 'acct'],
                       'reader_source_commit': 'a' * 40, 'valid_until': stamp(NOW + timedelta(minutes=5)),
                       'original_sources': []}, **packet_over)
        return {'packet': packet, 'raw': encoded(packet).encode(), 'context_sha256': CONTEXT,
                'before_sha256': before, 'obtained_pairs': ['ETH/USDT:USDT'], 'errors': errors or {},
                'observed_at': stamp(NOW)}

    def write_state(self, **state):
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        (self.directory / self.provider.state_name).write_bytes(encoded(state).encode())
        os.chmod(self.directory / self.provider.state_name, 0o600)

    def state(self):
        return json.loads((self.directory / self.provider.state_name).read_bytes())


class Publish(Base):
    def test_received_capture_writes_cache_and_state(self):
        self.assertEqual(self.provider.publish(self.captured()), 'RECEIVED')
        state = self.state()
        self.assertEqual((state['failures'], state['next_attempt_at'], state['missing_pairs']), (0, stamp(NOW), []))

    def test_each_policy_identity_field_binds_the_capture(self):
        cases = {'producer': dict(producer_id='p2'), 'scope': dict(account_scope=['LIVE', 'binance', 'other']),
                 'reader': dict(reader_source_commit='c' * 40)}
        for name, over in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(ReadError) as caught:
                    self.provider.publish(self.captured(**over))
                self.assertEqual(str(caught.exception), 'commission_source_capture_binding')
        changed = self.captured()
        changed['raw'] += b' '
        with self.assertRaises(ReadError):
            self.provider.publish(changed)
        self.assertFalse((self.directory / self.provider.current_name).exists())

    def test_failure_counter_and_backoff_are_capped(self):
        for prior, failures, seconds in ((0, 1, 10), (4, 5, 160), (5, 6, 300), (6, 6, 300)):
            with self.subTest(prior=prior):
                self.setUp()
                self.write_state(failures=prior)
                self.assertEqual(self.provider.publish(self.captured(errors={'BTC/USDT:USDT': 'x'})), 'RECEIVED')
                state = self.state()
                self.assertEqual((state['failures'], state['next_attempt_at']),
                                 (failures, stamp(NOW + timedelta(seconds=seconds))))
                self.assertEqual(state['missing_pairs'], ['BTC/USDT:USDT'])

    def test_changed_provider_configuration_waits(self):
        self.current = dict(POLICY, max_age_seconds=601)
        self.assertEqual(self.provider.publish(self.captured()), 'WAIT_PROVIDER_CONFIGURATION_CHANGED')
        self.current = None
        self.assertEqual(self.provider.publish(self.captured()), 'WAIT_PROVIDER_CONFIGURATION_CHANGED')


class RunFailure(Base):
    def test_failed_read_records_capped_failure_and_backoff(self):
        def broken(*args, **kwargs):
            raise RuntimeError('boom')
        self.provider.reader_factory = broken
        for prior, failures, seconds in ((None, 1, 10), (5, 6, 300), (6, 6, 300)):
            with self.subTest(prior=prior):
                if prior is not None:
                    self.write_state(failures=prior, state='RECEIVED')
                self.provider._run(RECORD, threading.Event(), 'ctx')
                state = self.state()
                self.assertEqual((state['state'], state['failures'], state['next_attempt_at'], state['error']),
                                 ('UNKNOWN_RETAIN_ORIGINAL', failures, stamp(NOW + timedelta(seconds=seconds)),
                                  'RuntimeError'))


class Tick(Base):
    def setUp(self):
        super().setUp()
        self.started = []
        test = self

        class FakeThread:
            def __init__(self, *, target, args, name, daemon):
                self.args = args

            def start(self):
                test.started.append(self.args)

            def is_alive(self):
                return True
        patcher = patch.object(L.threading, 'Thread', FakeThread)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tick(self, stop=None):
        return self.provider.tick(RECORD, stop or threading.Event())

    def cached(self, **state):
        raw = b'{"cache":1}'
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        (self.directory / self.provider.current_name).write_bytes(raw)
        os.chmod(self.directory / self.provider.current_name, 0o600)
        self.write_state(**dict({'state': 'RECEIVED', 'context_sha256': CONTEXT,
                                 'sha256': hashlib.sha256(raw).hexdigest(), 'observed_at': stamp(NOW),
                                 'missing_pairs': []}, **state))

    def test_stopped_or_disabled_or_reader_release(self):
        stop = threading.Event()
        stop.set()
        self.assertEqual(self.tick(stop), 'STOPPED')
        self.current = None
        self.assertEqual(self.tick(), 'DISABLED')
        self.current = dict(POLICY, reader_source_commit='c' * 40)
        self.assertEqual(self.tick(), 'WAIT_READER_RELEASE')
        self.assertEqual(self.started, [])

    def test_same_reader_adopts_latest_policy_and_reads(self):
        self.current = dict(POLICY, max_age_seconds=900)
        self.assertEqual(self.tick(), 'READ_STARTED')
        self.assertEqual(self.provider.policy['max_age_seconds'], 900)
        self.assertEqual(self.tick(), 'READ_IN_FLIGHT')

    def test_backoff_until_exactly_the_stored_time(self):
        self.current = dict(POLICY)
        self.cached(next_attempt_at=stamp(NOW + timedelta(seconds=1)))
        self.assertEqual(self.tick(), 'BACKOFF')
        self.cached(next_attempt_at=stamp(NOW))
        self.assertEqual(self.tick(), 'CURRENT')

    def test_backoff_belongs_to_its_context(self):
        self.current = dict(POLICY)
        self.cached(next_attempt_at=stamp(NOW + timedelta(seconds=60)), context_sha256='other')
        self.assertEqual(self.tick(), 'READ_STARTED')

    def test_cache_is_current_only_before_half_life_and_complete(self):
        self.current = dict(POLICY)
        self.cached()
        self.now = NOW + timedelta(seconds=299)
        self.assertEqual(self.tick(), 'CURRENT')
        self.now = NOW + timedelta(seconds=300)
        self.provider.thread = None
        self.assertEqual(self.tick(), 'READ_STARTED')

    def test_incomplete_or_changed_cache_is_read_again(self):
        self.current = dict(POLICY)
        for name, over in (('missing', dict(missing_pairs=['BTC/USDT:USDT'])), ('sha', dict(sha256='0' * 64)),
                           ('state', dict(state='UNKNOWN_RETAIN_ORIGINAL'))):
            with self.subTest(name=name):
                self.provider.thread = None
                self.cached(**over)
                self.assertEqual(self.tick(), 'READ_STARTED')


if __name__ == '__main__':
    unittest.main()
