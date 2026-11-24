"""Exact reviewed diagnostic binding, using the production consumer in isolation."""
from pathlib import Path
import json
import sys
import tempfile
import unittest
sys.path[:0]=[str(Path(__file__).resolve().parent)]
from test_r41_feedback_reception import document
from test_windows_supply_core import fixture, put, result_event
import consume_feedback as F
import supply_core as S

ROOT=Path(__file__).resolve().parents[1]
CD9B='cd9b98566d46b166f0020fc32e539c34a87d8b584b03362a162a2bf749af0651'
DC0E='dc0ed4df126c096113bf49d2af3a2edfd1812196d635d14931bd963c5b436eab'

class ExactDiagnosticPolicy(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.root=fixture(Path(self.tmp.name))
  self.policy=json.loads(((ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'feedback_policy.template.json').read_bytes())
  put(self.root/'freeze/feedback_policy.json',self.policy)
 def row(self):
  return dict(result_event(1,'dry-2588afb264d723864da7a0ce8ee031fc'),package_sha256=CD9B,
   strategy_class='QFDiagShort1mV3',event_id='round-9a17d6b1')
 def state(self):return S.load(self.root/'state/feedback_consumed.json')
 def wait(self,*args,**kw):return []
 def test_old_wait_disposes_once_preserving_other_reserved_parent(self):
  row=self.row();key=F.result_key(row)
  other=dict(result_event(1,'dry-0c19ee321aaef9b9092dd8068f9823c3'),package_sha256=DC0E,
   strategy_class='QFDiagPulse1m',event_id='round-7e11ba5cb7b9bc54cd97377c1cfb1ef71169b44e7c9df43c4b40226774c901c2')
  other_key=F.result_key(other);reserved={'status':'SUCCESSOR_RESERVED','parent':{'event_id':other['event_id'],
   'result_key':other_key,'run_id':other['run_id'],'package_sha256':DC0E,'trade_id':1,'result_type':'ROUND_CLOSED','sequence':1}}
  old={'run_id':row['run_id'],'event_id':row['event_id'],'sequence':1,'result':'NO_UNTRIED_FROZEN_IS_CANDIDATE'}
  put(self.root/'state/feedback_consumed.json',{'pending_result':{'event':row},
   'result_events':{key:old},'successor_followups':{other_key:reserved}})
  first=F.consume(self.root,document([row,other]),self.wait)
  self.assertEqual(first['diagnostic_no_action'],1)
  self.assertEqual(self.state()['successor_followups'][key]['status'],'NO_ACTION_DIAGNOSTIC')
  observed=self.state()['successor_followups'][other_key]
  self.assertEqual({k:observed[k] for k in reserved},reserved)
  self.assertEqual(observed['successor_observation'],{'state':'UNKNOWN','reason':'reservation_candidates'})
  self.assertEqual(observed['successor_completion'],'UNKNOWN')
  self.assertIsInstance(observed['completion_observed_at'],str)
  self.assertEqual(set(observed)-set(reserved),{'successor_observation','successor_completion','completion_observed_at'})
  first_observation=observed
  self.assertEqual(self.state()['result_events'][key],old)
  second=F.consume(self.root,document([other,row,row]),self.wait)
  self.assertEqual(second['diagnostic_no_action'],0)
  self.assertNotIn('pending_result',self.state())
  self.assertEqual(self.state()['successor_followups'][other_key],first_observation)
  self.assertEqual(second['applied_results'],0)
  self.assertEqual(S.jobs(self.root),[])
 def test_wrong_package_or_class_not_diagnostic(self):
  for change in ({'package_sha256':DC0E},{'strategy_class':'QFDiagPulse1m'}):
   with self.subTest(change=change):self.assertIsNone(F._diagnostic_policy(self.root,dict(self.row(),**change)))
 def test_policy_retains_existing_binding_and_no_pulse_binding(self):
  bindings=self.policy['diagnostic_packages']
  self.assertEqual(len(bindings),2)
  self.assertEqual({b['package_sha256']for b in bindings},{CD9B,'c52157ffaba11dab6330f5734334e55675d805a8b7b922c423784cb24bc84eb5'})
  self.assertEqual({b['strategy_class']for b in bindings},{'QFDiagShort1mV3'})

if __name__=='__main__':unittest.main()
