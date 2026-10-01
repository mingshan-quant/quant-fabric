"""Freeze the bounded pre-receipt integration handoff, not a release."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
PUB=HERE.parents[1]


def item(p):
    raw=p.read_bytes()
    return {'path':str(p.relative_to(PUB)),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}


if __name__=='__main__':
    tests=json.loads((HERE/'tests.json').read_bytes())
    assert tests['passed']
    assert not (HERE/'stage-v123').exists()
    facts=json.loads((HERE/'base-readonly.json').read_bytes())
    delivery={'schema_version':'worker123_pre_receipt_adapter_delivery_v1','at':datetime.now(timezone.utc).isoformat(),
              'status':'BASE_VERIFIED_ADAPTER_READY_AWAITING_MAIN_FROZEN_RECEIPT','candidate_collected':False,
              'formal_stage_created':False,'production_writes':0,'dispatch':False,'model_calls':0,'independent_acceptance':False,
              'diagnostic_only':True,'launcher_fix_claimed':False,'failed122_proposal_modified':False,
              'fresh_base_cutoff':facts['at'],'native_gate_snapshot':facts['gate']['decision'],'tests':tests,
              'interface':'targets/v123/API.md','remaining':['Main frozen123 receipt and exact package','Exact-candidate 34-test suite','Fresh under-lock production dryrun by main'],
              'files':[item(p) for p in sorted(HERE.rglob('*')) if p.is_file() and not p.name.startswith('.') and '__pycache__' not in p.parts],
              'reused_immutable_dependencies':[item(PUB/'prepare_publication.py'),item(PUB/'targets/v122/publish_worker_v122.py'),item(PUB/'targets/v122/test_publication122.py'),item(PUB/'targets/v122/test-fixture/worker_dispatch_gate.py')]}
    raw=(json.dumps(delivery,indent=2,sort_keys=True)+'\n').encode()
    dest=PUB/'delivery-v123.json'
    with dest.open('xb') as stream:stream.write(raw)
    print(json.dumps({'path':str(dest),'sha256':hashlib.sha256(raw).hexdigest(),'files':len(delivery['files'])}))
