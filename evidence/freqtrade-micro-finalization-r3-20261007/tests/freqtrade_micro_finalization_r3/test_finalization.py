"""Only final receipt ordering/storage faults. No real child or Freqtrade."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

MODULE=Path(__file__).resolve().parents[2]/'runtime/worker/qf_freqtrade_engineering_compare.py'
def load(path):
    spec=importlib.util.spec_from_file_location('fixed_finalize_test',path);q=importlib.util.module_from_spec(spec);spec.loader.exec_module(q);return q
q=load(MODULE)

def exercise(module,fault=None):
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);writes=[];phase=False;counts=0;children=[]
        original_write=Path.write_bytes;original_rglob=Path.rglob;original_stat=Path.stat
        def write(p,b):
            if p.name=='receipt.json':
                status=json.loads(b)['status'];writes.append(status)
                if status=='COMPLETE_ENGINEERING_ONLY' and fault=='final_save':
                    original_write(p,b[:20]);raise OSError('SYNTHETIC_PARTIAL_FINAL_WRITE')
            return original_write(p,b)
        def scan(p,pattern):
            nonlocal phase
            phase=True
            if fault=='scan':raise OSError('SYNTHETIC_FINAL_SCAN')
            return original_rglob(p,pattern)
        def stat(p,*a,**kw):
            nonlocal counts
            if phase and p.name=='receipt.json' and kw.get('follow_symlinks',True):
                counts+=1
                if counts>=2 and fault=='stat':raise OSError('SYNTHETIC_FINAL_STORAGE_STAT')
            return original_stat(p,*a,**kw)
        class Exited:
            pid=123;returncode=0
            def poll(self):return 0
            def terminate(self):raise AssertionError('already exited')
        def spawn(*a,**kw):
            (Path(kw['cwd'])/'result.json').write_text('{"measurements":{}}')
            child=Exited();children.append(child);return child
        records=[dict(version=v,python='/bound/venv/python') for v in ('2026.8','2026.9')]
        with patch.object(module,'validate_runtime',side_effect=lambda r:r),patch.object(module,'validate_report'),patch.object(module,'compare_reports',return_value={'synthetic_fixture':True}),patch.object(module.subprocess,'Popen',side_effect=spawn),patch.object(Path,'write_bytes',write),patch.object(Path,'rglob',scan),patch.object(Path,'stat',stat):
            result=module.run_comparison(records,root,run_name='qf-ft-engineering-finalize')
        raw=(root/'qf-ft-engineering-finalize/receipt.json').read_bytes()
        try:disk=json.loads(raw)
        except json.JSONDecodeError:disk=None
        return dict(result=result,disk=disk,writes=writes,spawn_count=len(children),raw_utf8=raw.decode(),real_child_started=False)

class FinalizationTests(unittest.TestCase):
    def test_scan_failure_persists_same_held_result(self):
        x=exercise(q,'scan');self.assertEqual(x['result']['status'],'HELD')
        self.assertEqual(x['result'],x['disk']);self.assertNotIn('COMPLETE_ENGINEERING_ONLY',x['writes']);self.assertEqual(x['spawn_count'],2)
    def test_stat_failure_persists_same_held_result(self):
        x=exercise(q,'stat');self.assertEqual(x['result']['status'],'HELD')
        self.assertEqual(x['result'],x['disk']);self.assertNotIn('COMPLETE_ENGINEERING_ONLY',x['writes'])
    def test_normal_terminal_is_saved_once_last(self):
        x=exercise(q);self.assertEqual(x['result']['status'],'COMPLETE_ENGINEERING_ONLY')
        self.assertEqual(x['result'],x['disk']);self.assertEqual(x['writes'].count('COMPLETE_ENGINEERING_ONLY'),1)
        self.assertEqual(x['writes'][-1],'COMPLETE_ENGINEERING_ONLY')
    def test_partial_final_write_is_unknown_without_retry(self):
        x=exercise(q,'final_save');self.assertEqual(x['result']['status'],'UNKNOWN')
        self.assertEqual(x['result']['persistence'],'FAILED_OR_PARTIAL_NO_RETRY');self.assertIsNone(x['disk'])
        self.assertEqual(x['writes'].count('COMPLETE_ENGINEERING_ONLY'),1)

if __name__=='__main__':unittest.main(verbosity=2)
