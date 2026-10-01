"""Restore the actual producer preimage into an isolated path and exercise it."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import types
from unittest.mock import patch

B=Path(__file__).resolve().parent
BASE=B/'integration/preimage/v81_information_gain_controller.py'
NEW=B/'integration/v81_information_gain_controller.py'
RUN=B/'integration/restore-drill'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def load(p,name):
 spec=importlib.util.spec_from_file_location(name,p)
 module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def main():
 sys.dont_write_bytecode=True
 RUN.mkdir(exist_ok=False)
 target=RUN/'restored_producer.py';target.write_bytes(NEW.read_bytes())
 assert sha(target)==sha(NEW)
 temp=RUN/'restored_producer.tmp'
 with temp.open('xb') as f:f.write(BASE.read_bytes());f.flush();os.fsync(f.fileno())
 os.replace(temp,target)
 assert sha(target)==sha(BASE)=='e23e4cc183c49f6842f45d6b08ca58752913800c49c7cd73b9b43f3099afeb9b'
 reader=types.ModuleType('jsonl_safe_reader');reader.iter_jsonl_stream=lambda *a,**k:iter(())
 gate=types.ModuleType('worker_dispatch_gate');gate.evaluate_worker_dispatch=lambda *a,**k: (_ for _ in ()).throw(AssertionError('unexpected real gate'))
 with patch.dict(sys.modules,{'jsonl_safe_reader':reader,'worker_dispatch_gate':gate}):
  reference=load(BASE,'preimage_reference');restored=load(target,'restored_reference')
 data=json.loads((B/'research/behavior-operator-sign/synthetic-producer-raw.json').read_bytes())
 escrow=data['preimage']['empty_price_change_synthetic_escrow']
 assert all(set(r['relative_returns'].values())=={0.0} for r in escrow['records'])
 results=[]
 for operator in reference.operator_ids():
  for horizon in (1,4,12):
   model={'operator_id':operator,'horizon_hours':horizon,'minimum_events':60,'response':'reversal'}
   expected=reference.fast_screen(model,escrow);actual=restored.fast_screen(model,escrow)
   assert expected==actual
   results.append({'operator':operator,'horizon':horizon,'behavior_equal':True,'result':actual})
 state=RUN/'state.json';state.write_text(json.dumps({'phase':'ORTHOGONAL_FRONTIER_EXHAUSTED','family_trials':[]}))
 before=state.read_bytes();restored.STATE=state;restored.LATEST_REPORT=RUN/'report.json'
 for _ in range(2):
  def forbidden(*a,**k):raise AssertionError('terminal recovery attempted work')
  with patch.object(restored,'worker_ready',side_effect=forbidden),patch.object(restored,'build_precommit',side_effect=forbidden):
   report=restored._refresh_locked()
  assert report['candidate'] is None and state.read_bytes()==before
 result={'restored_sha256':sha(target),'restored_behavior_cases':len(results)+2,'cases':results,
  'terminal_replay_preserved':True,'production_mutation':False,'economic_or_model_calls':0,
  'scope':'real preimage bytes restored to isolated filesystem, legacy evaluator and terminal-state behavior; not production database rewind'}
 with (B/'sign-restore-result.json').open('x') as f:json.dump(result,f,indent=2)
 print(json.dumps(result))

if __name__=='__main__':main()
