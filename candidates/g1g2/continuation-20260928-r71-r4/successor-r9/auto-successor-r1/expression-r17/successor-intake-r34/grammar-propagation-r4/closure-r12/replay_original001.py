"""Read-only historical task rebuild through actual accepted I/M/MC sources."""
import hashlib
import json
import os
from pathlib import Path
import types

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34'
HERE=Path(__file__).resolve().parent

def read(path):
    if path.resolve()!=path or not path.is_file():raise ValueError('replay:physical_file')
    with path.open('rb') as f:body=f.read(2097153)
    if len(body)>2097152:raise ValueError('replay:bounded_file')
    return body

def main():
    if HERE!=BASE/'grammar-propagation-r4/closure-r12':raise ValueError('replay:actual_namespace')
    path=BASE/'installed_sources34.py';body=read(path)
    if hashlib.sha256(body).hexdigest()!='a081b52fd99382d35b872b694dca514cc9e5f22e3c70e44ead7abbc61242b211':
        raise ValueError('replay:factory_pin')
    factory=types.ModuleType('_original001_factory');factory.__file__=str(path)
    exec(compile(body,str(path),'exec',dont_inherit=True),factory.__dict__)
    _,proof=factory.installed(ROOT,BASE/'grammar-propagation-r4/pending-consumer-r8/deployment/runtime-review/manifest.json',
        'a084a69e8c06bfe3c919e1d424c8b9b76a64e064cfc6254c1ced1665f076e5f6')
    import research_development_supply as supply
    folder=ROOT/'11_packages/research_supply/economic-loop-c01-finite-governed-successor-12'
    policy_bytes=read(folder/'policy.json');request_bytes=read(folder/'requests/001/request.json')
    policy=json.loads(policy_bytes);request=json.loads(request_bytes)
    if hashlib.sha256(policy_bytes).hexdigest()!='cd29b64e4d4f4a1831650bc809f5407481ae3dfc70c61ef1e37a1600ee43821c':
        raise ValueError('replay:policy12_pin')
    if hashlib.sha256(request_bytes).hexdigest()!='45142891ad6e5064e51749d1ce1b6f8157c914521c93e96990dd02787cae0aba':
        raise ValueError('replay:old_request001_pin')
    template=supply.load(supply.checked(ROOT,policy['template']))
    actual=supply._proposal_interface(policy,ROOT).build_request(ROOT,policy,request['sequence'],
        request['context'],template['model_observations'])
    if supply.encoded(actual)!=supply.encoded(request['task']):raise ValueError('replay:historical_task_changed')
    factory.recheck(ROOT,proof)
    if read(folder/'policy.json')!=policy_bytes or read(folder/'requests/001/request.json')!=request_bytes:
        raise ValueError('replay:history_changed')
    value=dict(schema_version='actual_original001_interface_replay_v1',task_id=actual['task_id'],
        exact_task_bytes=True,request_sha256=hashlib.sha256(request_bytes).hexdigest(),
        source_proof=proof,paid_calls=0,reservation=False,dispatch=False,production_write=False,
        semantic_admission=False,economic_evidence=False)
    raw=(json.dumps(value,sort_keys=True,indent=2)+'\n').encode()
    output=HERE/'original001-interface-replay.actual.json'
    with output.open('xb') as f:
        os.fchmod(f.fileno(),0o600);f.write(raw);f.flush();os.fsync(f.fileno())
    print(json.dumps(dict(path=str(output.relative_to(ROOT)),sha256=hashlib.sha256(raw).hexdigest(),
        exact_task_bytes=True,paid_calls=0,dispatch=False)))

if __name__=='__main__':main()
