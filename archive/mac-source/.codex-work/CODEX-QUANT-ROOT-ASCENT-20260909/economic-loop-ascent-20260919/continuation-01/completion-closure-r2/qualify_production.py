"""Read-only custody of actual129 failure plus isolated source-preflight tests."""
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from build_candidate import HERE, enc, freeze, sha

CONTAINER_SHA = 'a7ed3428b647f1d5bc8570597cbd793fe12fc37e17d9ecb50538161c98b7699a'
RAW_SHA = 'e551671ca15db7c65909f9e89678a0229375107f21af1c6c3b1168be97428d1f'


def main():
    container = HERE.parent/'chain-evidence/20260920T002833650621Z.json'
    raw = container.read_bytes()
    assert sha(raw) == CONTAINER_SHA
    evidence = [e for e in json.loads(raw)['evidence'] if e['reference']['sha256'] == RAW_SHA]
    assert len(evidence) == 1
    ref = evidence[0]['reference']
    sys.path.insert(0, str(HERE.parent))
    import context
    code = '''
import base64,hashlib,json
from pathlib import Path
p=Path(%r); raw=p.read_bytes()
assert len(raw)==38366 and hashlib.sha256(raw).hexdigest()==%r
print(json.dumps({'data':base64.b64encode(raw).decode(),'sha256':hashlib.sha256(raw).hexdigest()}))
''' % (ref['path'], RAW_SHA)
    fetched = context.run(code, 60)
    actual = base64.b64decode(fetched['data'], validate=True)
    assert sha(actual) == RAW_SHA and len(actual) == ref['bytes']
    value = json.loads(actual)
    assert value == evidence[0]['value']
    freeze(HERE/'production-proof/actual129-raw.json', actual)
    run = value['research_artifact']['run']
    proof, usage = run['profile_proof'], value['usage']
    assert value['task_id'] == 'economic-loop-supply-c01-20260919-repair2-idea-01'
    assert proof['model_requests'] == proof['request_attempts'] == proof['wire_requests'] == 1
    assert proof['tool_schemas'] == 0 and proof['request_max_tokens'] == 8192
    assert proof['selected_provider'] == 'deepseek-official'
    assert proof['selected_model'] == proof['wire_policy']['model'] == 'deepseek-flash'
    assert proof['wire_policy']['thinking'] == 'enabled' and proof['wire_policy']['reasoning_effort'] == 'low'
    assert proof['failure'] == 'QF_TOKEN_LIMIT_REACHED' and proof['completed'] is False
    assert proof['finish_kind'] == proof['turn_end_kind'] == 'max-tokens'
    assert proof['response_text_bytes'] == 0 and proof['usage']['reasoningTokens'] == 8192
    assert usage['usage_records'] == 1
    assert [usage[k] for k in ['prompt_tokens','completion_tokens','reasoning_tokens','total_tokens']] == [1966,8192,8192,10158]
    assert any(e['error'] == 'invalid_usage_provenance' and e['seq'] == 8203 for e in usage['usage_attribution_errors'])
    tests = []
    for name, command, count in [('preflight',[sys.executable,'-B','test_source_preflight.py'],3),
                                  ('pins',['node','--import','./fixture/deny_network.mjs','test_extension_pins.mjs'],3)]:
        p = subprocess.run(command, cwd=HERE, capture_output=True, timeout=60,
                           env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
        freeze(HERE/'production-proof'/(name+'.stdout.txt'), p.stdout)
        freeze(HERE/'production-proof'/(name+'.stderr.txt'), p.stderr)
        if p.returncode: raise RuntimeError(name+':'+p.stderr.decode()[-2000:])
        tests.append({'name':name,'tests':count,'returncode':p.returncode,
                      'stdout_sha256':sha(p.stdout),'stderr_sha256':sha(p.stderr)})
    result = {'schema':'worker130_actual_failure_and_source_preflight_qualification_v1',
              'status':'PASS','at':datetime.now(timezone.utc).isoformat(),
              'actual_raw':dict(ref, local_path='production-proof/actual129-raw.json'),
              'container_sha256':CONTAINER_SHA,'task_id':value['task_id'],
              'actual_guard_failure':'QF_TOKEN_LIMIT_REACHED','actual_usage_records':1,
              'actual_usage_total':10158,'actual_attribution_failure_seq':8203,
              'raw_windows_session_available':False,
              'provenance_scope':'Official released range encoding reproduces old failure and repaired attribution; exact original Windows sourceEventSeqs bytes not retained and not claimed reconstructed.',
              'completion_scope':'New source policy and official serialized wire proved offline; no native130 or paid completion claim.',
              'usage_accounting_contract':'official_session_attempt_accounting_v129',
              'additional_unique_tests':6,'tests':tests,'production_writes':0,'paid_model_calls':0,
              'independent_acceptance':False}
    freeze(HERE/'production-proof/RESULT.json', enc(result)+b'\n')
    print(json.dumps({'status':'PASS','additional_tests':6,'result':str(HERE/'production-proof/RESULT.json'),
                      'sha256':sha(enc(result)+b'\n')}))


if __name__ == '__main__': main()
