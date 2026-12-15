"""Native supervisor _load_maintenance_record with stand-in collaborators (the existing run row and each kind of
pending selection event, part by part), and _wait_for_verified_unit's bounded retry with a stand-in clock: which
errors are retried, the 10 second deadline, and that the last error is the one raised. No engine, venue or order."""
import base64
from contextlib import closing, contextmanager
import json
import os
import warnings
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

from executor import freqtrade_native_supervisor as N
from executor import live_selection_v1 as LS, native_test_rotation as NTR
from executor.freqtrade_consumer import _ClosingConnection
from producer.contract_v1 import ContractError

DIGEST = '5' * 64
OLD = '6' * 64
PIN = '7' * 64
ORIGINAL = b'{"original":"runtime"}\n'
CONFIG_RAW = b'{"current":"config"}\n'


def b64(raw):
    return base64.b64encode(raw).decode()


class Record(unittest.TestCase):
    schema = N.LIVE_MAINTENANCE_SCHEMA

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / 'consumer.sqlite3'
        self.record = {'run_id': 'live-' + '8' * 32, 'package_sha256': DIGEST}
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('CREATE TABLE runs(digest TEXT PRIMARY KEY, record TEXT, status TEXT)')
            c.execute("INSERT INTO runs VALUES(?,?,'RUNNING')", (DIGEST, json.dumps(self.record)))
            c.execute("INSERT INTO runs VALUES(?,'{}','STOPPED')", (OLD,))
        # The consumer's own connection class closes on exit; a bare connection would stay open after each load.
        self.consumer = SimpleNamespace(directory=self.root,
                                        connect=lambda: sqlite3.connect(self.db, factory=_ClosingConnection),
                                        _authoritative=lambda record: ('authoritative', record))
        self.cfg = {'selected_package_sha256': DIGEST, 'preflight': {'schema': 'fixture'}, 'limits': {'uid': 65532}}
        self.transition = self.root / 'transition.json'
        self.config = self.root / 'native_live_runtime.json'
        self.config.write_bytes(CONFIG_RAW)
        self.events = []
        self.supervisor = SimpleNamespace(maintenance=PIN, maintenance_schema=self.schema)

        @contextmanager
        def lock(root):
            self.events.append(('lock', root))
            yield
            self.events.append('unlock')
        self.configured = Mock(side_effect=lambda consumer, cfg: self.events.append('configured') or self.supervisor)
        self.previous = Mock(side_effect=lambda consumer, cfg, pin: self.events.append(('previous', pin)) or ORIGINAL)
        for target, name, value in (
                (N, '_configured_supervisor', self.configured), (N, '_maintenance_previous_runtime', self.previous),
                (N, '_read', lambda path, **kwargs: Path(path).read_bytes()), (N, 'CONFIG', self.config),
                (NTR, 'transition_path', lambda directory: self.events.append(('transition', directory)) or self.transition),
                (LS, 'selection_lock', lock)):
            p = patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def event(self, value):
        self.transition.write_text(json.dumps(value))

    def load(self):
        return N._load_maintenance_record(self.consumer, self.cfg)

    def refused(self, reason):
        with self.assertRaises(ContractError) as caught:
            self.load()
        self.assertEqual(str(caught.exception), reason)

    def set_status(self, digest, status):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('UPDATE runs SET status=? WHERE digest=?', (status, digest))

    def selected(self, **change):
        return dict({'phase': 'SELECTED', 'next': DIGEST, 'old': OLD, 'after': b64(ORIGINAL)}, **change)

    def retired(self, **change):
        return dict({'reason': 'SIGNED_RETIREMENT_FLAT', 'old': DIGEST, 'phase': 'WAIT_PACKAGE',
                     'before': b64(CONFIG_RAW)}, **change)

    def expired(self, **change):
        return dict({'old': DIGEST, 'phase': 'WAIT_PACKAGE', 'reason': 'EXPIRED_PACKAGE_FLAT', 'rejected': []}, **change)


def open_handles(path):
    names = []
    for fd in Path('/proc/self/fd').iterdir():
        try:
            names.append(Path(os.readlink(fd)))
        except OSError:
            pass
    return sum(name == path for name in names)


class ExistingRun(Record):
    def test_each_load_releases_its_database_handle(self):
        before = open_handles(self.db)
        with warnings.catch_warnings():
            warnings.simplefilter('error', ResourceWarning)
            for _ in range(4):
                self.assertEqual(self.load(), ('authoritative', self.record))
                self.assertEqual(open_handles(self.db), before)
            self.set_status(DIGEST, 'STOPPED')
            self.refused('native_live_maintenance_existing_run_required')
            self.assertEqual(open_handles(self.db), before)

    def test_the_open_run_row_is_returned_through_the_authoritative_check(self):
        for status in ('RUNNING', 'STARTING', 'UNVERIFIED'):
            with self.subTest(status=status):
                self.set_status(DIGEST, status)
                self.assertEqual(self.load(), ('authoritative', self.record))
        self.configured.assert_called_with(self.consumer, self.cfg)
        self.previous.assert_called_with(self.consumer, self.cfg, PIN)
        self.assertEqual(self.events[:5], ['configured', ('previous', PIN), ('transition', self.root),
                                           ('lock', N.ROOT), 'unlock'])

    def test_a_closed_missing_or_oversized_run_is_refused(self):
        for status in ('PREPARED', 'STOPPED', 'RETIRED'):
            with self.subTest(status=status):
                self.set_status(DIGEST, status)
                self.refused('native_live_maintenance_existing_run_required')
        self.set_status(DIGEST, 'RUNNING')
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('UPDATE runs SET record=? WHERE digest=?', (json.dumps({'pad': 'x' * 50000}), DIGEST))
        self.refused('native_live_maintenance_existing_run_required')
        self.cfg = dict(self.cfg, selected_package_sha256='9' * 64)
        self.refused('native_live_maintenance_existing_run_required')

    def test_the_run_record_may_be_exactly_fifty_thousand_characters(self):
        shell = len(json.dumps(dict(self.record, pad='')))
        for size, accepted in ((50000, True), (50001, False)):
            with self.subTest(size=size):
                record = dict(self.record, pad='x' * (size - shell))
                raw = json.dumps(record)
                self.assertEqual(len(raw), size)
                with closing(sqlite3.connect(self.db)) as c, c:
                    c.execute('UPDATE runs SET record=? WHERE digest=?', (raw, DIGEST))
                if accepted:
                    self.assertEqual(self.load(), ('authoritative', record))
                else:
                    self.refused('native_live_maintenance_existing_run_required')

    def test_the_previous_runtime_is_checked_before_the_lock(self):
        self.previous.side_effect = ContractError('native_live_maintenance_previous_runtime')
        with self.assertRaises(ContractError):
            self.load()
        self.assertEqual(self.events, ['configured'])


class SelectedEvent(Record):
    def test_a_settled_selection_onto_this_run_is_accepted(self):
        self.event(self.selected())
        self.assertEqual(self.load(), ('authoritative', self.record))

    def test_each_part_of_the_selection_must_match(self):
        for change in ({'next': '9' * 64}, {'after': b64(ORIGINAL + b' ')}, {'old': '9' * 64}):
            with self.subTest(change=change):
                self.event(self.selected(**change))
                self.refused('native_live_maintenance_rotation_not_settled')
        for status in ('RUNNING', 'STARTING', 'PREPARED'):
            with self.subTest(old_status=status):
                self.event(self.selected())
                self.set_status(OLD, status)
                self.refused('native_live_maintenance_rotation_not_settled')

    def test_an_after_value_that_is_not_strict_base64_is_not_accepted(self):
        self.event(self.selected(after=b64(ORIGINAL) + '!'))
        with self.assertRaises(ValueError):
            self.load()


class RetirementEvent(Record):
    schema = N.LIVE_RETIREMENT_RUNTIME_SCHEMA

    def test_a_signed_retirement_of_this_run_is_accepted(self):
        for change in ({}, {'phase': 'CANDIDATE_REJECTED'}, {'before': None}):
            with self.subTest(change=change):
                value = self.retired(**change)
                if change.get('before', '') is None:
                    del value['before']
                self.event(value)
                self.assertEqual(self.load(), ('authoritative', self.record))

    def test_each_part_of_the_retirement_must_match(self):
        for change in ({'old': OLD}, {'phase': 'SELECTED_NEXT'}, {'phase': 'WAIT'},
                       {'before': b64(CONFIG_RAW + b' ')}):
            with self.subTest(change=change):
                self.event(self.retired(**change))
                self.refused('native_live_maintenance_rotation_not_settled')

    def test_a_present_but_empty_before_is_not_the_same_as_no_before(self):
        self.event(self.retired(before=None))
        with self.assertRaises(TypeError):
            self.load()

    def test_only_a_signed_retirement_takes_the_retirement_rule(self):
        self.event(self.expired(phase='CANDIDATE_REJECTED'))
        self.refused('native_live_maintenance_rotation_not_settled')
        self.event(self.retired(reason='EXPIRED_PACKAGE_FLAT'))
        self.refused('native_live_maintenance_rotation_not_settled')

    def test_a_retirement_event_needs_the_retirement_schema(self):
        self.supervisor.maintenance_schema = N.LIVE_MAINTENANCE_SCHEMA
        self.event(self.retired())
        self.refused('native_live_maintenance_rotation_not_settled')


class ExpiredEvent(Record):
    def test_only_an_exact_flat_expiry_waiting_for_this_run_is_accepted(self):
        self.event(self.expired())
        self.assertEqual(self.load(), ('authoritative', self.record))
        self.supervisor.maintenance_schema = N.LIVE_RETIREMENT_RUNTIME_SCHEMA
        self.assertEqual(self.load(), ('authoritative', self.record))

    def test_any_other_pending_event_is_refused(self):
        missing = self.expired()
        del missing['rejected']
        for value in (self.expired(extra=1), missing, self.expired(phase='CANDIDATE_REJECTED'),
                      self.expired(old=OLD), self.expired(reason='SIGNED_RETIREMENT_FLAT'),
                      self.expired(reason='EXPIRED_PACKAGE')):
            with self.subTest(value=value):
                self.event(value)
                self.refused('native_live_maintenance_rotation_not_settled')


class Runaway(BaseException):
    pass


class VerifyWait(unittest.TestCase):
    def setUp(self):
        self.ticks = [100.0]
        self.sleeps = []
        clock = SimpleNamespace(monotonic=lambda: self.ticks.pop(0) if len(self.ticks) > 1 else self.ticks[0],
                                sleep=self.sleep)
        p = patch.object(N, 'time', clock)
        p.start()
        self.addCleanup(p.stop)
        self.plan = {'unit': 'qf-native-verify.service'}
        self.row = {'ActiveState': 'active'}
        self.s = SimpleNamespace(_inspect=Mock(return_value=self.row), _verify_unit=Mock(return_value={'verified': 1}))

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        if len(self.sleeps) > 50:
            raise Runaway

    def wait(self):
        return N.NativeSupervisor._wait_for_verified_unit(self.s, self.plan)

    def test_a_verified_unit_returns_at_once(self):
        self.assertEqual(self.wait(), {'verified': 1})
        self.s._inspect.assert_called_once_with('qf-native-verify.service')
        self.s._verify_unit.assert_called_once_with(self.row, self.plan)
        self.assertEqual(self.sleeps, [])

    def test_each_retriable_error_is_retried_every_quarter_second(self):
        for error in (ContractError('native_unit_identity'), ProcessLookupError(), FileNotFoundError()):
            with self.subTest(error=type(error).__name__):
                self.ticks = [100.0, 101.0, 102.0, 103.0]
                self.sleeps.clear()
                self.s._verify_unit.reset_mock()
                self.s._verify_unit.side_effect = [error, error, {'verified': 2}]
                self.assertEqual(self.wait(), {'verified': 2})
                self.assertEqual(self.s._verify_unit.call_count, 3)
                self.assertEqual(self.sleeps, [.25, .25])

    def test_any_other_error_is_raised_without_a_retry(self):
        for error in (PermissionError(), ValueError('x'), OSError()):
            with self.subTest(error=type(error).__name__):
                self.s._verify_unit.reset_mock()
                self.s._verify_unit.side_effect = error
                with self.assertRaises(type(error)):
                    self.wait()
                self.assertEqual(self.s._verify_unit.call_count, 1)
        self.assertEqual(self.sleeps, [])

    def test_the_last_error_is_raised_once_ten_seconds_have_passed(self):
        first, last = ContractError('first'), ContractError('last')
        self.ticks = [100.0, 109.99, 110.0]
        self.s._verify_unit.side_effect = [first, last]
        with self.assertRaises(ContractError) as caught:
            self.wait()
        self.assertIs(caught.exception, last)
        self.assertEqual(self.sleeps, [.25])
        self.ticks = [100.0, 109.99, 110.01]
        self.s._verify_unit.side_effect = [first, last, {'verified': 3}]
        with self.assertRaises(ContractError):
            self.wait()

    def test_a_retry_verifies_the_new_state_against_the_same_plan(self):
        first, second = {'ActiveState': 'activating'}, {'ActiveState': 'active'}
        self.ticks = [100.0, 100.5]
        self.s._inspect.side_effect = [first, second]
        self.s._verify_unit.side_effect = [ContractError('native_unit_identity'), {'verified': 4}]
        self.assertEqual(self.wait(), {'verified': 4})
        self.assertEqual(self.s._inspect.call_args_list, [call('qf-native-verify.service')] * 2)
        self.assertEqual(self.s._verify_unit.call_args_list, [call(first, self.plan), call(second, self.plan)])
        self.assertIs(self.s._verify_unit.call_args_list[0].args[0], first)
        self.assertIs(self.s._verify_unit.call_args_list[1].args[0], second)
        self.assertTrue(all(c.args[1] is self.plan for c in self.s._verify_unit.call_args_list))
        self.assertEqual(self.sleeps, [.25])

    def test_an_inspect_error_is_retried_like_a_verify_error(self):
        self.ticks = [100.0, 100.5]
        self.s._inspect.side_effect = [FileNotFoundError(), self.row]
        self.assertEqual(self.wait(), {'verified': 1})
        self.assertEqual(self.s._inspect.call_count, 2)


class VerifyDeadline(unittest.TestCase):
    """A simulated clock: sleep advances it, each failed attempt can move it on. The deadline is only checked
    after a failure, so these cases say nothing about how long a whole call may take."""

    def setUp(self):
        self.now = 100.0
        self.sleeps = []
        self.raised_at = []
        clock = SimpleNamespace(monotonic=lambda: self.now, sleep=self.sleep)
        p = patch.object(N, 'time', clock)
        p.start()
        self.addCleanup(p.stop)
        self.plan = {'unit': 'qf-native-verify.service'}
        self.s = SimpleNamespace(_inspect=Mock(return_value={'ActiveState': 'active'}), _verify_unit=Mock())

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        if len(self.sleeps) > 50:
            raise Runaway
        self.now += seconds

    def attempts(self, *steps):
        """Each step is (clock after the attempt, error or result)."""
        steps = list(steps)

        def verify(row, plan):
            at, outcome = steps.pop(0)
            if at is not None:
                self.now = at
            if isinstance(outcome, BaseException):
                raise outcome
            return outcome
        self.s._verify_unit.side_effect = verify

    def wait(self):
        return N.NativeSupervisor._wait_for_verified_unit(self.s, self.plan)

    def test_a_failure_just_before_the_deadline_waits_once_more(self):
        errors = [ContractError('a'), ContractError('b'), ContractError('c')]
        self.attempts((None, errors[0]), (109.75, errors[1]), (None, errors[2]))
        with self.assertRaises(ContractError) as caught:
            self.wait()
        self.assertIs(caught.exception, errors[2])
        self.assertEqual(self.sleeps, [.25, .25])
        self.assertEqual(self.now, 110.0)

    def test_a_failure_exactly_at_the_deadline_is_raised(self):
        last = ContractError('last')
        self.attempts((None, ContractError('first')), (110.0, last))
        with self.assertRaises(ContractError) as caught:
            self.wait()
        self.assertIs(caught.exception, last)
        self.assertEqual(self.sleeps, [.25])

    def test_one_last_wait_can_end_past_the_deadline(self):
        last = ContractError('last')
        self.attempts((None, ContractError('first')), (109.99, ContractError('second')), (None, last))
        with self.assertRaises(ContractError) as caught:
            self.wait()
        self.assertIs(caught.exception, last)
        self.assertEqual(self.sleeps, [.25, .25])
        self.assertAlmostEqual(self.now, 110.24)

    def test_a_success_after_the_deadline_is_still_returned(self):
        self.attempts((None, ContractError('first')), (109.99, ContractError('second')), (None, {'verified': 5}))
        self.assertEqual(self.wait(), {'verified': 5})
        self.assertAlmostEqual(self.now, 110.24)

    def test_the_deadline_is_ten_seconds_from_the_first_reading(self):
        self.now = 50.0
        last = ContractError('last')
        self.attempts((None, ContractError('first')), (59.99, ContractError('second')), (None, last))
        with self.assertRaises(ContractError) as caught:
            self.wait()
        self.assertIs(caught.exception, last)
        self.assertEqual(self.sleeps, [.25, .25])


if __name__ == '__main__':
    unittest.main()
