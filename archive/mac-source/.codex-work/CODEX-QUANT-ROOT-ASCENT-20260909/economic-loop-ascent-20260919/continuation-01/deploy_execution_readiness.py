"""Fix inactive order-reconciliation code; never start a bot or contact a venue."""
import json
from context import B,REMOTE,run,save,stage_files

scope=B/'execution-readiness'
files=[scope/n for n in ('candidate/freqtradebot.py','candidate/freqtradebot.patch','candidate/freqtradebot.py.preimage','HANDOFF.md',
       'native-full-candidate-tests.json','durable-existing-fixture-tests.json','delivery.json')]
save('execution-readiness-stage.json',stage_files(files))
code='BASE='+repr(REMOTE)+r'''
import datetime,hashlib,importlib.util,json,os,sys
from pathlib import Path
R=Path('/opt/quant-fabric');BASE=Path(BASE);D=BASE/'execution-readiness-deployment'
spec=importlib.util.spec_from_file_location('deployment_io',BASE.parent/'program_activation.py')
io=importlib.util.module_from_spec(spec);spec.loader.exec_module(io)
target=R/'06_services/freqtrade/freqtrade-2026.8-20260902T001001+0800/freqtrade/freqtradebot.py'
assert (R/'06_services/freqtrade/freqtrade/freqtrade/freqtradebot.py').resolve()==target
assert io.sha((R/'00_root_seed/current_root_package.json').read_bytes())=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
raw=(BASE/'execution-readiness/candidate/freqtradebot.py').read_bytes()
before=(BASE/'execution-readiness/candidate/freqtradebot.py.preimage').read_bytes()
assert io.sha(before)=='aaaab618f81e1a6e497741988826f890f95f24e9e0b7cd452353e6ece24b3c16'
assert io.sha(raw)=='ee277a89483d6c6f8e5d95e94ced71531973e51bd4aa242675fb92ec88246321'
compile(raw,str(target),'exec');compile(before,str(target),'exec')
active=[]
for p in Path('/proc').glob('[0-9]*/cmdline'):
    try:args=p.read_bytes().split(b'\0')
    except OSError:continue
    if any(a in (b'trade',b'webserver') for a in args) and any(b'freqtrade' in a.lower() for a in args):
        active.append(int(p.parent.name))
assert not active,'trading_runtime_started_concurrently'
test=json.loads((BASE/'execution-readiness/native-full-candidate-tests.json').read_bytes())
assert test['tests']['passed'] and test['tests']['tests']==19 and test['tests']['real_orders']==0
D.mkdir(parents=True,exist_ok=True)
receipt=D/'receipt.json'
if receipt.exists():
    out=json.loads(receipt.read_bytes());assert target.read_bytes()==raw;out['replay']=True
else:
    assert target.read_bytes()==before,'concurrent_freqtrade_source_change'
    io.frozen(D/'freqtradebot.py.preimage',before)
    io.replace_checked(target,before,raw)
    try:
        assert target.read_bytes()==raw
        out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
          'status':'INACTIVE_CODE_DEPLOYED_AWAITING_INDEPENDENT_ACCEPTANCE',
          'target':str(target),'before_sha256':io.sha(before),'after_sha256':io.sha(raw),
          'preimage':str(D/'freqtradebot.py.preimage'),'active_trading_processes_observed':active,
          'source_behavior_proof':str(BASE/'execution-readiness/native-full-candidate-tests.json'),
          'venue_requests':0,'real_orders':0,'service_started':False,'credential_reads':0,
          'live_activation':False,'rollback':'CAS exact candidate to exact preimage; do not rewind trade or order database'}
        io.frozen(receipt,io.encoded(out))
    except BaseException:
        if not receipt.exists():io.replace_checked(target,raw,before)
        raise
print(json.dumps(out))
'''
result=run(code,80)
save('execution-readiness-deployment.json',result)
print(json.dumps(result))
