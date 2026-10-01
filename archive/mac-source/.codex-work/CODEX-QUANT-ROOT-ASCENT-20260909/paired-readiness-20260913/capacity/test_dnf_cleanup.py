"""Synthetic failure families; production apply is never invoked."""
import copy
import gzip
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import dnf_cleanup as c


class CleanupTests(unittest.TestCase):
    def setUp(self):
        self.repo_patch=patch.object(c,'REPO','repo'); self.repo_patch.start()
        self.temp = tempfile.TemporaryDirectory(prefix='synthetic-',dir=str(Path(__file__).resolve().parent))
        self.b = Path(self.temp.name).resolve()
        self.cache = self.b/'cache'; self.cache.mkdir()
        self.out = self.b/'report'; self.out.mkdir()
        self.source = self.cache/'repo.solv'; self.source.write_bytes(b'derived-package-cache'*200)
        (self.cache/'repodata.xml').write_bytes(b'original-repository-input')
        self.proc = lambda *a: {'hits':[],'unknown':[],'process_count':1}
        self.ref = lambda *a: {'hits':[],'unknown':[],'files_checked':1,'coverage_sha256':'fixed'}

    def tearDown(self):
        self.temp.cleanup()
        self.repo_patch.stop()

    def query(self, cache, scratch):
        if not (cache/'repo.solv').exists():
            (cache/'repo.solv').write_bytes(b'derived-package-cache'*200)
        return {'package_count':7,'package_set_sha256':'same'}

    def prepare(self):
        c.prepare(self.out,self.cache,self.query,self.proc,self.ref)
        return json.loads((self.out/'purge-plan.json').read_bytes())

    def apply(self, plan, **kwargs):
        return c.apply_locked(plan,self.out,self.cache,self.proc,self.ref,**kwargs)

    def test_dry_run_no_live_mutation(self):
        before=c.objects(self.cache); p=self.prepare()
        self.assertEqual(before,c.objects(self.cache))
        self.assertTrue(p['exact_archive_restore'])
        self.assertEqual(p['production_purged_files'],0)

    def test_isolated_apply_restore_exact_behavior(self):
        p=self.prepare(); self.apply(p)
        self.assertFalse(self.source.exists())
        c.restore_locked(p,self.out,self.cache,self.proc)
        self.assertEqual(c.sha(self.source),p['items'][0]['source']['sha256'])
        self.assertEqual(self.query(self.cache,self.out),p['baseline'])

    def test_repeated_prepare_refused(self):
        self.prepare()
        with self.assertRaisesRegex(ValueError,'PLAN_EXISTS'): self.prepare()

    def test_empty_aborted_recovery_directory_reusable(self):
        (self.out/'recovery').mkdir()
        self.prepare()
        self.assertTrue(self.source.exists())

    def test_nonempty_aborted_recovery_directory_refused(self):
        (self.out/'recovery').mkdir(); (self.out/'recovery/old.gz').write_bytes(b'partial')
        with self.assertRaisesRegex(ValueError,'PARTIAL_RECOVERY_RECONCILE'): self.prepare()
        self.assertTrue(self.source.exists())

    def test_replay_apply_does_not_redelete(self):
        p=self.prepare(); self.apply(p)
        c.restore_locked(p,self.out,self.cache,self.proc)
        with self.assertRaisesRegex(ValueError,'ALREADY_STARTED'): self.apply(p)
        self.assertTrue(self.source.exists())

    def test_corrupt_archive_refused(self):
        p=self.prepare(); Path(p['items'][0]['archive']['path']).write_bytes(b'broken')
        with self.assertRaisesRegex(ValueError,'ARCHIVE_DRIFT'): self.apply(p)
        self.assertTrue(self.source.exists())

    def test_live_source_mutation_refused(self):
        p=self.prepare(); self.source.write_bytes(b'new-source')
        with self.assertRaisesRegex(ValueError,'CANDIDATE_DRIFT'): self.apply(p)

    def test_retained_metadata_mutation_refused(self):
        p=self.prepare(); (self.cache/'repodata.xml').write_bytes(b'new-repo')
        with self.assertRaisesRegex(ValueError,'RETAINED_SOURCE_DRIFT'): self.apply(p)

    def test_late_mutation_after_intent_refused(self):
        p=self.prepare()
        with self.assertRaisesRegex(ValueError,'PRE_UNLINK_DRIFT'):
            self.apply(p,before_delete=lambda path:path.write_bytes(b'late-change'))
        self.assertTrue(self.source.exists())
        with self.assertRaisesRegex(ValueError,'ALREADY_STARTED'): self.apply(p)

    def test_cache_open_refused(self):
        p=self.prepare()
        with self.assertRaisesRegex(ValueError,'CONSUMER_OR_COVERAGE_GAP'):
            c.apply_locked(p,self.out,self.cache,lambda *a:{'hits':['open'],'unknown':[]},self.ref)

    def test_unknown_process_refused(self):
        p=self.prepare()
        with self.assertRaisesRegex(ValueError,'CONSUMER_OR_COVERAGE_GAP'):
            c.apply_locked(p,self.out,self.cache,lambda *a:{'hits':[],'unknown':['denied']},self.ref)

    def test_reference_changed_refused(self):
        p=self.prepare()
        with self.assertRaisesRegex(ValueError,'REFERENCE_DRIFT'):
            c.apply_locked(p,self.out,self.cache,self.proc,lambda *a:{'hits':[],'unknown':[],'coverage_sha256':'changed'})

    def test_protected_surface_exclusion(self):
        p=self.prepare(); p['items'][0]['source']['path']=str(self.cache/'repodata.xml')
        with self.assertRaisesRegex(ValueError,'PROTECTED_OR_OUT_OF_SCOPE'): self.apply(p)
        self.assertTrue(self.source.exists())

    def test_arbitrary_other_directory_refused(self):
        p=self.prepare(); p['items'][0]['source']['path']=str(self.out/'fake.solv')
        with self.assertRaisesRegex(ValueError,'PROTECTED_OR_OUT_OF_SCOPE'): self.apply(p)

    def test_symlink_and_hardlink_refused(self):
        alias=self.cache/'alias.solv'; alias.symlink_to(self.source)
        with self.assertRaisesRegex(ValueError,'UNSAFE_PATH|SYMLINK'): c.snap(alias)
        alias.unlink(); os.link(self.source,alias)
        with self.assertRaisesRegex(ValueError,'NOT_SINGLE_REGULAR'): c.snap(self.source)

    def test_duplicate_manifest_refused(self):
        p=self.prepare(); p['items'].append(copy.deepcopy(p['items'][0]))
        with self.assertRaisesRegex(ValueError,'DUPLICATE_ITEM'): self.apply(p)

    def test_restoration_does_not_overwrite_new_cache(self):
        p=self.prepare(); self.apply(p); self.source.write_bytes(b'new-cache')
        with self.assertRaisesRegex(ValueError,'NEW_CACHE_CONFLICT'): c.restore_locked(p,self.out,self.cache,self.proc)
        self.assertEqual(self.source.read_bytes(),b'new-cache')

    def test_changed_offline_package_set_refused(self):
        calls=[]
        def different(cache,scratch):
            calls.append(1); self.query(cache,scratch)
            return {'package_count':len(calls)}
        with self.assertRaisesRegex(ValueError,'OFFLINE_BEHAVIOR_CHANGED'):
            c.prepare(self.out,self.cache,different,self.proc,self.ref)
        self.assertTrue(self.source.exists()); self.assertFalse((self.out/'purge-plan.json').exists())

    def test_unregenerated_cache_is_retained(self):
        extra=self.cache/'repo-updateinfo.solvx'; extra.write_bytes(b'old')
        p=self.prepare()
        self.assertEqual(len(p['not_regenerated_keep']),1)
        self.apply(p); self.assertTrue(extra.exists())

    def test_decompress_size_bound(self):
        archive=self.out/'bomb.gz'
        with gzip.open(archive,'wb') as f: f.write(b'x'*100)
        with self.assertRaisesRegex(ValueError,'RESTORE_OVERSIZE'):
            c.restore_gzip(archive,self.out/'private-restore',{'size':3,'sha256':'bad'})

    def test_restore_hash_mismatch(self):
        archive=self.out/'wrong.gz'
        with gzip.open(archive,'wb') as f: f.write(b'xyz')
        with self.assertRaisesRegex(ValueError,'RESTORE_MISMATCH'):
            c.restore_gzip(archive,self.out/'private-restore',{'size':3,'sha256':'bad'})


if __name__=='__main__':
    unittest.main()
