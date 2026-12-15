"""The daily bridge reads only protected control and the held worker lock.

read_protected reads a control file only under a resolved absolute parent,
from a regular file of the owner with one link, writable by nobody else and
within the size limit, without following a link and with no repeated key
or non-finite number. validate_command takes only the exact schema with a
hexadecimal id, issued no later than now, naming the next future slot from
its issue time (never before the window opens) and, when enabled, a slot
before the window closes. WorkerLease accepts only the already held lock
of this process and thread, opened from a regular file with one link at
its own resolved path, and refuses when the path later names another file.
Synthetic files only; no key, network or order.
"""
from datetime import timedelta
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import fcntl
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from executor.daily_native_bridge import WorkerLease, read_protected, validate_command  # noqa: E402
from executor.daily_native_ctl import command  # noqa: E402
from executor.daily_probe_ctl import Blocked, stamp, utc  # noqa: E402


class Temporary(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.dir = Path(temporary.name).resolve()

    def refused(self, why, call):
        with self.assertRaisesRegex(Blocked, why):
            call()


class ProtectedControl(Temporary):
    def file(self, name, text='{"a":1}', mode=0o600):
        path = self.dir / name
        path.write_text(text)
        path.chmod(mode)
        return path

    def read(self, path, **kw):
        return read_protected(path, owner=os.getuid(), **kw)

    def test_owner_file_is_read(self):
        for mode in (0o600, 0o400, 0o644, 0o444):
            with self.subTest(oct(mode)):
                self.assertEqual(self.read(self.file(f'm{mode:o}.json', mode=mode)), {'a': 1})

    def test_parent_must_be_absolute_and_resolved(self):
        self.file('c.json')
        (self.dir / 'via').symlink_to(self.dir)
        relative = Path(os.path.relpath(self.dir / 'c.json'))
        for name, path in {'relative path': relative, 'parent through a link': self.dir / 'via' / 'c.json',
                           'dot dot in the parent': self.dir / 'sub' / '..' / 'c.json'}.items():
            with self.subTest(name):
                (self.dir / 'sub').mkdir(exist_ok=True)
                self.refused('physical_control_parent', lambda: self.read(path))

    def test_link_is_not_followed(self):
        (self.dir / 'link.json').symlink_to(self.file('c.json'))
        with self.assertRaises(OSError):
            self.read(self.dir / 'link.json')

    def test_only_a_private_regular_file_of_the_owner_within_the_limit(self):
        os.mkfifo(self.dir / 'fifo.json', 0o600)
        linked = self.file('linked.json')
        os.link(linked, self.dir / 'second.json')
        cases = {
            'fifo': (self.dir / 'fifo.json', os.getuid(), 16384),
            'two links': (linked, os.getuid(), 16384),
            'group writable': (self.file('g.json', mode=0o620), os.getuid(), 16384),
            'others writable': (self.file('o.json', mode=0o602), os.getuid(), 16384),
            'other owner': (self.file('u.json'), os.getuid() + 1, 16384),
            'one byte over the limit': (self.file('big.json', '{"a":12}'), os.getuid(), 7),
        }
        for name, (path, owner, limit) in cases.items():
            with self.subTest(name):
                self.refused('protected_control_file', lambda: read_protected(path, owner=owner, limit=limit))
        self.assertEqual(read_protected(self.file('fit.json', '{"a":12}'), owner=os.getuid(), limit=8), {'a': 12})

    def test_keys_are_unique_and_numbers_finite(self):
        for name, text in {'top level': '{"a":1,"a":2}', 'nested': '{"a":{"b":1,"b":1}}'}.items():
            with self.subTest(name):
                self.refused('duplicate_control_key', lambda: self.read(self.file('d.json', text)))
        for word in ('NaN', 'Infinity', '-Infinity'):
            with self.subTest(word):
                self.refused('nonfinite_control', lambda: self.read(self.file('n.json', '{"a":%s}' % word)))
        self.assertEqual(self.read(self.file('ok.json', '{"a":{"b":1},"b":{"a":1}}')), {'a': {'b': 1}, 'b': {'a': 1}})


class Command(unittest.TestCase):
    def setUp(self):
        config = json.loads((ROOT / 'tests/fixtures/r40_native_daily.TEST.json').read_text())
        config['window'].update(first_date_jst='2026-11-10', last_date_jst='2026-11-16',
                                valid_from='2026-11-10T00:00:00Z', valid_until='2026-11-17T00:00:00Z')
        self.config = config
        self.now = utc('2026-11-12T03:00:00Z')

    def refused(self, why, value, now=None):
        with self.assertRaisesRegex(Blocked, why):
            validate_command(value, self.config, now or self.now)

    def test_command_has_exactly_its_fields(self):
        value = command(self.config, True, self.now)
        self.assertEqual(validate_command(value, self.config, self.now), value)
        cases = {
            'not a dict': list(value.items()),
            'missing field': {k: v for k, v in value.items() if k != 'writer_id'},
            'extra field': dict(value, note='x'),
            'schema as text': dict(value, schema_version='1'),
            'schema as true': dict(value, schema_version=True),
            'schema two': dict(value, schema_version=2),
            'enabled as one': dict(value, enabled=1),
            # A generated id may hold only digits, so its upper case can equal it.
            'id in upper case': dict(value, command_id='A' + '0' * 31),
            'id of 31': dict(value, command_id=value['command_id'][:31]),
            'id of 33': dict(value, command_id=value['command_id'] + 'a'),
            'id not text': dict(value, command_id=7),
        }
        for name, edited in cases.items():
            with self.subTest(name):
                self.refused('daily_command_fields', edited)

    def test_command_names_this_config(self):
        value = command(self.config, True, self.now)
        for key, other in {'mode': 'LIVE', 'config_sha256': '0' * 64, 'account_id': 'OTHER',
                           'writer_id': 'other-writer', 'native_run_id': 'OTHER_RUN'}.items():
            with self.subTest(key):
                self.refused('daily_command_identity', dict(value, **{key: other}))

    def test_command_is_not_from_the_future(self):
        value = command(self.config, True, self.now)
        self.refused('future_daily_command', value, self.now - timedelta(microseconds=1))
        self.assertEqual(validate_command(value, self.config, self.now)['issued_at'], stamp(self.now))

    def test_next_slot_is_the_first_after_issue_inside_the_window(self):
        enabled = command(self.config, True, self.now)
        self.assertEqual(enabled['next_slot'], '2026-11-13T00:00:00Z')
        for name, slot in {'a day later': '2026-11-14T00:00:00Z', 'the issue day': '2026-11-12T00:00:00Z',
                           'none': None}.items():
            with self.subTest(name):
                self.refused('next_future_slot_only', dict(enabled, next_slot=slot))
        early = command(self.config, True, utc('2026-11-01T00:00:00Z'))
        self.assertEqual(early['next_slot'], '2026-11-10T00:00:00Z')
        validate_command(early, self.config, self.now)
        self.refused('next_future_slot_only', dict(early, next_slot='2026-11-02T00:00:00Z'))
        disabled = command(self.config, False, self.now)
        self.assertIsNone(validate_command(disabled, self.config, self.now)['next_slot'])
        self.refused('next_future_slot_only', dict(disabled, next_slot=enabled['next_slot']))

    def test_enabled_slot_must_open_before_the_window_closes(self):
        last = utc('2026-11-15T23:59:59Z')
        value = command(self.config, True, last)
        self.assertEqual(value['next_slot'], '2026-11-16T00:00:00Z')
        validate_command(value, self.config, last)
        closing = dict(value, issued_at='2026-11-16T00:00:00Z', next_slot='2026-11-17T00:00:00Z')
        self.refused('daily_command_window_expired', closing, utc('2026-11-16T00:00:00Z'))
        disabled = dict(command(self.config, False, last), issued_at='2026-11-20T00:00:00Z')
        validate_command(disabled, self.config, utc('2026-11-20T00:00:00Z'))


class Lease(Temporary):
    def held(self, name='worker.lock'):
        path = self.dir / name
        stream = open(path, 'a')
        self.addCleanup(stream.close)
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return stream, path

    def test_held_lock_of_this_thread_is_accepted(self):
        stream, path = self.held()
        lease = WorkerLease(stream, path)
        lease.verify()

    def test_lock_file_must_be_regular_with_one_link(self):
        stream, path = self.held()
        os.link(path, self.dir / 'second.lock')
        self.refused('native_worker_lock_file', lambda: WorkerLease(stream, path))
        os.unlink(self.dir / 'second.lock')
        lease = WorkerLease(stream, path)
        os.link(path, self.dir / 'third.lock')
        self.refused('native_worker_lock_file', lease.verify)

    def test_lock_path_must_be_the_file_itself(self):
        stream, path = self.held()
        (self.dir / 'link.lock').symlink_to(path)
        (self.dir / 'via').symlink_to(self.dir)
        (self.dir / 'other.lock').write_text('')
        cases = {
            'symbolic link': self.dir / 'link.lock',
            'parent through a link': self.dir / 'via' / 'worker.lock',
            'another file': self.dir / 'other.lock',
        }
        for name, other in cases.items():
            with self.subTest(name):
                self.refused('native_worker_lock_path', lambda: WorkerLease(stream, other))

    def test_lock_path_replaced_later_is_refused(self):
        stream, path = self.held()
        lease = WorkerLease(stream, path)
        os.rename(path, self.dir / 'moved.lock')
        path.write_text('')
        self.refused('native_worker_lock_path', lease.verify)
        # Replaced in place, the held file has no link left at all.
        replacement = self.dir / 'replacement.lock'
        replacement.write_text('')
        os.rename(self.dir / 'moved.lock', path)
        lease.verify()
        os.replace(replacement, path)
        self.refused('native_worker_lock_file', lease.verify)

    def test_lock_must_be_held_and_checked_on_its_own_thread(self):
        path = self.dir / 'free.lock'
        stream = open(path, 'a')
        self.addCleanup(stream.close)
        self.refused('original_worker_lock_not_held', lambda: WorkerLease(stream, path))
        held, held_path = self.held()
        lease = WorkerLease(held, held_path)
        errors = []

        def other():
            try:
                lease.verify()
            except Blocked as error:
                errors.append(str(error))
        thread = threading.Thread(target=other)
        thread.start()
        thread.join()
        self.assertEqual(errors, ['original_worker_thread_required'])


if __name__ == '__main__':
    unittest.main()
