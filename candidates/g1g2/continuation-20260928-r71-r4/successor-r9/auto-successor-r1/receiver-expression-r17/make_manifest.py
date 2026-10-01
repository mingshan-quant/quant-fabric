"""Local candidate custody only; not a signed acceptance manifest."""
import hashlib
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT_REL=Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/receiver-expression-r17')

def main():
    paths=sorted((HERE/'candidate').glob('*.py'))
    artifacts={p.name:dict(path=str(ROOT_REL/'candidate'/p.name),
        sha256=hashlib.sha256(p.read_bytes()).hexdigest(),bytes=p.stat().st_size) for p in paths}
    files=[HERE/'DELIVERY.md',HERE/'render_config.py',HERE/'record_tests.py',HERE/'test_receiver17.py',
        HERE/'test-inputs.json',HERE/'capture_readonly.py',HERE/'freeze_test_inputs.py',HERE/'make_manifest.py',
        HERE/'evidence/hub-readonly-20260930T093053Z.json',
        HERE/'tests/20260930T094639583554Z/result.json',HERE/'tests/20260930T094639583554Z/stderr.txt']
    source_set=hashlib.sha256(json.dumps(artifacts,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    result=dict(schema_version='receiver17_candidate_custody_v1',status='LOCAL_TESTED_NOT_REVIEWED_NOT_ACCEPTED',
        artifacts=artifacts,candidate_set_sha256=source_set,
        supporting_files=[dict(path=str(p.relative_to(HERE)),sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
                               bytes=p.stat().st_size) for p in files],tests_passed=15,
        independent_acceptance=False,Root_writes=False,paid_calls=0,new_resource=False,new_policy=False,quota_reset=False)
    data=(json.dumps(result,sort_keys=True,indent=2)+'\n').encode()
    path=HERE/'candidate-manifest.json'
    with path.open('xb') as stream:stream.write(data)
    print(json.dumps(dict(path=str(path),sha256=hashlib.sha256(data).hexdigest(),candidate_set_sha256=source_set,
                         artifacts=artifacts,tests_passed=15)))

if __name__=='__main__':main()
