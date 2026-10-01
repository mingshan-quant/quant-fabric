"""Freeze the124 pre-receipt local interface, not a candidate release."""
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
    assert tests['passed']
    assert not (HERE/'stage-v124').exists()
    facts=json.loads((HERE/'base-readonly.json').read_bytes())
    result={'schema_version':'worker124_pre_receipt_adapter_delivery_v1','at':datetime.now(timezone.utc).isoformat(),
            'status':'BASE123_COHERENT_ADAPTER_READY_AWAITING_FROZEN124_RECEIPT',
            'intended_scope':'MODEL_TRANSPORT_REPAIR_PROOF_PENDING','diagnostic_only':False,
            'candidate_collected':False,'formal_stage_created':False,'runtime_transport_proved':False,
            'production_writes':0,'dispatch':False,'model_calls':0,'independent_acceptance':False,
            'fresh_base_cutoff':facts['at'],'base_custody_requires_running123':False,
            'publication_requires_fresh_native_idle_gate':True,'tests':tests,
            'files':[entry(p) for p in sorted(HERE.rglob('*')) if p.is_file() and not p.name.startswith('.') and '__pycache__' not in p.parts],
            'immutable_dependencies':[entry(PUB/'prepare_publication.py'),entry(PUB/'targets/v123/publish_worker_v123.py'),
                                      entry(PUB/'targets/v123/test_frozen123.py'),entry(PUB/'targets/v123/test-fixture/worker_dispatch_gate.py')],
            'next_consumer':'Main/Kepler frozen124 receipt; main owns publication, native activation and repair proof',
            'gaps':['Frozen124 candidate not received','Exact-candidate suite not run','No real Windows rollback or model transport proof']}
    raw=(json.dumps(result,indent=2,sort_keys=True)+'\n').encode()
    path=HERE/'delivery-v124.json'
    with path.open('xb') as stream:stream.write(raw)
    print(json.dumps({'delivery':str(path),'sha256':hashlib.sha256(raw).hexdigest(),'files':len(result['files'])}))
