"""Local-only sidecar inventory for parent integration, not self-acceptance."""
import datetime
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent

if __name__ == '__main__':
    files = []
    for p in sorted(HERE.rglob('*')):
        if not p.is_file() or '__pycache__' in p.parts or p.name == 'delivery.json':
            continue
        raw = p.read_bytes()
        if p.suffix == '.py':compile(raw, str(p), 'exec')
        files.append({'path':str(p.relative_to(HERE)), 'bytes':len(raw),
                      'sha256':hashlib.sha256(raw).hexdigest()})
    report = {
        'mission':'CODEX-QUANT-ROOT-ASCENT-20260909',
        'batch':'QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1',
        'continuation':'CONTINUATION-01', 'scope':'execution-readiness/',
        'generated_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'status':'LOCAL_CANDIDATE_READY_FOR_PARENT_REVIEW',
        'deployed':False, 'independent_acceptance':'NOT_RUN',
        'production_writes':0, 'exchange_requests':0, 'real_orders':0,
        'candidate':json.loads((HERE/'candidate/identity.json').read_text()),
        'native_tests':{'tests':19,'passed':True,'reference':'native-full-candidate-tests.json'},
        'durable_fixture_tests':{'tests':3,'passed':True,'reference':'durable-existing-fixture-tests.json'},
        'economic_evidence_delta':0,
        'owner_action_now':'NONE_FOR_THIS_SIDECAR',
        'remaining_live_use_conditions':'See HANDOFF.md; do not convert historical canary scope or offline tests into current trading authority.',
        'files':files,
    }
    raw=(json.dumps(report,ensure_ascii=False,indent=2)+'\n').encode()
    with (HERE/'delivery.json').open('xb') as f:f.write(raw)
    print(json.dumps({'path':str(HERE/'delivery.json'),'sha256':hashlib.sha256(raw).hexdigest(),'files':len(files)},indent=2))
