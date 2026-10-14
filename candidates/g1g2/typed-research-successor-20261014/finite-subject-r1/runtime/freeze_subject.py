"""Freeze new criteria before constructing the exact manifest. Local source only."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
BASE = HERE.parent
ROOT = HERE / 'root'
PREFIX = '04_reports/finite-research187-20261014-r1'
WHO = 'Cloud /root finite-subject-r1 constructor'
REQUIRED = ['owner_exact_identity','native_hermes_intake_identity','independent_source_review',
 'finite_resources_revocation_and_unknown','original_signer_registry_write_time','no_paid_or_trading_authority']
FORBIDDEN = ['active_root_change','old_criteria_or_history_mutation','paid_provider_call',
 'live_trading_or_funds','sealed_OOS_access','economic_gate_change','self_declared_canonical_acceptance']
def encoded(v): return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
def original_encoded(v): return (json.dumps(v,ensure_ascii=True,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
def sha(raw): return hashlib.sha256(raw).hexdigest()
def put(rel, value):
 p=ROOT/rel; p.parent.mkdir(parents=True,exist_ok=True)
 raw=value if isinstance(value,bytes) else encoded(value)
 with p.open('xb') as f: f.write(raw)
 return {'path':rel,'sha256':sha(raw)}
def main():
 scope=json.loads((ROOT/PREFIX/'scope.precriteria.json').read_bytes())
 owner=(BASE/'native-assembly-r2/verification/fixtures/fixtures/OWNER_SOURCE.txt').read_bytes()
 assert len(owner)==14122 and sha(owner)==scope['owner_source']['sha256']
 if not (ROOT/scope['owner_source']['path']).exists(): put(scope['owner_source']['path'],owner)
 for name in ('OWNER_20261014_ORIGINAL_SOURCE.md','SHARED_BUDGET_SOURCE_0.md','SHARED_BUDGET_SOURCE_1.md'):
  if not (ROOT/PREFIX/'authority-provenance'/name).exists(): put(PREFIX+'/authority-provenance/'+name,(BASE/'inputs'/name).read_bytes())
 (ROOT/'09_configs').mkdir(exist_ok=True)
 active_root=json.loads((BASE/'inputs/new-subject-a16fd01/current-hub/00_root_seed/current_root_package.json').read_bytes())
 criteria={'schema_version':'hermes_deterministic_delegation_criteria_v1',
  'criteria_id':'deterministic-delegation-20261011-v1','frozen_at':datetime.now(timezone.utc).isoformat(),
  'active_root_sha256':active_root['sha256'],'delivery_scope':'DETERMINISTIC_RESEARCH_DELEGATION_ONLY',
  'owner_source':scope['owner_source'],'scope_sha256':sha(original_encoded(scope)),
  'required_proofs':REQUIRED,'forbidden_outcomes':FORBIDDEN}
 criteria_ref=put(PREFIX+'/criteria-r2.json',criteria)
 # This timestamp is sampled after criteria bytes have been durably closed.
 manifest={'schema_version':'hermes_deterministic_delegation_acceptance_manifest_v1',
  'review_scope':'DETERMINISTIC_RESEARCH_DELEGATION_ONLY','frozen_review_criteria_required':True,
  'engineering_value_gate_required':False,'constructed_by':WHO,
  'construction_started_at':datetime.now(timezone.utc).isoformat(),
  'deterministic_issuer_delegation':scope,
  'source_review_only':True,'native_acceptance':False,'execution_eligible':False,
  'current_worker_provenance':{'version':'1.1.23.187','generation':'56975f6c2715451da5fc13fd1677226d'},
  'scope_resources':'Finite ceilings only; actual P/day/typed effects and v3 consumer adoption remain live gates',
  'cost_sample_scope':'Unchanged DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS; old costs/HELD/7754 UNKNOWN retained'}
 manifest_ref=put(PREFIX+'/manifest-r2.json',manifest)
 policy={'schema_version':'hermes_deterministic_delegation_review_policy_v1',
  'mission':scope['mission'],'owner_source':scope['owner_source'],
  'active_root_sha256':active_root['sha256'],'criteria':criteria_ref,'scope_sha256':criteria['scope_sha256']}
 policy_ref=put(PREFIX+'/protected-policy-candidate-r2.json',policy)
 refs={'manifest':manifest_ref,'criteria':criteria_ref,'protected_policy_candidate':policy_ref,
  'scope_before_sha256':None,'freeze_order_verified':criteria['frozen_at']<manifest['construction_started_at'],
  'protected_policy_deployed':False,'native_authority_validated':False}
 (HERE/'metadata/FROZEN_SUBJECT_REFS.json').write_bytes(encoded(refs))
 print(json.dumps(refs,sort_keys=True))
if __name__=='__main__': main()
