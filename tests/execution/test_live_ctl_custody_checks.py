"""qf-live custody checks: the intake process isolation, request identities, and the read-only admission ledgers."""
from contextlib import contextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from executor import live_ctl as L

NOW = datetime(2026, 12, 16, 3, 0, 0, tzinfo=timezone.utc)
SOURCE = 'c' * 40
DIGEST = '1' * 64
PIN = '2' * 64
SHOW = ('/usr/bin/systemctl', 'show', 'cloud-hub-api-tls.service', '--property=MainPID', '--value')


class Stat:
    def __init__(self, dev, ino, mode):
        self.st_dev, self.st_ino, self.st_mode = dev, ino, mode


class Custody(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name).resolve() / 'receipts'
        self.directory.mkdir()
        self.pids = [b'1234\n', b'1234\n']
        self.calls = []

        def run(argv):
            self.calls.append(tuple(argv))
            return SimpleNamespace(stdout=self.pids.pop(0))
        self.c = L.Controller(Path(temp.name), clock=lambda: NOW, run=run, reader_factory=object)
        self.status = 'Name:\tpython\nCapEff:\t0000000000000000\nCapBnd:\t0000000000000000\nNoNewPrivs:\t1\nSeccomp:\t2\nOther:\tx\n'
        host = self.directory.stat()
        self.stats = {'/proc': Stat(5, 1, 0o40555),
                      '/proc/1234/root/proc': Stat(9, 1, 0o40000),
                      '/proc/1234/root' + str(self.directory): Stat(9, 2, 0o40000)}
        self.host_directory = (host.st_dev, host.st_ino)
        real_text, real_stat = Path.read_text, Path.stat

        def read_text(path, *a, **k):
            if str(path) == '/proc/1234/status':
                return self.status
            if str(path).startswith('/proc/'):
                raise FileNotFoundError(str(path))
            return real_text(path, *a, **k)

        def fake_stat(path, *a, **k):
            if str(path) in self.stats:
                return self.stats[str(path)]
            if str(path).startswith('/proc'):
                raise FileNotFoundError(str(path))
            return real_stat(path, *a, **k)
        for name, value in (('read_text', read_text), ('stat', fake_stat)):
            p = patch.object(Path, name, value)
            p.start()
            self.addCleanup(p.stop)

    def refused(self, reason):
        with self.assertRaises(ValueError) as caught:
            self.c.holdout_custody_ready(self.directory)
        self.assertEqual(str(caught.exception), 'qf_live_' + reason)

    def test_an_isolated_unchanged_intake_process_is_ready(self):
        self.assertIsNone(self.c.holdout_custody_ready(self.directory))
        self.assertEqual(self.calls, [SHOW, SHOW])

    def test_the_intake_must_be_running_with_a_real_pid(self):
        for pid in (b'0\n', b'1\n', b'\n', b'-5\n', b'12a\n', '١٢٣'.encode()):
            with self.subTest(pid=pid):
                self.pids = [pid, pid]
                self.calls.clear()
                self.refused('holdout_intake_not_running')
                self.assertEqual(self.calls, [SHOW])

    def test_the_intake_has_no_capabilities_and_a_seccomp_filter(self):
        good = self.status
        for old, new in (('CapEff:\t0000000000000000', 'CapEff:\t0000000000000001'),
                         ('CapBnd:\t0000000000000000', 'CapBnd:\t000001ffffffffff'),
                         ('NoNewPrivs:\t1', 'NoNewPrivs:\t0'), ('Seccomp:\t2', 'Seccomp:\t1'),
                         ('Seccomp:\t2\n', ''), ('CapEff:\t0000000000000000\n', '')):
            with self.subTest(new=new):
                self.status = good.replace(old, new)
                self.pids = [b'1234\n', b'1234\n']
                self.refused('holdout_intake_isolation_missing')
        self.status = good + 'CapPrm:\t0000003fffffffff\n'
        self.pids = [b'1234\n', b'1234\n']
        self.c.holdout_custody_ready(self.directory)

    def test_proc_and_the_custody_directory_are_masked_inside_the_intake(self):
        for key, value in (('/proc/1234/root/proc', Stat(9, 1, 0o40500)),
                           ('/proc/1234/root/proc', Stat(5, 1, 0o40000)),
                           ('/proc/1234/root' + str(self.directory), Stat(9, 2, 0o40001)),
                           ('/proc/1234/root' + str(self.directory), Stat(*self.host_directory, 0o40000))):
            with self.subTest(key=key, value=vars(value)):
                saved = self.stats[key]
                self.stats[key] = value
                self.pids = [b'1234\n', b'1234\n']
                self.refused('holdout_intake_custody_visible')
                self.stats[key] = saved
        self.stats['/proc/1234/root/proc'] = Stat(5, 2, 0o40000)
        self.pids = [b'1234\n', b'1234\n']
        self.c.holdout_custody_ready(self.directory)

    def test_the_intake_must_be_the_same_process_after_the_checks(self):
        self.pids = [b'1234\n', b'1235\n']
        self.refused('holdout_intake_changed')


class Identities(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.c = L.Controller(Path(temp.name), clock=lambda: NOW, reader_factory=object)
        self.log = []
        test = self

        class Consumer:
            directory = Path('/ledger/research_live_consumer_v1')

            def live_entry_receipt_path(self, digest):
                return self.directory / 'live_entry_receipts' / digest / 'receipt.json'

            def publish_live_holdout(self, digest, profile, *, now, evaluation_sha256, kind):
                test.log.append(('publish_holdout', digest, profile, now, evaluation_sha256, kind))
                return 'h' * 64

            def register_live_holdout(self, freeze, *, source, clock, kind):
                test.log.append(('register_holdout', freeze, source, clock(), kind))
                return 'r' * 64

            def register_live_probe(self, plan, *, clock, source):
                test.log.append(('register_probe', plan, clock(), source))
                return 'p' * 64

            def publish_live_probe(self, digest, profile, *, now, plan_sha256):
                test.log.append(('publish_probe', digest, profile, now, plan_sha256))
                return 'q' * 64

        @contextmanager
        def publisher(controller, source, kind, required):
            test.log.append(('publisher', source, kind, frozenset(required)))
            yield Consumer(), Path('/release/live-profile.json')
        for name, value in (('_admission_publisher', publisher),
                            ('holdout_custody_ready', lambda controller, directory: test.log.append(('custody', directory)))):
            p = patch.object(L.Controller, name, value)
            p.start()
            self.addCleanup(p.stop)

    def refused(self, reason, call, *args, **kwargs):
        with self.assertRaises(ValueError) as caught:
            call(*args, **kwargs)
        self.assertEqual(str(caught.exception), 'qf_live_' + reason)
        self.assertEqual(self.log, [])

    def test_identities_are_checked_before_any_publisher_is_opened(self):
        bad_source, bad_hash = ('C' * 40, 'c' * 39, 'c' * 41), ('F' * 64, 'f' * 63, 'f' * 65, '')
        for source in bad_source:
            self.refused('holdout_receipt_identity', self.c.holdout_receipt, source, DIGEST, PIN)
            self.refused('holdout_registration_identity', self.c.register_holdout, source, PIN)
            self.refused('probe_custody_identity', self.c.cost_probe, source, PIN)
        for value in bad_hash:
            self.refused('holdout_receipt_identity', self.c.holdout_receipt, SOURCE, value, PIN)
            self.refused('holdout_receipt_identity', self.c.holdout_receipt, SOURCE, DIGEST, value)
            self.refused('holdout_registration_identity', self.c.register_holdout, SOURCE, value)
            self.refused('probe_custody_identity', self.c.cost_probe, SOURCE, value)
            self.refused('probe_custody_identity', self.c.cost_probe, SOURCE, PIN, digest=value)

    def test_a_holdout_receipt_checks_custody_for_its_receipt_directory(self):
        self.assertEqual(self.c.holdout_receipt(SOURCE, DIGEST, PIN), {
            'state': 'CUSTODIED_HOLDOUT_RECEIPT_PUBLISHED', 'package_sha256': DIGEST, 'receipt_sha256': 'h' * 64})
        self.assertEqual(self.log, [
            ('publisher', SOURCE, 'holdout', frozenset()),
            ('custody', Path('/ledger/research_live_consumer_v1/live_entry_receipts') / DIGEST),
            ('publish_holdout', DIGEST, Path('/release/live-profile.json'), NOW, PIN, L.HOLDOUT)])
        self.log.clear()
        self.assertEqual(self.c.holdout_receipt(SOURCE, DIGEST, PIN, kind=L.DEVELOPMENT)['state'],
                         'CUSTODIED_DEVELOPMENT_RECEIPT_PUBLISHED')
        self.assertEqual(self.log[-1][-1], L.DEVELOPMENT)

    def test_a_holdout_registration_checks_custody_for_the_receipt_root(self):
        self.assertEqual(self.c.register_holdout(SOURCE, PIN), {
            'state': 'CUSTODIED_HOLDOUT_REGISTERED', 'freeze_sha256': PIN, 'registration_sha256': 'r' * 64})
        self.assertEqual(self.log, [('publisher', SOURCE, 'holdout', frozenset()),
                                    ('custody', Path('/ledger/research_live_consumer_v1/live_entry_receipts')),
                                    ('register_holdout', PIN, SOURCE, NOW, L.HOLDOUT)])
        self.log.clear()
        self.assertEqual(self.c.register_holdout(SOURCE, PIN, kind=L.DEVELOPMENT)['state'], 'CUSTODIED_DEVELOPMENT_REGISTERED')
        self.assertEqual(self.log[-1][-1], L.DEVELOPMENT)

    def test_a_cost_probe_registers_without_a_package_and_publishes_with_one(self):
        required = frozenset({'producer/contract_v1.py', 'producer/cost_quote_window_v2.py', 'executor/intake_v1.py',
                              'executor/native_prepare_profile.py'})
        self.assertEqual(self.c.cost_probe(SOURCE, PIN), {
            'state': 'CUSTODIED_PROBE_REGISTERED', 'plan_sha256': PIN, 'registration_sha256': 'p' * 64})
        self.assertEqual(self.log, [('publisher', SOURCE, 'probe', required),
                                    ('custody', Path('/ledger/research_live_consumer_v1/live_entry_receipts')),
                                    ('register_probe', PIN, NOW, SOURCE)])
        self.log.clear()
        self.assertEqual(self.c.cost_probe(SOURCE, PIN, digest=DIGEST), {
            'state': 'CUSTODIED_PROBE_RECEIPT_PUBLISHED', 'package_sha256': DIGEST, 'receipt_sha256': 'q' * 64})
        self.assertEqual(self.log[-1], ('publish_probe', DIGEST, Path('/release/live-profile.json'), NOW, PIN))


class AdmissionLedgers(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.c = L.Controller(self.root, clock=lambda: NOW, reader_factory=object)
        self.release = self.root / '06_services/research-executor-v1/releases' / SOURCE
        self.release.mkdir(parents=True)
        ledgers = self.root / '14_ledgers'
        (ledgers / 'research_intake_v1').mkdir(parents=True)
        (ledgers / 'research_live_consumer_v1').mkdir()
        self.intake = ledgers / 'research_intake_v1/intake.sqlite3'
        self.consumer = ledgers / 'research_live_consumer_v1/consumer.sqlite3'
        for path, table in ((self.intake, 'intake_rows'), (self.consumer, 'consumer_rows')):
            with sqlite3.connect(path) as c:
                c.execute('CREATE TABLE %s(x)' % table)
            os.chmod(path, 0o644)
        self.root_owned = {self.intake, self.consumer}
        self.manifest = {'source_commit': SOURCE, 'files': {name: 'x' for name in (
            'executor/live_ctl.py', 'executor/freqtrade_consumer.py', 'executor/live_first_entry_v1.py',
            'executor/engineering_source_v1.py', 'live-profile.json')}}
        real_lstat = Path.lstat

        def lstat(path):
            st = real_lstat(path)
            values = list(st)
            values[4] = 0 if path in self.root_owned else 1000
            return os.stat_result(values + [st.st_atime, st.st_mtime, st.st_ctime])

        @contextmanager
        def nothing(root):
            yield
        for target, name, value in ((Path, 'lstat', lstat), (L, 'selection_lock', nothing),
                                    (L, 'read_fixed', lambda path, owner, limit=None: self.manifest),
                                    (L, '__file__', str(self.release / 'executor/live_ctl.py')),
                                    (L.Controller, 'deployment', lambda controller: {
                                        'source_commit': SOURCE, 'release_root': str(self.release)})):
            p = patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def open(self):
        return self.c._admission_publisher(SOURCE, 'holdout', set())

    def refused(self):
        with self.assertRaises(ValueError) as caught:
            with self.open():
                self.fail('entered')
        self.assertEqual(str(caught.exception), 'qf_live_holdout_publisher_ledger_boundary')

    def test_both_ledgers_open_read_only(self):
        with self.open() as (consumer, profile):
            self.assertEqual(profile, self.release / 'live-profile.json')
            self.assertEqual(consumer.directory, self.root / '14_ledgers/research_live_consumer_v1')
            self.assertEqual(consumer.db, self.consumer)
            self.assertEqual(consumer.intake.db, self.intake)
            self.assertEqual(consumer.intake.directory, self.intake.parent)
            for connection, table in ((consumer.connect(), 'consumer_rows'), (consumer.intake.connect(), 'intake_rows')):
                with self.subTest(table=table):
                    try:
                        connection.execute('SELECT * FROM %s' % table).fetchall()
                        with self.assertRaises(sqlite3.OperationalError):
                            connection.execute('INSERT INTO %s VALUES(1)' % table)
                    finally:
                        connection.close()

    def test_each_ledger_must_be_a_protected_plain_file(self):
        for database in (self.intake, self.consumer):
            with self.subTest(database=database.name, case='owner'):
                self.root_owned.discard(database)
                self.refused()
                self.root_owned.add(database)
            for mode in (0o664, 0o646):
                os.chmod(database, mode)
                with self.subTest(database=database.name, mode=oct(mode)):
                    self.refused()
            os.chmod(database, 0o644)
            os.link(database, self.root / 'extra')
            with self.subTest(database=database.name, case='links'):
                self.refused()
            os.unlink(self.root / 'extra')
        moved = self.root / 'moved'
        moved.mkdir()
        target = self.root / '14_ledgers/research_intake_v1'
        os.replace(target, moved / 'research_intake_v1')
        os.symlink(moved / 'research_intake_v1', target)
        self.refused()


if __name__ == '__main__':
    unittest.main()
