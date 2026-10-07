"""Two secondary-cancellation doubles, no native engine or real child."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

MODULE=Path(__file__).resolve().parents[2]/'runtime/worker/qf_freqtrade_backtesting_compare.py'
def load(path):
    s=importlib.util.spec_from_file_location('cancel_identity_core',path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
core=load(MODULE)
def exercise(module,phase):
    primary=KeyboardInterrupt('REVIEW_PRIMARY_CANCEL');secondary=SystemExit(72 if phase=='scan' else 73)
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);writes=[];spawns=[];write=Path.write_bytes;scan=Path.rglob
        class Exited:
            pid=123
            def poll(self):return 0
        def spawn(*a,**kw):
            Path(kw['cwd'],'result.json').write_text('{"peak_memory":{},"child_core_wall_seconds":0,"child_core_cpu_seconds":0}')
            p=Exited();spawns.append(p);return p
        def cancel(*a):raise primary
        def scan_failure(path,pattern):
            if phase=='scan':raise secondary
            return scan(path,pattern)
        def save_failure(path,data):
            if path.name=='receipt.json':
                v=json.loads(data);writes.append(v)
                if phase=='save' and v.get('failure_type')=='KeyboardInterrupt':
                    write(path,data[:20]);raise secondary
            return write(path,data)
        records=[{'version':v,'python':'/bound/python'} for v in ('2026.8','2026.9')]
        request={'schema':'qf_freqtrade_offline_core_request_v1','input_id':'synthetic-core-futures-hourly-v1','run_name':'qf-ft-core-cancel','timeout_seconds':30}
        with patch.object(module,'validate_runtime',side_effect=lambda x:x),patch.object(module,'validate_report',side_effect=cancel),patch.object(module.subprocess,'Popen',side_effect=spawn),patch.object(Path,'rglob',scan_failure),patch.object(Path,'write_bytes',save_failure):
            try:module.run_comparison_request(request,records,root)
            except BaseException as exc:raised=exc
            else:raise AssertionError('cancellation swallowed')
        raw=Path(root,request['run_name'],'receipt.json').read_bytes()
        try:disk=json.loads(raw)
        except json.JSONDecodeError:disk=None
        return {'raised_is_primary':raised is primary,'raised_is_secondary':raised is secondary,'raised_type':type(raised).__name__,'snapshot':getattr(raised,'qf_core_terminal_receipt_v1',None),'disk':disk,'spawns':len(spawns),'writes':writes,'raw_utf8':raw.decode(),'real_child_started':False}

class CancelIdentityTests(unittest.TestCase):
    def test_secondary_scan_cancel_preserves_first_object(self):
        x=exercise(core,'scan');self.assertTrue(x['raised_is_primary']);self.assertFalse(x['raised_is_secondary']);self.assertEqual(x['spawns'],1)
        self.assertEqual(x['snapshot'],x['disk']);self.assertEqual(x['disk']['status'],'HELD');self.assertIs(x['disk']['slots'][0]['exit_confirmed'],True)
        self.assertEqual(x['snapshot']['secondary_failures'],[{'phase':'finalization_postconditions','type':'SystemExit','message':'72'}])
    def test_secondary_save_cancel_preserves_first_object_and_unknown(self):
        x=exercise(core,'save');self.assertTrue(x['raised_is_primary']);self.assertFalse(x['raised_is_secondary']);self.assertEqual(x['spawns'],1)
        self.assertIsNone(x['disk']);self.assertEqual(x['snapshot']['status'],'UNKNOWN');self.assertIs(x['snapshot']['slots'][0]['exit_confirmed'],True)
        self.assertEqual(x['snapshot']['secondary_failures'],[{'phase':'final_receipt_save','type':'SystemExit','message':'73'}])
        self.assertEqual(sum(v.get('failure_type')=='KeyboardInterrupt' for v in x['writes']),1)
if __name__=='__main__':unittest.main(verbosity=2)
