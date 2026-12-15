"""Binding tests for live rule input staging and publication.

Rule inputs are staged only under the account owner's protected control
directory, written once and never silently replaced, and a publication is
recorded only for the running writer, only for the latest byte-exact
revision, and never backwards.
"""
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import executor.live_account_v1 as L  # noqa: E402
from executor.account_gate_v1 import digest, encoded, stamp  # noqa: E402
from producer.contract_v1 import ContractError  # noqa: E402

NOW = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)
RUN, PACKAGE = 'r', 'w' * 64


def root_at(base, owner=None):
    root = L.LiveAccountRoot.__new__(L.LiveAccountRoot)
    root.base = Path(base)
    root.owner = os.geteuid() if owner is None else owner
    return root


class StageRuleInputFile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve() / 'base'
        self.control = self.base / 'control'
        self.control.mkdir(parents=True, mode=0o755)
        os.chmod(self.control, 0o755)

    def stage(self, raw=b'data', *, root=None, sub='rule-sources', name='x.blob', maximum=100):
        (root or root_at(self.base))._stage_rule_input_file(sub, name, raw, maximum)

    def test_first_stage_writes_protected_file_and_repeat_is_idempotent(self):
        self.stage(b'data')
        path = self.control / 'rule-sources' / 'x.blob'
        self.assertEqual(path.read_bytes(), b'data')
        self.assertEqual(path.stat().st_mode & 0o777, 0o644)
        self.assertFalse((self.control / 'rule-sources').stat().st_mode & 0o022)
        self.stage(b'data')
        self.assertEqual(path.read_bytes(), b'data')

    def test_changed_content_is_never_replaced(self):
        self.stage(b'data')
        with self.assertRaisesRegex(ContractError, 'live_rule_publication_content_changed'):
            self.stage(b'other')
        self.assertEqual((self.control / 'rule-sources' / 'x.blob').read_bytes(), b'data')

    def test_unprotected_control_directory_rejected(self):
        for name, mode in (('group_writable', 0o775), ('world_writable', 0o757)):
            with self.subTest(name=name):
                os.chmod(self.control, mode)
                with self.assertRaisesRegex(ContractError, 'live_rule_publication_directory'):
                    self.stage()
                os.chmod(self.control, 0o755)
        with self.subTest(name='other_owner'):
            with self.assertRaisesRegex(ContractError, 'live_rule_publication_directory'):
                self.stage(root=root_at(self.base, os.geteuid() + 1))
        self.assertFalse((self.control / 'rule-sources').exists())

    def test_control_must_be_a_real_directory_on_a_physical_path(self):
        real = self.base
        with self.subTest(name='control_is_file'):
            os.rmdir(self.control)
            self.control.write_bytes(b'')
            with self.assertRaisesRegex(ContractError, 'live_rule_publication_directory'):
                self.stage()
            self.control.unlink()
        with self.subTest(name='control_is_symlink'):
            target = real / 'elsewhere'
            target.mkdir(mode=0o755)
            os.chmod(target, 0o755)
            self.control.symlink_to(target)
            with self.assertRaisesRegex(ContractError, 'live_rule_publication_directory'):
                self.stage()
            self.control.unlink()
        with self.subTest(name='ancestor_is_symlink'):
            self.control.mkdir(mode=0o755)
            os.chmod(self.control, 0o755)
            link = real.parent / 'alias'
            link.symlink_to(real)
            with self.assertRaisesRegex(ContractError, 'live_rule_publication_directory'):
                self.stage(root=root_at(link))

    def test_unprotected_or_redirected_subdirectory_rejected(self):
        sub = self.control / 'rule-sources'
        with self.subTest(name='group_writable'):
            sub.mkdir()
            os.chmod(sub, 0o775)
            with self.assertRaisesRegex(ContractError, 'live_rule_publication_directory'):
                self.stage()
            os.rmdir(sub)
        with self.subTest(name='world_writable'):
            sub.mkdir()
            os.chmod(sub, 0o757)
            with self.assertRaisesRegex(ContractError, 'live_rule_publication_directory'):
                self.stage()
            os.rmdir(sub)
        with self.subTest(name='file'):
            sub.write_bytes(b'')
            with self.assertRaisesRegex(ContractError, 'live_rule_publication_directory'):
                self.stage()
            sub.unlink()
        with self.subTest(name='symlink'):
            target = self.control / 'real'
            target.mkdir()
            os.chmod(target, 0o755)
            sub.symlink_to(target)
            with self.assertRaisesRegex(ContractError, 'live_rule_publication_directory'):
                self.stage()
            self.assertFalse((target / 'x.blob').exists())

    def test_stage_rule_sources_stages_each_distinct_pin_once(self):
        root = root_at(self.base)
        calls = []
        root._stage_rule_input_file = lambda *args: calls.append(args)
        root._stage_rule_sources([({}, {'a': b'1', 'b': b'2'}), ({}, {'b': b'2', 'c': b'3'})])
        self.assertEqual(sorted(calls), [('rule-sources', p + '.blob', d, L.RULE_SOURCE_BYTES)
                                         for p, d in (('a', b'1'), ('b', b'2'), ('c', b'3'))])


class PublishRuleInputs(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.executescript('''CREATE TABLE runs(digest,run_id,status);
            CREATE TABLE live_rule_revisions(scope,revision,revision_sha256,body);''')
        self.db.execute('INSERT INTO runs VALUES(?,?,?)', (PACKAGE, RUN, 'RUNNING'))
        self.control = {'run_id': RUN, 'package_sha256': PACKAGE, 'other': 1}
        self.body = {'revision': 2, 'writer_run_id': RUN, 'writer_package_sha256': PACKAGE, 'rules': []}
        self.staged = []
        self.entered = 0

    def revision(self, body=None):
        body = self.body if body is None else body
        return dict(body, revision_sha256=digest(body))

    def store(self, body=None, *, scope='S', pin=None, raw=None):
        body = self.body if body is None else body
        self.db.execute('INSERT INTO live_rule_revisions VALUES(?,?,?,?)',
                        (scope, body['revision'], digest(body) if pin is None else pin,
                         encoded(body) if raw is None else raw))

    def root(self):
        root = root_at('/base')
        root.record = {'run_id': RUN, 'package_sha256': PACKAGE}
        root.clock = lambda: NOW
        root._stage_rule_input_file = lambda *args: self.staged.append(args)

        @contextmanager
        def tx():
            self.entered += 1
            yield self.db
        root.gate = SimpleNamespace(scope='S', tx=tx)
        return root

    def publications(self):
        return self.db.execute('SELECT scope,run_id,revision,revision_sha256,published_at '
                               'FROM live_rule_publications ORDER BY rowid').fetchall()

    def test_first_publication_is_recorded_and_staged(self):
        self.store()
        revision = self.revision()
        result = self.root().publish_rule_inputs(dict(self.control), revision)
        pin = revision['revision_sha256']
        self.assertEqual(result, dict(self.control, live_rule_revision_sha256=pin))
        self.assertEqual(self.staged, [('rule-revisions', pin + '.json', encoded(self.body).encode(),
                                        L.LIVE_SOURCE_BYTES)])
        self.assertEqual(self.publications(), [('S', RUN, 2, pin, stamp(NOW))])

    def test_writer_identity_must_match(self):
        self.store()
        good = self.revision()
        cases = {
            # The revision follows the changed control, so only the record comparison differs.
            'control_run': (dict(self.control, run_id='x'), self.revision(dict(self.body, writer_run_id='x'))),
            'control_package': (dict(self.control, package_sha256='x' * 64),
                                self.revision(dict(self.body, writer_package_sha256='x' * 64))),
            'revision_run': (self.control, dict(good, writer_run_id='x')),
            'revision_package': (self.control, dict(good, writer_package_sha256='x' * 64)),
            'pin_not_string': (self.control, dict(good, revision_sha256=None)),
            'pin_not_hex': (self.control, dict(good, revision_sha256='Z' * 64)),
            'pin_short': (self.control, dict(good, revision_sha256=good['revision_sha256'][:-1])),
        }
        for name, (control, revision) in cases.items():
            with self.subTest(name=name):
                with self.assertRaisesRegex(ContractError, 'live_rule_publication_writer_changed'):
                    self.root().publish_rule_inputs(control, revision)
                # Rejected before the account book transaction is opened.
                self.assertEqual(self.entered, 0)
        self.assertEqual(self.staged, [])

    def test_writer_must_still_be_running(self):
        for name, row in (('stopped', (PACKAGE, RUN, 'STOPPED')), ('other_run', (PACKAGE, 'x', 'RUNNING')),
                          ('missing', None)):
            with self.subTest(name=name):
                self.setUp()
                self.db.execute('DELETE FROM runs')
                if row:
                    self.db.execute('INSERT INTO runs VALUES(?,?,?)', row)
                self.store()
                with self.assertRaisesRegex(ContractError, 'live_rule_publication_writer_changed'):
                    self.root().publish_rule_inputs(self.control, self.revision())

    def test_only_the_latest_byte_exact_revision_publishes(self):
        newer = dict(self.body, revision=3)
        cases = {
            'newer_exists': lambda: (self.store(), self.store(newer)),
            'raw_not_canonical': lambda: self.store(raw=encoded(self.body) + ' '),
            'row_pin_differs': lambda: self.store(pin='0' * 64),
            'missing': lambda: None,
        }
        for name, prepare in cases.items():
            with self.subTest(name=name):
                self.setUp()
                prepare()
                with self.assertRaisesRegex(ContractError, 'live_rule_publication_revision_changed'):
                    self.root().publish_rule_inputs(self.control, self.revision())
                self.assertEqual(self.staged, [])
        with self.subTest(name='digest_differs'):
            self.setUp()
            self.store(pin='0' * 64)
            revision = dict(self.body, revision_sha256='0' * 64)
            with self.assertRaisesRegex(ContractError, 'live_rule_publication_revision_changed'):
                self.root().publish_rule_inputs(self.control, revision)
        with self.subTest(name='other_scope_ignored'):
            self.setUp()
            self.store()
            self.store(newer, scope='T')
            self.root().publish_rule_inputs(self.control, self.revision())
            self.assertEqual(len(self.publications()), 1)

    def test_republish_and_regression(self):
        self.store()
        root = self.root()
        root.publish_rule_inputs(self.control, self.revision())
        root.publish_rule_inputs(self.control, self.revision())
        self.assertEqual(len(self.publications()), 1)
        older = dict(self.body, revision=1)
        self.db.execute('DELETE FROM live_rule_revisions')
        self.store(older)
        with self.assertRaisesRegex(ContractError, 'live_rule_publication_regressed'):
            root.publish_rule_inputs(self.control, self.revision(older))
        same = dict(self.body, rules=['changed'])
        self.db.execute('DELETE FROM live_rule_revisions')
        self.store(same)
        with self.assertRaisesRegex(ContractError, 'live_rule_publication_regressed'):
            root.publish_rule_inputs(self.control, self.revision(same))
        newer = dict(self.body, revision=3)
        self.store(newer)
        root.publish_rule_inputs(self.control, self.revision(newer))
        self.assertEqual([row[2] for row in self.publications()], [2, 3])

    def test_previous_publication_is_scoped_to_scope_and_run(self):
        self.db.execute('''CREATE TABLE live_rule_publications (scope TEXT NOT NULL, run_id TEXT NOT NULL,
            revision INTEGER NOT NULL, revision_sha256 TEXT NOT NULL, published_at TEXT NOT NULL,
            PRIMARY KEY(scope, run_id, revision))''')
        self.db.execute("INSERT INTO live_rule_publications VALUES('T',?,9,'x','t')", (RUN,))
        self.db.execute("INSERT INTO live_rule_publications VALUES('S','other',9,'x','t')")
        self.store()
        self.root().publish_rule_inputs(self.control, self.revision())
        self.assertIn(('S', RUN, 2, digest(self.body), stamp(NOW)), self.publications())


if __name__ == '__main__':
    unittest.main()
