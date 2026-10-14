"""Close a genuinely reviewed subject for the original read-only inputs entry."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parents[1];ROOT=HERE/'root'
sys.path.insert(0,str(HERE/'runtime/original-intake'))
import research_deterministic_grant as g
PREFIX='04_reports/finite-research187-20261014-r1'
def ref(rel): return {'path':rel,'sha256':g.sha((ROOT/rel).read_bytes())}
def put(rel,obj):
 p=ROOT/rel
 with p.open('xb') as f:f.write(g.encoded(obj))
 return ref(rel)
def main():
 refs=json.loads((HERE/'metadata/FROZEN_SUBJECT_REFS.json').read_bytes())
 manifest=g.obj(ROOT,refs['manifest']);scope=manifest['deterministic_issuer_delegation']
 criteria=g.obj(ROOT,refs['criteria'])
 for layer in ('p0','p1','p2'):
  review=g.obj(ROOT,ref(PREFIX+'/'+layer+'.json'))
  assert review['status']=='PASS' and review['subject_manifest_sha256']==refs['manifest']['sha256']
 judges=[]
 for name in ('research_deterministic_grant.py','research_development_supply_contract.py','hermes_deterministic_intake.py'):
  p=HERE/'runtime/original-intake'/name
  judges.append({'path':'runtime/original-intake/'+name,'sha256':g.sha(p.read_bytes()),'exact_original_reuse':True})
 attestation=put(PREFIX+'/runtime-attestation.json',{
  'active_root_sha256':criteria['active_root_sha256'],'review_scope':manifest['review_scope'],
  'criteria_sha256':refs['criteria']['sha256'],'scope_sha256':g.sha(g.encoded(scope)),
  'judge_runtime_mutated_after_criteria_freeze':False,'observed_utc':datetime.now(timezone.utc).isoformat(),
  'judge_runtime_scope':'The unchanged original grant/contract/intake source used for source validation; no claim about production native judge parent or backend',
  'exact_judge_sources':judges,'actual_native_parent_attested':False,
  'original_current_Root_provenance':'a16fd01 actual read-only Root pointer/v9 bytes; native Root identity must independently match',
  'original_failed_candidate_preserved':True})
 spec={name:refs[name] for name in ('manifest','criteria')}
 spec.update({layer:ref(PREFIX+'/'+layer+'.json') for layer in ('p0','p1','p2')})
 spec.update(judge_runtime_attestation=attestation,scope_before_sha256=None)
 spec_ref=put(PREFIX+'/intake-spec.json',spec)
 (HERE/'metadata/FINAL_INTAKE_INPUT_REFS.json').write_bytes(g.encoded({'schema':'new_finite_subject_original_six_inputs_v1',
  **spec,'spec':spec_ref,'source_only':True,'native_scope_before_recheck_required':True}))
 print(json.dumps({'spec':spec_ref,'six_inputs':spec},sort_keys=True))
if __name__=='__main__':main()
