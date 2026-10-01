"""Isolated admission behavior probe using deployed imports; never dispatches."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile

D=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909')
B=D/'integrated-20260912'
LIVE=Path('/opt/quant-fabric/10_scripts')
candidate='--live' not in sys.argv
sys.path.insert(0,str(LIVE))
if candidate:sys.path.insert(0,str(B/'source/10_scripts'))
import blind_hypothesis_admission as contract
import safe_task_ingestion as ingestion
import observer_candidate_bridge as bridge

raw=json.loads((B/'research-context.json').read_text())
original=json.loads((D/'continuation-20260912/discovery-003.json').read_text())['tasks']['hermes-cross-asset-blind-hypothesis-20260912-003']['tasks.jsonl'][0]['record']
results=[]
with tempfile.TemporaryDirectory(prefix='qf-blind-admission-fixture-') as temp:
    root=Path(temp);(root/'14_ledgers').mkdir()
    state=copy.deepcopy(raw['precommit']);state['phase']='HYPOTHESIS_PENDING'
    state_path=root/'14_ledgers/v81_information_gain_state.json'
    state_path.write_text(json.dumps(state))
    task=bridge.build_task('v81_blind_hypothesis',bridge.HANDLER_MAP['v81_blind_hypothesis'],
                           '20260912',candidate=state['pending_candidate'])
    serialized=json.loads(json.dumps(task,ensure_ascii=True))
    contract.validate_admission(serialized,root)
    results.append({'case':'actual_bridge_serialized_precommit','pass':True,
                    'task_sha256':contract.digest(serialized),'source_scope':'historical public input in isolated pending fixture'})
    # Calling the real semantic entry exercises the installed call graph, with
    # ROOT redirected only for the temporary precommit. No task writer runs.
    old_root=ingestion.ROOT;ingestion.ROOT=root
    try:
        ingestion.validate_task_semantics(serialized)
        results.append({'case':'real_admission_semantics_valid_fixture','pass':True})
        for name,payload in [('original_003',original),('changed_task_identity',dict(serialized,task_id='renamed-duplicate'))]:
            try:ingestion.validate_task_semantics(payload)
            except ValueError as exc:
                results.append({'case':name,'pass':contract.CONTRACT in str(exc),'error':str(exc)})
            else:raise AssertionError(name+' unexpectedly accepted')
        state['phase']='ORTHOGONAL_FRONTIER_EXHAUSTED';state_path.write_text(json.dumps(state))
        try:ingestion.validate_task_semantics(serialized)
        except ValueError as exc:results.append({'case':'terminal_replay','pass':True,'error':str(exc)})
        else:raise AssertionError('terminal accepted')
    finally:ingestion.ROOT=old_root
# Exact production dry-run entry, original payload only. Existing duplicate
# state is irrelevant: malformed semantics are checked before dedup.
dry=ingestion.ingest_tasks([original],source='builder-isolated-contract-probe',dry_run=True,write_evidence=False)
errors=dry['manifest']['errors']
assert errors and contract.CONTRACT in errors[0]['error'],dry
assert not dry['manifest']['ingested'] and not dry['manifest']['canonical_transaction']
assert dry['evidence_path'] is None
results.append({'case':'actual_ingestion_dry_run_invalid_original','pass':True,'errors':errors,
                'canonical_transaction':None,'evidence_path':None})
assert all(x['pass'] for x in results)
print(json.dumps({'cases':results,'candidate':candidate,'task_dispatches':0,'model_calls':0,
                  'economic_evidence_delta':0,'ingestion_path':ingestion.__file__,
                  'ingestion_sha256':hashlib.sha256(Path(ingestion.__file__).read_bytes()).hexdigest()},indent=2))
