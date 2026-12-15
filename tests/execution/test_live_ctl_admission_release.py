"""qf-live admission publisher: the release manifest scope, the single-source component release with its separate
financial profile, and the requirement that the running release is the one the caller names."""
from contextlib import contextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from executor import live_ctl as L

NOW = datetime(2026, 12, 16, 3, 0, 0, tzinfo=timezone.utc)
SOURCE = 'c' * 40
PUBLISHER = 'e' * 40
BASE = ('executor/live_ctl.py', 'executor/freqtrade_consumer.py', 'executor/live_first_entry_v1.py',
        'executor/engineering_source_v1.py', 'live-profile.json')
EXTRA = 'producer/contract_v1.py'


class AdmissionRelease(unittest.TestCase):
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
        self.ledgers = {ledgers / 'research_intake_v1/intake.sqlite3', ledgers / 'research_live_consumer_v1/consumer.sqlite3'}
        for path in self.ledgers:
            sqlite3.connect(path).close()
            os.chmod(path, 0o644)
        self.manifest = {'source_commit': SOURCE, 'files': {name: 'x' for name in BASE + (EXTRA,)}}
        self.profile = {'source_commit': SOURCE, 'stake': 'fixture'}
        self.reads = []
        self.locked = []
        real_lstat = Path.lstat

        def lstat(path):
            st = real_lstat(path)
            values = list(st)
            values[4] = 0 if path in self.ledgers else 1000
            return os.stat_result(values + [st.st_atime, st.st_mtime, st.st_ctime])

        @contextmanager
        def lock(root):
            self.locked.append(root)
            yield

        def read_fixed(path, owner, limit):
            self.reads.append((path, owner, limit))
            return {self.release / 'SOURCE_MANIFEST.json': self.manifest,
                    self.release / 'live-profile.json': self.profile}[path]
        for target, name, value in ((Path, 'lstat', lstat), (L, 'selection_lock', lock), (L, 'read_fixed', read_fixed),
                                    (L, '__file__', str(self.release / 'executor/live_ctl.py')),
                                    (L.Controller, 'deployment', lambda controller: {
                                        'source_commit': SOURCE, 'release_root': str(self.release)})):
            p = patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def opened(self, source=SOURCE, kind='probe', required=frozenset({EXTRA})):
        with self.c._admission_publisher(source, kind, set(required)) as (consumer, profile):
            self.assertEqual(profile, self.release / 'live-profile.json')
            return consumer

    def refused(self, reason, source=SOURCE, kind='probe', required=frozenset({EXTRA})):
        with self.assertRaises(ValueError) as caught:
            with self.c._admission_publisher(source, kind, set(required)):
                self.fail('entered')
        self.assertEqual(str(caught.exception), 'qf_live_%s_publisher_%s' % (kind, reason))

    def separate(self, **change):
        components = {name: PUBLISHER for name in BASE + (EXTRA,) if name != 'live-profile.json'}
        self.manifest = dict(self.manifest, runtime_financial_profile_separate=True, component_sources=components)
        self.manifest.update(change)
        return components

    def test_an_ordinary_release_opens_under_the_selection_lock_and_reads_only_its_manifest(self):
        self.assertEqual(self.opened().db, self.root / '14_ledgers/research_live_consumer_v1/consumer.sqlite3')
        self.assertEqual(self.locked, [self.root])
        self.assertEqual(self.reads, [(self.release / 'SOURCE_MANIFEST.json', 0, 50000)])
        self.manifest = {'source_commit': SOURCE, 'file_sha256': self.manifest['files']}
        self.opened()

    def test_the_manifest_must_list_the_publisher_files_and_every_required_file(self):
        for missing in BASE:
            with self.subTest(missing=missing):
                self.manifest['files'] = {name: 'x' for name in BASE + (EXTRA,) if name != missing}
                self.refused('release_scope')
        self.manifest['files'] = {name: 'x' for name in BASE}
        self.refused('release_scope')
        self.refused('release_scope', kind='holdout', required={'executor/native_renewal_custody.py'})
        self.opened(required=set())

    def test_a_component_release_binds_one_executable_source_and_the_retained_profile(self):
        self.separate()
        self.opened(PUBLISHER)
        self.assertEqual(self.reads, [(self.release / 'SOURCE_MANIFEST.json', 0, 50000),
                                      (self.release / 'live-profile.json', 0, 16384)])
        self.refused('release_changed', SOURCE)

    def test_either_component_marker_requires_the_whole_component_contract(self):
        components = self.separate()
        del self.manifest['runtime_financial_profile_separate']
        self.refused('component_sources', PUBLISHER)
        for flag in (1, 'true', False):
            with self.subTest(flag=flag):
                self.manifest['runtime_financial_profile_separate'] = flag
                self.refused('component_sources', PUBLISHER)
        self.manifest['runtime_financial_profile_separate'] = True
        del self.manifest['component_sources']
        self.refused('component_sources', PUBLISHER)
        self.manifest['component_sources'] = list(components)
        self.refused('component_sources', PUBLISHER)

    def test_the_components_must_cover_exactly_the_executable_files(self):
        components = self.separate()
        for change in ({k: v for k, v in components.items() if k != EXTRA},
                       dict(components, **{'executor/other.py': PUBLISHER}),
                       dict(components, **{'live-profile.json': PUBLISHER})):
            with self.subTest(keys=sorted(change)):
                self.manifest['component_sources'] = change
                self.refused('component_sources', PUBLISHER)

    def test_every_component_must_name_the_same_full_commit(self):
        components = self.separate()
        for value in ('E' * 40, 'e' * 39, 'e' * 41, 40, None):
            with self.subTest(value=value):
                self.manifest['component_sources'] = {name: value for name in components}
                self.refused('component_sources', value if type(value) is str else PUBLISHER)
        for name in components:
            with self.subTest(odd=name):
                self.manifest['component_sources'] = dict(components, **{name: 'f' * 40})
                self.refused('component_sources', PUBLISHER)

    def test_the_retained_profile_must_belong_to_the_deployed_source(self):
        self.separate()
        for profile in ({'source_commit': PUBLISHER}, {}, [SOURCE], None):
            with self.subTest(profile=profile):
                self.profile = profile
                self.refused('financial_profile', PUBLISHER)

    def test_the_caller_and_the_running_code_must_be_this_release(self):
        self.refused('release_changed', PUBLISHER)
        self.refused('release_changed', PUBLISHER, kind='holdout', required=set())
        other = self.root / '06_services/research-executor-v1/releases' / PUBLISHER
        with patch.object(L, '__file__', str(other / 'executor/live_ctl.py')):
            self.refused('release_changed')
        with patch.object(L, '__file__', str(self.release / 'executor/sub/live_ctl.py')):
            self.refused('release_changed')


if __name__ == '__main__':
    unittest.main()
