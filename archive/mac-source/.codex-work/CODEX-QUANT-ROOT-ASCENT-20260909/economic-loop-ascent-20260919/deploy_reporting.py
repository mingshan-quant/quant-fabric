"""CAS deploy only reviewed reporting and state-serialization changes."""
import json
from context import B, REMOTE, run, save, stage_files

scope = B / 'report-efficiency'
files = [p for p in scope.rglob('*') if p.is_file()
         and not any(x in p.parts for x in ('__pycache__', '.test-runs'))]
save('reporting-stage.json', stage_files(files))
code = 'BASE=' + repr(REMOTE) + r'''
import datetime,importlib.util,json,subprocess,sys
from pathlib import Path
BASE=Path(BASE);R=Path('/opt/quant-fabric');D=BASE/'reporting-deployment'
spec=importlib.util.spec_from_file_location('activation_io',BASE/'program_activation.py')
io=importlib.util.module_from_spec(spec);spec.loader.exec_module(io)
scope=BASE/'report-efficiency'
tests=[]
for name in ('test_report_efficiency.py','test_controller_projection.py'):
    p=subprocess.run([sys.executable,'-B',str(scope/name)],capture_output=True,text=True,timeout=180,cwd=scope)
    tests.append(dict(name=name,returncode=p.returncode,stdout=p.stdout,stderr=p.stderr))
    assert p.returncode==0,p.stderr[-3000:]
pins={
 'reporting_snapshot.py':('d42b5af0279cda5034a62bcbfa7923ad19119a7fe63e99a2628b3bfbbd916f82','aa2823625e2b0b4f9d63ad1b26d9c683b1250ab444f95ae15b2178475aa3f081'),
 'research_program_controller.py':('8afa8f1ef4d6db55fbe9303bb60c9cef5f0b87d058a50efab5efdc3fe691add4','9a9beca9bc5c1717d112566a981bcdce5d1c22a07c24c297b86b57cf8335db45')}
planned=[]
for name,(old,new) in pins.items():
    target=R/'10_scripts'/name
    raw=(scope/'candidate/10_scripts'/name).read_bytes()
    assert io.sha(raw)==new
    compile(raw,str(target),'exec')
    planned.append((target,raw,old,new))
with io.lock(Path('/run/lock/quant-fabric-research-observer.lock')):
    receipt=D/'receipt.json'
    if receipt.exists():
        out=json.loads(receipt.read_bytes())
        assert all(io.sha(t.read_bytes())==new for t,raw,old,new in planned)
        out['replay']=True
    else:
        assert all(io.sha(t.read_bytes())==old for t,raw,old,new in planned),'concurrent_code_change'
        D.mkdir(parents=True,exist_ok=True)
        io.frozen(D/'builder-tests.json',io.encoded(tests))
        replaced=[]
        try:
            for target,raw,old,new in planned:
                before=target.read_bytes()
                io.frozen(D/(target.name+'.preimage'),before)
                io.replace_checked(target,before,raw)
                replaced.append((target,before,raw))
            out=dict(at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                status='DEPLOYED_REPORTING_AND_STATE_PROJECTION_ONLY',
                files=[dict(path=str(t),before_sha256=old,after_sha256=new,preimage=str(D/(t.name+'.preimage'))) for t,raw,old,new in planned],
                admission_logic_changed=False,raw_evidence_changed=False,service_restart=False,
                natural_cycle_proof='PENDING',independent_acceptance='PENDING',test_counts=[18,14])
            io.frozen(receipt,io.encoded(out))
        except BaseException:
            if not receipt.exists():
                for target,before,raw in reversed(replaced):io.replace_checked(target,raw,before)
            raise
print(json.dumps(out))
'''
result = run(code, 420)
save('reporting-deployment.json', result)
print(json.dumps(result))
