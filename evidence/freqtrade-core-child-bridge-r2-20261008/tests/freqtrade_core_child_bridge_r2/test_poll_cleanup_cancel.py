"""Polling/cleanup cancellation doubles; real pinned helper, no native child."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

MODULE=Path(__file__).resolve().parents[2]/'runtime/worker/qf_freqtrade_backtesting_compare.py'
def load(path):
    spec=importlib.util.spec_from_file_location('poll_cleanup_core',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module

def exercise(module,origin='sleep',cleanup_cancel=True):
    primary=KeyboardInterrupt('REVIEW_PRIMARY_CANCEL')
    secondary=SystemExit(73)
    counters={'spawns':0,'poll':0,'terminate':0,'wait':0,'kill':0,'sleep':0}
    class FakeChild:
        pid=123
        def poll(self):
            counters['poll']+=1
            if counters['poll']==1:
                if origin=='poll':raise primary
                if origin=='none':return 0
            return None
        def terminate(self):
            counters['terminate']+=1
            if cleanup_cancel:raise secondary
        def wait(self,timeout):counters['wait']+=1;return 0
        def kill(self):counters['kill']+=1
    def spawn(*args,**kwargs):counters['spawns']+=1;return FakeChild()
    def sleep(seconds):counters['sleep']+=1;raise primary
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        request={'schema':'qf_freqtrade_offline_core_request_v1','input_id':'synthetic-core-futures-hourly-v1','run_name':'qf-ft-core-poll-cancel','timeout_seconds':30}
        records=[{'version':v,'python':'/bound/synthetic-python'} for v in ('2026.8','2026.9')]
        # load_fixed and confirm_child_exit are the actual pinned source.
        with patch.object(module,'validate_runtime',side_effect=lambda x:x),patch.object(module.subprocess,'Popen',side_effect=spawn),patch.object(module.time,'sleep',side_effect=sleep):
            try:module.run_comparison_request(request,records,root)
            except BaseException as exc:raised=exc
            else:raise AssertionError('cancellation swallowed')
        disk=json.loads((root/request['run_name']/'receipt.json').read_bytes())
        return {'raised_is_primary':raised is primary,'raised_is_secondary':raised is secondary,'raised_type':type(raised).__name__,'snapshot':getattr(raised,'qf_core_terminal_receipt_v1',None),'disk':disk,'counters':counters,'real_child_started':False,'actual_cleanup_helper_sha256':hashlib.sha256(MODULE.with_name('qf_freqtrade_engineering_compare.py').read_bytes()).hexdigest()}

class PollCleanupCancelTests(unittest.TestCase):
    def assert_primary_unknown(self,origin):
        result=exercise(load(MODULE),origin)
        self.assertTrue(result['raised_is_primary']);self.assertFalse(result['raised_is_secondary'])
        self.assertEqual(result['raised_type'],'KeyboardInterrupt')
        self.assertEqual(result['snapshot'],result['disk'])
        self.assertEqual(result['disk']['status'],'UNKNOWN')
        self.assertEqual(result['disk']['failure_type'],'KeyboardInterrupt')
        self.assertEqual(result['disk']['secondary_failures'],[{'phase':'child_cleanup','type':'SystemExit','message':'73'}])
        self.assertIsNot(result['disk']['slots'][0].get('exit_confirmed'),True)
        self.assertEqual(result['counters']['spawns'],1)
        self.assertEqual(result['counters']['terminate'],1)
        self.assertEqual(result['counters']['wait'],0)
        self.assertEqual(result['counters']['kill'],0)
        self.assertEqual(result['actual_cleanup_helper_sha256'],'a4f250e4edc0fc14e245177aa685b94f27882e98a2adb1f008be22fb0840ac7f')
    def test_sleep_cancel_then_terminate_cancel_preserves_first_object(self):
        self.assert_primary_unknown('sleep')
    def test_poll_cancel_then_terminate_cancel_preserves_first_object(self):
        self.assert_primary_unknown('poll')
    def test_primary_cancel_with_confirmed_cleanup_remains_held(self):
        result=exercise(load(MODULE),'sleep',False)
        self.assertTrue(result['raised_is_primary'])
        self.assertEqual(result['snapshot'],result['disk'])
        self.assertEqual(result['disk']['status'],'HELD')
        self.assertEqual(result['disk']['failure_type'],'KeyboardInterrupt')
        self.assertNotIn('secondary_failures',result['disk'])
        self.assertIs(result['disk']['slots'][0]['exit_confirmed'],True)
        self.assertEqual(result['counters']['spawns'],1)
        self.assertEqual(result['counters']['wait'],1)
    def test_cleanup_only_cancel_is_not_swallowed_or_turned_into_primary(self):
        result=exercise(load(MODULE),'none')
        self.assertTrue(result['raised_is_secondary']);self.assertFalse(result['raised_is_primary'])
        self.assertEqual(result['disk']['failure_type'],'SystemExit')
        self.assertEqual(result['disk']['status'],'UNKNOWN')
        self.assertNotIn('secondary_failures',result['disk'])
        self.assertEqual(result['counters']['spawns'],1)

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--record-legacy':
        legacy=Path(sys.argv[2])
        result=exercise(load(legacy))
        assert result['raised_is_secondary'] and not result['raised_is_primary']
        assert result['disk']['failure_type']=='SystemExit' and result['disk']['status']=='UNKNOWN'
        print(json.dumps({'schema':'qf_core_poll_cleanup_original_counterexample_v1','source_sha256':hashlib.sha256(legacy.read_bytes()).hexdigest(),'result':result},indent=2))
    else:unittest.main(verbosity=2)
