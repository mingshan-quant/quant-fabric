"""Actual fixed wrapper reserve only, mocked requests; no install/network/SDK."""
import json
import os
from pathlib import Path
import tempfile
import unittest
import guard_bridge as B

class URL:
    host='api.deepseek.com';scheme='https';path='/chat/completions'
class Request:
    method='POST';url=URL()
    def __init__(self,tokens=8192,model='deepseek-flash'):
        self.body=json.dumps({'model':model,'max_tokens':tokens,'messages':[{'content':'FIXTURE'}]}).encode()
    def read(self):return self.body
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.calls=[]
        self.source=Path(os.environ.get('QF_OUTBOUND_BUDGET_SOURCE','/workspace/engineering-adapter-r1/originals/outbound_budget.py'))
        self.caps={'maximum_calls':1,'output_tokens':8192,'provider':'deepseek','model':'deepseek-flash','currency':'CNY','maximum_cost':'2.07'}
    def guard(self,authorize=None):return B.make_guard(self.source,self.tmp.name,'FIXTURE',self.caps,authorize or (lambda *a:self.calls.append(a)))
    def test_actual_reserve_one_and_no_refill(self):
        g=self.guard();g.reserve(Request());self.assertEqual(self.calls,[('deepseek','deepseek-flash','CNY','2.07')])
        with self.assertRaisesRegex(RuntimeError,'exhausted'):g.reserve(Request())
        self.assertEqual(g.sent,1);self.assertEqual(len(self.calls),1)
    def test_lower_resource_output_enforced(self):
        self.caps['output_tokens']=12;g=self.guard()
        with self.assertRaisesRegex(ValueError,'resource_output_ceiling'):g.reserve(Request(13))
        self.assertEqual(g.sent,0);self.assertEqual(self.calls,[])
    def test_no_new_cost_permission_from_original_constant(self):
        self.caps['maximum_cost']='0'
        with self.assertRaisesRegex(ValueError,'incompatible'):self.guard()
    def test_rejected_kernel_cas_never_refunds_original_count(self):
        def reject(*args):raise ValueError('CAS_REJECTED')
        g=self.guard(reject)
        with self.assertRaisesRegex(ValueError,'CAS_REJECTED'):g.reserve(Request())
        self.assertEqual(g.sent,1)
        with self.assertRaisesRegex(RuntimeError,'exhausted'):g.reserve(Request())
    def test_source_drift(self):
        source=Path(self.tmp.name)/'wrong.py';source.write_text('')
        with self.assertRaisesRegex(ValueError,'wrapper_source_pin'):B.make_guard(source,self.tmp.name,'FIXTURE',self.caps,lambda *a:None)
    def test_actual_model_guard_before_authorizer(self):
        g=self.guard()
        with self.assertRaisesRegex(RuntimeError,'model'):g.reserve(Request(model='wrong'))
        self.assertEqual(g.sent,0);self.assertEqual(self.calls,[])
if __name__=='__main__':unittest.main()
