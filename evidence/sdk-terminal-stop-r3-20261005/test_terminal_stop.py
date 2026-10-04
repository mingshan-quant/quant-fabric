"""New exact alias only, synthetic native result bytes; no SDK/provider/import."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from datetime import datetime,timezone
from unittest.mock import patch
import engineering_adapter as A
import sdk_executor as S

NORMAL='text_response(finish_reason=stop)'
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.engine=object.__new__(A.Adapter);self.engine.root=self.root
    def terminal(self,event):
        p=self.root/'04_reports/synthetic/result.jsonl';p.parent.mkdir(parents=True,exist_ok=True);b=json.dumps(event).encode();p.write_bytes(b)
        return self.engine.terminal({'path':'04_reports/synthetic/receipt.json'},{'result_slice':{'file':'result.jsonl','bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}})
    def event(self,reason=NORMAL,observations=None,**changes):
        r=dict(completed=True,failed=False,turn_exit_reason=reason);r.update(changes)
        return S.result_event(r,['stop'] if observations is None else observations,'SYNTHETIC_NOT_NATIVE')
    def test_exact_native_reason_accepts_and_preserves_raw_reason(self):
        event,code=self.event();self.assertEqual(code,0);self.assertEqual(event['turn_exit_reason'],NORMAL)
        self.assertEqual(self.terminal(event),event);self.assertIsNone(event['actual_cost'])
    def test_nonexact_reason_never_matches_by_prefix_or_substring(self):
        for reason in ['text_response(finish_reason=length)','text_response(finish_reason=stop) extra','prefix text_response(finish_reason=stop)','text_response(finish_reason=STOP)','text_response(finish_reason=stop)\n','max_iterations_reached(1/1)','incomplete','exception',None]:
            with self.subTest(reason=reason):
                event,code=self.event(reason);self.assertEqual(code,2)
                with self.assertRaisesRegex(ValueError,'sdk_terminal_incomplete_or_unknown'):self.terminal(event)
    def test_independent_provider_and_boolean_terminal_facts_still_required(self):
        cases=[([],{}),(['length'],{}),(['stop','stop'],{}),(['stop'],{'completed':False}),(['stop'],{'completed':1}),(['stop'],{'failed':True}),(['stop'],{'failed':None})]
        for observations,changes in cases:
            with self.subTest(observations=observations,changes=changes):
                event,code=self.event(observations=observations,**changes);self.assertEqual(code,2)
                with self.assertRaisesRegex(ValueError,'sdk_terminal_incomplete_or_unknown'):self.terminal(event)
    def test_financial_hold_and_interface_pins_unchanged_in_effect(self):
        with patch.object(A,'read',side_effect=AssertionError('NO_RESOURCE_READ')):
            with self.assertRaisesRegex(ValueError,'FINANCIAL_ADMISSION_HELD'):A.Adapter.resource(None,{}, {},{},datetime.now(timezone.utc),True)
        self.assertEqual(S.ADAPTER_SHA,hashlib.sha256(Path(A.__file__).read_bytes()).hexdigest())
        self.assertEqual(S.ENTRY_SHA,hashlib.sha256(Path(__file__).with_name('runtime_entry.py').read_bytes()).hexdigest())
if __name__=='__main__':unittest.main()
