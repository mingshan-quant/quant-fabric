"""Live wire journal entry gate: entry_allowed and the owner entry switch it ends with. Every protected read, the
signed-net activation check, both entry deadlines and the clock are stand-ins; nothing here opens a database,
reads a real control file, or reaches a venue or order."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from stat import S_ISDIR
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from executor import account_native_client as AC, execution_environment as E, live_orders_v1 as L

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


class Gate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.owner = 4242
        owned = self.owner

        class OwnedPath(type(Path())):
            def stat(self, **kw):
                # One real stat, no is_dir(): on some Python versions is_dir() calls stat() and would recurse.
                result = super().stat(**kw)
                return SimpleNamespace(st_uid=owned) if S_ISDIR(result.st_mode) else result
        self.dir = OwnedPath(tmp.name)
        self.binding = {'run_id': 'run-1', 'account_gate_scope': {'source_commit': 'a' * 40},
                        'live_entry_admission': {'valid_until': 'x'}}
        self.journal = object.__new__(L.WireJournal)
        self.journal.entries_disabled = False
        self.journal.binding = self.binding
        self.journal.control_path = self.dir / 'entry_gate.json'
        self.files = {'entry_gate.json': {}, 'owner_live_switch.json': {
            'enabled': True, 'run_id': 'run-1', 'source_commit': 'a' * 40}}
        self.reads = []
        self.deadline = NOW + timedelta(seconds=1)
        self.net_deadline = NOW + timedelta(seconds=1)
        self.net = False
        self.calls = []

        def read_fixed(path, owner, limit=None):
            self.reads.append((Path(path).name, owner, limit))
            value = self.files[Path(path).name]
            if isinstance(value, BaseException):
                raise value
            return value

        def net_activation(path, owner, binding):
            self.calls.append(('activation', Path(path), owner))
            if isinstance(self.net, BaseException):
                raise self.net
            return self.net

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return NOW
        for target, name, value in (
                (AC, 'read_fixed', read_fixed), (AC, 'net_activation_enabled', net_activation),
                (E, 'entry_deadline', lambda binding: self.calls.append(('deadline', binding)) or self.deadline),
                (AC, 'net_entry_deadline', lambda binding, control, path, owner:
                    self.calls.append(('net_deadline', binding, control, path, owner)) or self.net_deadline),
                (L, 'datetime', Clock)):
            p = patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)


class OwnerEntryAllowed(Gate):
    def allowed(self, **kw):
        return self.journal._owner_entry_allowed(self.owner, **kw)

    def test_armed_owner_switch_before_admission_deadline_allows(self):
        self.assertIs(self.allowed(), True)
        self.assertEqual(self.calls, [('deadline', self.binding)])
        self.assertEqual(self.reads, [('owner_live_switch.json', self.owner, None)])

    def test_disabled_entries_read_nothing(self):
        self.journal.entries_disabled = True
        self.assertIs(self.allowed(), False)
        self.assertEqual((self.reads, self.calls), ([], []))

    def test_admission_deadline_reached_refuses(self):
        self.deadline = NOW
        self.assertIs(self.allowed(), False)
        self.assertEqual(self.reads, [])

    def test_without_admission_the_deadline_is_not_consulted(self):
        del self.binding['live_entry_admission']
        self.deadline = NOW - timedelta(days=1)
        self.assertIs(self.allowed(), True)
        self.assertEqual(self.calls, [])

    def test_given_control_uses_the_net_deadline(self):
        control = {'fixture': 'control'}
        self.deadline = NOW - timedelta(days=1)
        self.assertIs(self.allowed(control=control, now=NOW), True)
        self.assertEqual(self.calls, [('net_deadline', self.binding, control, self.journal.control_path, self.owner)])

    def test_net_deadline_reached_refuses(self):
        self.net_deadline = NOW
        self.assertIs(self.allowed(control={}, now=NOW), False)
        self.assertEqual(self.reads, [])
        self.net_deadline = NOW - timedelta(microseconds=1)
        self.assertIs(self.allowed(control={}, now=NOW), False)

    def test_given_control_uses_the_given_time_not_the_clock(self):
        self.net_deadline = NOW + timedelta(hours=1)
        self.assertIs(self.allowed(control={}, now=NOW + timedelta(hours=1)), False)
        self.assertIs(self.allowed(control={}, now=NOW + timedelta(minutes=59)), True)

    def test_owner_switch_must_be_enabled_for_this_run_and_commit(self):
        for change in ({'enabled': 1}, {'enabled': 'true'}, {'enabled': False}, {'run_id': 'run-2'},
                       {'source_commit': 'b' * 40}):
            switch = dict(self.files['owner_live_switch.json'], **change)
            with patch.dict(self.files, {'owner_live_switch.json': switch}):
                self.assertIs(self.allowed(), False, change)
        for key in ('enabled', 'run_id', 'source_commit'):
            switch = dict(self.files['owner_live_switch.json'])
            del switch[key]
            with patch.dict(self.files, {'owner_live_switch.json': switch}):
                self.assertIs(self.allowed(), False, key)


class EntryAllowed(Gate):
    def test_quiet_control_and_armed_switch_allow(self):
        self.assertIs(self.journal.entry_allowed(), True)
        self.assertEqual(self.reads, [('entry_gate.json', self.owner, 50_000),
                                      ('owner_live_switch.json', self.owner, None)])
        self.assertEqual(self.calls[0], ('activation', self.journal.control_path, self.owner))

    def test_disabled_entries_read_nothing(self):
        self.journal.entries_disabled = True
        self.assertIs(self.journal.entry_allowed(), False)
        self.assertEqual((self.reads, self.calls), ([], []))

    def test_signed_net_execution_stops_ordinary_entries(self):
        self.files['entry_gate.json'] = {'live_rule_execution': 'SIGNED_NET_TARGET_V1'}
        self.assertIs(self.journal.entry_allowed(), False)
        self.assertNotIn('owner_live_switch.json', [r[0] for r in self.reads])

    def test_net_activation_stops_ordinary_entries(self):
        self.net = True
        self.assertIs(self.journal.entry_allowed(), False)
        self.assertNotIn('owner_live_switch.json', [r[0] for r in self.reads])

    def test_other_rule_execution_value_does_not_stop(self):
        self.files['entry_gate.json'] = {'live_rule_execution': 'OTHER'}
        self.assertIs(self.journal.entry_allowed(), True)

    def test_due_retirement_stops_entries(self):
        for at in ('2026-12-01T12:00:00Z', '2026-12-01T11:59:59Z'):
            self.files['entry_gate.json'] = {'live_retirement': {'execute_at': at}}
            self.assertIs(self.journal.entry_allowed(), False, at)

    def test_future_or_non_object_retirement_does_not_stop(self):
        for plan in ({'execute_at': '2026-12-01T12:00:01Z'}, ['execute_at'], 'later', None):
            self.files['entry_gate.json'] = {'live_retirement': plan}
            self.assertIs(self.journal.entry_allowed(), True, plan)

    def test_unreadable_or_malformed_control_refuses(self):
        cases = ({'entry_gate.json': OSError('fixture')}, {'entry_gate.json': ValueError('fixture')},
                 {'entry_gate.json': {'live_retirement': {}}},
                 {'entry_gate.json': {'live_retirement': {'execute_at': 7}}},
                 {'entry_gate.json': {'live_retirement': {'execute_at': '2026-12-01T12:00:00'}}},
                 {'owner_live_switch.json': FileNotFoundError('fixture')},
                 {'entry_gate.json': ['not', 'object']})
        for files in cases:
            with patch.dict(self.files, files):
                self.assertIs(self.journal.entry_allowed(), False, files)

    def test_activation_failure_refuses(self):
        for error in (ValueError('fixture'), KeyError('fixture'), TypeError('fixture'), AttributeError('fixture')):
            self.net = error
            self.assertIs(self.journal.entry_allowed(), False)

    def test_other_failures_are_not_hidden(self):
        self.net = RuntimeError('fixture')
        with self.assertRaises(RuntimeError):
            self.journal.entry_allowed()

    def test_owner_is_the_control_directory_owner(self):
        self.journal.control_path = self.dir / 'missing' / 'entry_gate.json'
        self.assertIs(self.journal.entry_allowed(), False)
        self.assertEqual(self.reads, [])


if __name__ == '__main__':
    unittest.main()
