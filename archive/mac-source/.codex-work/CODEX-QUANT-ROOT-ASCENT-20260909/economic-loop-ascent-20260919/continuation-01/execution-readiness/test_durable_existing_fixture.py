"""Reuse the existing fixture-only journal; never substitute it for live proof."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parents[2] / 'binance'
sys.path.insert(0, str(PRIOR))
from execution_preparedness import Coordinator, Intent


class Adapter:
    evidence_kind = 'INJECTED_FIXTURE_NOT_TESTNET'
    def __init__(self, response):
        self.response = response
        self.calls = []

    def query(self, intent, client_id, order_id):
        self.calls.append('query')
        if isinstance(self.response, Exception):raise self.response
        return dict({'id':'fixture-1','clientOrderId':client_id,'symbol':intent['symbol'],
                     'status':'closed','filled':'0.001'}, **self.response)

    def submit(self, *args):
        raise AssertionError('resubmission forbidden')


class DurableTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.db = str(Path(self.temp.name)/'fixture.sqlite')

    def crash(self, *, cancel=False):
        code = '''from execution_preparedness import Coordinator,Intent
import os,sys
class Crash:
 evidence_kind='INJECTED_FIXTURE_NOT_TESTNET'
 def submit(self,intent,cid,oid):
  if sys.argv[2]=='cancel':return {'id':'fixture-1','clientOrderId':cid,'symbol':intent['symbol'],'status':'open','filled':'0.0004'}
  os._exit(23)
 def cancel(self,*args):os._exit(24)
c=Coordinator(sys.argv[1],Crash(),lambda:10000)
c.submit(Intent('durable'))
c.cancel('durable')
'''
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONPATH=str(PRIOR))
        p = subprocess.run([sys.executable,'-B','-c',code,self.db,'cancel' if cancel else 'submit'],
                           cwd=HERE,env=env,capture_output=True,timeout=10)
        self.assertEqual(p.returncode, 24 if cancel else 23)

    def test_process_exit_after_submit_commit_recovery_never_resubmits(self):
        self.crash()
        adapter = Adapter({})
        c = Coordinator(self.db, adapter, lambda:20000)
        self.addCleanup(c.close)
        self.assertEqual(c.get('durable')['state'],'SUBMIT_UNKNOWN')
        c.submit(Intent('durable'))
        self.assertEqual(c.reconcile('durable')['state'],'FILLED')
        c.submit(Intent('durable'))
        self.assertEqual(adapter.calls,['query'])

    def test_process_exit_after_cancel_keeps_partial_fill(self):
        self.crash(cancel=True)
        adapter = Adapter({'status':'canceled','filled':'0.0004'})
        c = Coordinator(self.db, adapter, lambda:20000)
        self.addCleanup(c.close)
        self.assertEqual(c.get('durable')['state'],'CANCEL_UNKNOWN')
        value = c.reconcile('durable')
        self.assertEqual((value['state'],value['filled']),('CANCELED','0.0004'))
        self.assertEqual(adapter.calls,['query'])

    def test_unknown_queries_keep_original_retry_budget_across_restarts(self):
        self.crash()
        adapter = Adapter(TimeoutError('fixture'))
        for i in range(10):
            c = Coordinator(self.db,adapter,lambda:20000+i*2000)
            value = c.reconcile('durable')
            c.close()
        self.assertEqual(value['state'],'SUBMIT_UNKNOWN')
        self.assertEqual(value['attempts'],6)
        self.assertEqual(value['error_category'],'RECONCILE_BUDGET_EXHAUSTED')
        self.assertEqual(len(adapter.calls),5)


if __name__ == '__main__':
    import io
    stream=io.StringIO()
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(DurableTests))
    evidence={'kind':'REUSED_FIXTURE_ONLY_PROCESS_RESTART','network_requests':0,'real_orders':0,
              'testnet_orders':0,'tests':result.testsRun,'passed':result.wasSuccessful(),
              'source':str(PRIOR/'execution_preparedness.py'),
              'source_sha256':hashlib.sha256((PRIOR/'execution_preparedness.py').read_bytes()).hexdigest(),
              'log':stream.getvalue()}
    with (HERE/'durable-existing-fixture-tests.json').open('x') as f:json.dump(evidence,f,indent=2);f.write('\n')
    print(json.dumps(evidence,indent=2))
    raise SystemExit(not result.wasSuccessful())
