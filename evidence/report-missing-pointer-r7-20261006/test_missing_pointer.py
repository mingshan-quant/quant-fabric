"""Narrow r6 missing-pointer counterexample; temp roots, no real sends or collection."""
import ast
import contextlib
import importlib.util
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

HERE=Path(__file__).resolve().parent
R6=Path(os.environ.get('QF_REPORT_R6','/workspace/report-adoption-preparation-r6'))
spec=importlib.util.spec_from_file_location('_r6_fixture',R6/'test_adoption.py')
fixture=importlib.util.module_from_spec(spec);sys.modules[spec.name]=fixture;spec.loader.exec_module(fixture)
from replay_support import INPUTS,original_report,forbidden

@contextlib.contextmanager
def candidate(version='r7'):
    with fixture.candidate() as (old,front):
        if version=='r6':
            yield old
        else:
            name='_r7_missing_pointer';previous=sys.modules.get(name)
            spec=importlib.util.spec_from_file_location(name,HERE/'candidate/operating_report.py')
            m=importlib.util.module_from_spec(spec);sys.modules[name]=m
            try:
                spec.loader.exec_module(m)
                m.collect_snapshot=m.native_sender=forbidden
                m._publication_status_line=lambda:'SYNTHETIC OFFLINE publication UNKNOWN'
                m._result_dispositions=lambda:[]
                yield m
            finally:
                if previous is None:sys.modules.pop(name,None)
                else:sys.modules[name]=previous


def closed_fixture(m,root):
    r=original_report();folder=m.directory(root,m.stamp(r['window']['end']))
    shutil.copytree(INPUTS/'report-originals',folder)
    # Same-source offline witness derivation, never a production message construction.
    (folder/'delivery_message.md').write_bytes((folder/'revisions/0001.md').read_bytes())
    assert m.read_ready(folder,m.stamp(r['window']['end'])) is not None
    (folder/'current.json').unlink()
    return r,folder


def files(folder):
    return {str(p.relative_to(folder)):p.read_bytes() for p in folder.rglob('*') if p.is_file()}


class MissingPointer(unittest.TestCase):
    def test_r6_counterexample_reproduced_original_bytes_retained(self):
        with candidate('r6') as m,tempfile.TemporaryDirectory() as root:
            r,folder=closed_fixture(m,root);old=files(folder)
            fixture.SNAPSHOT=fixture.snapshot(m);fixture.CALLS=0
            new=m.generate(root,end=r['window']['end'],now=fixture.SNAPSHOT['source_observed_at'],collector=fixture.synthetic_collector,publish_compat=False)
            self.assertEqual(fixture.CALLS,1);self.assertEqual(new['revision'],2)
            self.assertEqual(new['revision_kind'],'INITIAL_AS_KNOWN_AT_SEAL')
            self.assertNotIn('supersedes_revision',new)
            self.assertNotEqual(new['source_identity'],r['source_identity'])
            self.assertIsNotNone(m.read_ready(folder,m.stamp(r['window']['end'])))
            for name,raw in old.items():self.assertEqual((folder/name).read_bytes(),raw)
            print('R6_REPRODUCED: missing pointer -> revision2 INITIAL/no supersedes/READY; old bytes retained')

    def test_r7_existing_revision_main_missing_pointer_held_before_collection(self):
        with candidate() as m,tempfile.TemporaryDirectory() as root:
            r,folder=closed_fixture(m,root);old=files(folder)
            for flags in ({},{'revise':True},{'revise':True,'if_changed':True},{'existing_only':True}):
                with self.subTest(flags=flags):
                    with self.assertRaisesRegex(ValueError,'EXISTING_REPORT_IDENTITY_NOT_READY'):
                        m.generate(root,end=r['window']['end'],now=r['as_of'],collector=forbidden,publish_compat=False,**flags)
                    after=files(folder)
                    self.assertEqual({name:after[name] for name in old},old)
                    self.assertLessEqual(set(after)-set(old),{'generation.lock'})
                    self.assertFalse((folder/'current.json').exists())
                    self.assertFalse((folder/'revisions/0002.json').exists())

    def test_orphan_revision_delivery_and_dangling_pointer_are_held(self):
        with candidate() as m:
            r=original_report()
            for relative,kind in [('revisions/0001.json','file'),('revisions/0001.md','file'),('delivery.json','file'),('delivery_message.md','file'),('revision_delivery','directory'),('current.json','dangling'),('revisions','dangling')]:
                with self.subTest(path=relative),tempfile.TemporaryDirectory() as root:
                    folder=m.directory(root,m.stamp(r['window']['end']));folder.mkdir(parents=True)
                    path=folder/relative;path.parent.mkdir(parents=True,exist_ok=True)
                    if kind=='directory':path.mkdir()
                    elif kind=='dangling':path.symlink_to('SYNTHETIC_ABSENT')
                    else:path.write_text('SYNTHETIC_ORPHAN_NOT_ACCEPTANCE')
                    with self.assertRaisesRegex(ValueError,'EXISTING_REPORT_IDENTITY_NOT_READY'):
                        m.generate(root,end=r['window']['end'],now=r['as_of'],collector=forbidden,publish_compat=False)
                    self.assertFalse((folder/'seal.json').exists())

    def test_first_generation_seal_only_and_legal_material_correction(self):
        with candidate() as m,tempfile.TemporaryDirectory() as root:
            fixture.SNAPSHOT=fixture.snapshot(m);fixture.CALLS=0
            end=fixture.SNAPSHOT['window']['end'];now=fixture.SNAPSHOT['source_observed_at']
            folder=m.directory(root,m.stamp(end));folder.mkdir(parents=True)
            # Interrupted first attempt: seal only; no report/body exists to replace.
            m.seal(folder,m.stamp(end),m.stamp(now));seal=(folder/'seal.json').read_bytes()
            first=m.generate(root,end=end,now=now,collector=fixture.synthetic_collector,publish_compat=False)
            self.assertEqual(first['revision'],1);self.assertEqual(fixture.CALLS,1)
            old_json=(folder/'revisions/0001.json').read_bytes();old_md=(folder/'revisions/0001.md').read_bytes()
            fixture.SNAPSHOT['source_observed_at']='2026-10-03T22:01:00Z'
            fixture.SNAPSHOT['events']=[{'event_id':'SYNTHETIC-LATE','event_time':'2026-10-03T21:59:00Z','received_at':'2026-10-03T22:00:30Z','committed_at':'2026-10-03T22:00:30Z','commit_seq':1,'payload_sha256':'1'*64,'kind':'engineering_failure','identity':{'task_id':'SYNTHETIC-FAILURE'}}]
            second=m.generate(root,end=end,now=fixture.SNAPSHOT['source_observed_at'],collector=fixture.synthetic_collector,revise=True,publish_compat=False)
            self.assertEqual(second['revision'],2);self.assertEqual(second['supersedes_revision'],1)
            self.assertEqual(second['revision_kind'],'LATE_CORRECTION')
            self.assertNotEqual(m.closed_fact_identity(first),m.closed_fact_identity(second))
            self.assertIsNotNone(m.read_ready(folder,m.stamp(end)))
            self.assertEqual((folder/'seal.json').read_bytes(),seal)
            self.assertEqual((folder/'revisions/0001.json').read_bytes(),old_json)
            self.assertEqual((folder/'revisions/0001.md').read_bytes(),old_md)
            self.assertTrue(any((folder/'revision_delivery').rglob('request.json')))
            self.assertFalse((folder/'delivery.json').exists())
        with candidate() as m,tempfile.TemporaryDirectory() as root:
            fixture.SNAPSHOT=fixture.snapshot(m);fixture.CALLS=0
            end=fixture.SNAPSHOT['window']['end'];now=fixture.SNAPSHOT['source_observed_at']
            first=m.generate(root,end=end,now=now,collector=fixture.synthetic_collector,publish_compat=False)
            self.assertEqual(first['revision'],1);self.assertEqual(fixture.CALLS,1)
            self.assertEqual(first['revision_kind'],'INITIAL_AS_KNOWN_AT_SEAL')
            self.assertNotIn('supersedes_revision',first)
            self.assertIsNotNone(m.read_ready(m.directory(root,m.stamp(end)),m.stamp(end)))

    def test_only_generate_guard_changed(self):
        funcs=lambda path:{n.name:ast.dump(n,include_attributes=False) for n in ast.parse(path.read_text()).body if isinstance(n,ast.FunctionDef)}
        old,new=funcs(R6/'candidate/operating_report.py'),funcs(HERE/'candidate/operating_report.py')
        self.assertEqual(set(old),set(new))
        self.assertEqual({name for name in old if old[name]!=new[name]},{'generate'})

if __name__=='__main__':unittest.main()
