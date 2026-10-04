"""Fixed closed originals + synthetic counterexamples; no send or collection."""
import ast
import contextlib
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
R3 = Path(os.environ.get('QF_REPORT_R3', '/workspace/report-live-compat-r3'))
sys.path.insert(0, str(R3))
from replay_support import code, original_report, INPUTS, forbidden
HERE = Path(__file__).resolve().parent

@contextlib.contextmanager
def candidate():
    with code('r3'):
        spec=importlib.util.spec_from_file_location('_report_r4', HERE/'candidate/operating_report.py')
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        m.collect_snapshot=m.native_sender=forbidden
        yield m

class DeliveryIdentity(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.report=original_report();self.end=self.report['window']['end']
    def fixture(self,m):
        folder=m.directory(self.root,m.stamp(self.end))
        if folder.exists():shutil.rmtree(folder)
        shutil.copytree(INPUTS/'report-originals',folder)
        return folder
    def mutate(self,folder,field,value):
        p=folder/'delivery.json';d=json.loads(p.read_bytes());d[field]=value;p.write_text(json.dumps(d))
    def test_original_counterexample_preserved_r2_and_r3_still_ready(self):
        for version in ('r2','r3'):
            with code(version) as m:
                f=self.fixture(m);(f/'delivery_message.md').write_bytes((f/'revisions/0001.md').read_bytes())
                self.mutate(f,'source_identity','SYNTHETIC_WRONG')
                self.assertIsNotNone(m.read_ready(f,m.stamp(self.end)))
    def test_fixed_original_no_message_copy_unchanged_and_no_new_revision(self):
        with candidate() as m:
            f=self.fixture(m);before={str(p.relative_to(f)):p.read_bytes() for p in f.rglob('*') if p.is_file() and p.name != 'generation.lock'}
            self.assertIsNotNone(m.read_ready(f,m.stamp(self.end)))
            self.assertEqual(m.render_markdown(self.report).encode(),(f/'revisions/0001.md').read_bytes())
            self.assertEqual(m.generate(self.root,end=self.end,now='2026-10-04T02:00:00Z',existing_only=True,collector=forbidden),self.report)
            self.assertEqual(before,{str(p.relative_to(f)):p.read_bytes() for p in f.rglob('*') if p.is_file() and p.name != 'generation.lock'})
    def test_report_source_revision_unknown_mismatch_fail_closed_both_renderer_branches(self):
        for exact in (True,False):
            with candidate() as m:
                if not exact:m.render_markdown=lambda _: 'SYNTHETIC different renderer'
                for field,value in [('source_identity','SYNTHETIC_WRONG'),('source_identity',None),('report_id','SYNTHETIC'),('report_id',None),('revision',2),('revision',True),('revision',None),('kind','DEGRADED'),('window',{})]:
                    with self.subTest(exact=exact,field=field,value=value):
                        f=self.fixture(m);(f/'delivery_message.md').write_bytes((f/'revisions/0001.md').read_bytes())
                        self.mutate(f,field,value)
                        self.assertIsNone(m.read_ready(f,m.stamp(self.end)))
                        before={str(p.relative_to(f)):p.read_bytes() for p in f.rglob('*') if p.is_file() and p.name != 'generation.lock'}
                        with self.assertRaisesRegex(ValueError,'PREVIOUS_REPORT_NOT_READY'):
                            m.generate(self.root,end=self.end,now='2026-10-04T02:00:00Z',existing_only=True,collector=forbidden)
                        self.assertEqual(before,{str(p.relative_to(f)):p.read_bytes() for p in f.rglob('*') if p.is_file() and p.name != 'generation.lock'})
    def test_main_artifact_pin_and_optional_message_drift_rejected(self):
        with candidate() as m:
            for key in ('json_sha256','md_sha256','seal_sha256'):
                f=self.fixture(m);p=f/'delivery.json';d=json.loads(p.read_bytes());d['artifact'][key]='0'*64;p.write_text(json.dumps(d))
                self.assertIsNone(m.read_ready(f,m.stamp(self.end)))
            f=self.fixture(m);(f/'delivery_message.md').write_bytes(b'SYNTHETIC_DRIFT')
            self.assertIsNone(m.read_ready(f,m.stamp(self.end)))
    def test_missing_delivery_does_not_invent_receipt_or_block_report_pair(self):
        with candidate() as m:
            f=self.fixture(m);(f/'delivery.json').unlink()
            self.assertIsNotNone(m.read_ready(f,m.stamp(self.end)))
            self.assertFalse((f/'delivery.json').exists())
    def test_new_current_source_keeps_bound_previous_main_revision(self):
        with candidate() as m:
            f=self.fixture(m);new=json.loads((f/'revisions/0001.json').read_bytes());new.update(revision=2,source_identity='b'*64)
            raw=m.json_bytes(new);body=m.render_markdown(new).encode()
            (f/'revisions/0002.json').write_bytes(raw);(f/'revisions/0002.md').write_bytes(body)
            pointer={'report_id':new['report_id'],'source_identity':new['source_identity'],'json':{'path':'revisions/0002.json','sha256':hashlib.sha256(raw).hexdigest()},'md':{'path':'revisions/0002.md','sha256':hashlib.sha256(body).hexdigest()}}
            (f/'current.json').write_text(json.dumps(pointer))
            self.assertIsNotNone(m.read_ready(f,m.stamp(self.end)))
            self.mutate(f,'source_identity',new['source_identity'])
            self.assertIsNone(m.read_ready(f,m.stamp(self.end)))
    def test_orphan_correction_intent_cannot_be_renderer_custody(self):
        with candidate() as m:
            f=self.fixture(m);d=f/'revision_delivery/0001';d.mkdir(parents=True)
            (d/'intent.json').write_text('{}')
            self.assertIsNone(m.read_ready(f,m.stamp(self.end)))
    def test_only_getter_and_bound_helpers_differ_fact_and_sender_unchanged(self):
        fn=lambda p:{n.name:ast.dump(n,include_attributes=False) for n in ast.parse(p.read_text()).body if isinstance(n,ast.FunctionDef)}
        a,b=fn(R3/'candidate/operating_report.py'),fn(HERE/'candidate/operating_report.py')
        self.assertEqual(set(b)-set(a),{'_main_delivery_bound'})
        self.assertEqual({n for n in a if a[n]!=b[n]},{'read_ready','_correction_delivery_bound'})

if __name__=='__main__':unittest.main()
