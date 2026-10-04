"""Two object-type repairs on fixed closed originals, no collector/sender."""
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
R3=Path(os.environ.get('QF_REPORT_R3','/workspace/report-live-compat-r3'))
R4=Path(os.environ.get('QF_REPORT_R4','/workspace/report-delivery-identity-r4'))
sys.path.insert(0,str(R3))
from replay_support import code,INPUTS,original_report,forbidden
HERE=Path(__file__).resolve().parent

@contextlib.contextmanager
def report_code(version):
    path=(R4 if version=='r4' else HERE)/'candidate/operating_report.py'
    if version=='r4':
        assert hashlib.sha256(path.read_bytes()).hexdigest()=='32513deac50394b6156e4a8e962c02d0ccb52c70efeb330204ffeacc209a3722'
    with code('r3'):
        spec=importlib.util.spec_from_file_location('_shape_report',path)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        module.collect_snapshot=module.native_sender=forbidden
        yield module

class ObjectBoundaries(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.report=original_report();self.end=self.report['window']['end']
    def fixture(self,m,copy_message=False):
        f=m.directory(self.root,m.stamp(self.end))
        if f.exists():shutil.rmtree(f)
        shutil.copytree(INPUTS/'report-originals',f)
        if copy_message:(f/'delivery_message.md').write_bytes((f/'revisions/0001.md').read_bytes())
        return f
    def overlay(self,f,kind,value):
        p=f/'delivery.json'
        if kind=='artifact':
            d=json.loads(p.read_bytes());d['artifact']=value
        else:d=value
        p.write_text(json.dumps(d))
    def test_original_two_uncaught_attribute_errors_reproduced(self):
        with report_code('r4') as m:
            for kind,value in [('delivery',[]),('artifact',[1])]:
                f=self.fixture(m);self.overlay(f,kind,value)
                with self.assertRaises(AttributeError):m.read_ready(f,m.stamp(self.end))
    def test_two_exact_regressions_return_none_without_artifact_write(self):
        with report_code('r5') as m:
            for kind,value in [('delivery',[]),('artifact',[1])]:
                f=self.fixture(m);self.overlay(f,kind,value)
                before={str(p.relative_to(f)):p.read_bytes() for p in f.rglob('*') if p.is_file()}
                self.assertIsNone(m.read_ready(f,m.stamp(self.end)))
                self.assertEqual(before,{str(p.relative_to(f)):p.read_bytes() for p in f.rglob('*') if p.is_file()})
    def test_object_type_counterexamples_in_exact_and_fallback_paths(self):
        for fallback in (False,True):
            with report_code('r5') as m:
                if fallback:m.render_markdown=lambda _: 'SYNTHETIC changed renderer'
                for kind in ('delivery','artifact'):
                    for value in [[],[1],None,True,1,'SYNTHETIC']:
                        with self.subTest(fallback=fallback,kind=kind,value=value):
                            f=self.fixture(m,True);self.overlay(f,kind,value)
                            self.assertIsNone(m.read_ready(f,m.stamp(self.end)))
    def test_real_pair_no_receipt_and_original_historical_fallback_stay_ready(self):
        with report_code('r5') as m:
            f=self.fixture(m)
            self.assertIsNotNone(m.read_ready(f,m.stamp(self.end)))
            self.assertEqual(m.render_markdown(self.report).encode(),(f/'revisions/0001.md').read_bytes())
            (f/'delivery.json').unlink()
            self.assertIsNotNone(m.read_ready(f,m.stamp(self.end)))
            f=self.fixture(m,True);m.render_markdown=lambda _: 'SYNTHETIC changed renderer'
            self.assertIsNotNone(m.read_ready(f,m.stamp(self.end)))
    def test_only_main_binding_helper_changed_no_expanded_catch(self):
        funcs=lambda p:{n.name:ast.dump(n,include_attributes=False) for n in ast.parse(p.read_text()).body if isinstance(n,ast.FunctionDef)}
        a,b=funcs(R4/'candidate/operating_report.py'),funcs(HERE/'candidate/operating_report.py')
        self.assertEqual(a.keys(),b.keys())
        self.assertEqual({k for k in a if a[k]!=b[k]},{'_main_delivery_bound'})

if __name__=='__main__':unittest.main()
