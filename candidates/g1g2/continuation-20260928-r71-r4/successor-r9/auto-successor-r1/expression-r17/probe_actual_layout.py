"""Outcome-blind actual-proposal layout probe; no admission/publication."""
from datetime import datetime, timezone
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17'
LAYOUT=Path(__file__).resolve().parent
sys.path[:0]=[str(LAYOUT),str(BASE),str(ROOT/'10_scripts')]
from proposal_layout_candidate import derive,digest
import deterministic_hypothesis_dsl as D
from research_development_supply_contract import normalize_proposal
import research_development_supply as S
from test_proposal_layout_candidate import Tests
suite=unittest.defaultTestLoader.loadTestsFromTestCase(Tests)
tests=unittest.TextTestRunner().run(suite)
assert tests.wasSuccessful()
path=ROOT/'03_evidence/inbox/2026-09-30T12-26-50_local-01_7e3b278d97cf_deepseek_harness_real_research_local-01_20260930T122648Z.json'
data=path.read_bytes();pin='fd33efaff38db065556b7b69d65a72e22a03a4b3e18440320ead1ee12dbe77b2'
assert hashlib.sha256(data).hexdigest()==pin
e=json.loads(data);e=e.get('evidence',e);model=e['model_response']
original=model['freqtrade_followup']['execution_contract']
failure=None
try:D.validate_execution_contract(original)
except ValueError as exc:failure=str(exc)
assert failure=='feature_basis_dev.transform_0.feature_not_prior:ratio_mean'
derived,receipt=derive(original);validated=D.validate_execution_contract(derived)
corrected=copy.deepcopy(model);corrected['freqtrade_followup']['execution_contract']=derived
request=json.loads((ROOT/'11_packages/research_supply/economic-loop-c01-finite-governed-successor-10/requests/002/request.json').read_bytes())
decision_path=ROOT/'11_packages/research_supply/economic-loop-c01-finite-governed-successor-10/requests/002/decision.json'
decision_before=decision_path.read_bytes()
assert hashlib.sha256(decision_before).hexdigest()=='a8378f9abc48ff1f86ee81c52554a67d0db83edf82ee9150cc094ac0ae3fa1ba'
policy=json.loads((ROOT/'11_packages/research_supply/economic-loop-c01-finite-governed-successor-10/policy.json').read_bytes())
history=S.canonical_request(ROOT,request['task']['task_id'],policy['canonical_floor'])
authenticated=S.received_proposal(ROOT,request,history)
assert authenticated['status']=='RECEIVED' and authenticated['reference']['sha256']==pin
scope=request['context']['material_projection']['feature_scope']
normalized=normalize_proposal(corrected,prior_keys=set(),validate_dsl=D.validate_execution_contract,feature_scope=scope)
out=BASE/'layout-actual-candidate-r2';out.mkdir(exist_ok=True)
(out/'derived-contract.json').write_text(json.dumps(derived,ensure_ascii=False,indent=2)+'\n')
record=dict(at=datetime.now(timezone.utc).isoformat(),source=dict(path=str(path),sha256=pin),
    production_dsl_sha256=hashlib.sha256(Path(D.__file__).read_bytes()).hexdigest(),
    original_failure=failure,derivation=receipt,derived_validation='PASS',actual_feature_scope_validation='PASS',
    normalized_execution_key=normalized['execution_key'],original_hypothesis_unchanged=normalized['hypothesis']==model['hypothesis'],
    tests=dict(run=tests.testsRun,failures=len(tests.failures),errors=len(tests.errors)),
    original_decision_sha256=hashlib.sha256(decision_before).hexdigest(),
    original_decision_unchanged=decision_path.read_bytes()==decision_before,
    authenticated_original_reference={k:authenticated['reference'][k]for k in ('task_id','claim_id','commit_seq','sha256')},
    dedup='NOT_EVALUATED_EMPTY_SET_COMPATIBILITY_PROBE_ONLY',automatic_replay=False,dispatch=False,model_call=False,
    economic_execution=False,economic_evidence=False,production_adapter_enabled=False,
    required_before_production=['independent derivation qualification','formal compatible correction/resume consumer','existing unused economic-cap binding'])
(out/'probe.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(record,ensure_ascii=False))
