"""Freeze only target126's pre-receipt integration artifacts."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
PUB=HERE.parents[1]


def entry(path):
    raw=path.read_bytes()
    return {'path':str(path.relative_to(PUB)),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}


if __name__=='__main__':
    tests=json.loads((HERE/'tests.json').read_bytes())
    predecessor=json.loads((HERE/'predecessor-integrity.after.json').read_bytes())
    assert tests['passed'] and predecessor['existing_predecessor_unchanged']
    assert not (HERE/'stage-v126').exists()
    facts=json.loads((HERE/'base-readonly.json').read_bytes())
    result={'schema_version':'worker126_pre_receipt_adapter_delivery_v1','at':datetime.now(timezone.utc).isoformat(),
            'status':'BASE125_VERIFIED_AWAITING_MAIN_FROZEN126_RECEIPT','intended_scope':'MODEL_TRANSPORT_REPAIR_PROOF_PENDING',
            'candidate_collected':False,'formal_stage_created':False,'runtime_transport_proved':False,
            'production_writes':0,'dispatch':False,'model_calls':0,'independent_acceptance':False,
            'fresh_base_cutoff':facts['at'],'tests':tests,'predecessor_integrity':predecessor,
            'files':[entry(p) for p in sorted(HERE.rglob('*')) if p.is_file() and not p.name.startswith('.') and '__pycache__' not in p.parts],
            'immutable_dependencies':[entry(PUB/'prepare_publication.py'),entry(PUB/'targets/v125/publish_worker_v125.py'),
                                      entry(PUB/'targets/v125/test_frozen125.py'),entry(PUB/'targets/v125/test-fixture/worker_dispatch_gate.py')],
            'next_consumer':'Main frozen126 receipt and closure proof; main deployment owner',
            'gaps':['No frozen126 target received','Exact-candidate suite pending','No real Windows repair/rollback proof']}
    raw=(json.dumps(result,indent=2,sort_keys=True)+'\n').encode()
    path=HERE/'delivery-v126.json'
    with path.open('xb') as stream:stream.write(raw)
    print(json.dumps({'delivery':str(path),'sha256':hashlib.sha256(raw).hexdigest(),'files':len(result['files'])}))
