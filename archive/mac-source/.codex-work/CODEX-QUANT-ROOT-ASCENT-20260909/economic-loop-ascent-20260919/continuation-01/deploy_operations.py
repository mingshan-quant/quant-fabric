"""Identity-gated reversible report-reader installation; no report resealing."""
import hashlib,json
from pathlib import Path
from context import B,REMOTE,run,save,stage_files

scope=B/'operations'
manifest=json.loads((scope/'delivery-manifest.json').read_bytes())
assert hashlib.sha256((scope/'delivery-manifest.json').read_bytes()).hexdigest()=='dc08b0fda934991d6130c9fda0ebe25e500412ed29daffa1bf78eed8aa45c551'
changes=[]
files=[scope/'delivery-manifest.json']
for row in manifest['changes']:
    source=scope/row['candidate']['path'];old=scope/row['preimage']['path']
    assert hashlib.sha256(source.read_bytes()).hexdigest()==row['candidate']['sha256']
    assert hashlib.sha256(old.read_bytes()).hexdigest()==row['preimage']['sha256']
    files.extend([source,old]);changes.append({**row,'source':str(Path(REMOTE)/source.relative_to(B))})
perf=manifest['optional_controller_patch'];source=B/'supply/research_program_controller.py'
assert hashlib.sha256(source.read_bytes()).hexdigest()==perf['candidate_sha256']
files.extend([source,scope/perf['preimage']['path']])
changes.append({'target':perf['target'],'source':str(Path(REMOTE)/source.relative_to(B)),
                'preimage':perf['preimage'],'candidate':{'sha256':perf['candidate_sha256']}})
for ref in manifest['evidence']:files.append(scope/ref['path'])
if not (B/'operations-stage.json').exists():save('operations-stage.json',stage_files(files))
code='BASE='+repr(REMOTE)+'\nCHANGES='+repr(changes)+r'''
import datetime,hashlib,importlib.util,json,os,subprocess,sys
from pathlib import Path
R=Path('/opt/quant-fabric');BASE=Path(BASE);D=BASE/'operations-deployment'
s=importlib.util.spec_from_file_location('deployment_io',BASE.parent/'program_activation.py')
io=importlib.util.module_from_spec(s);s.loader.exec_module(io)
assert io.sha((R/'00_root_seed/current_root_package.json').read_bytes())=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
assert os.statvfs(R).f_bavail*os.statvfs(R).f_frsize>3*1024**3
planned=[]
for row in CHANGES:
    target=Path(row['target']);source=Path(row['source']);raw=source.read_bytes()
    assert target.parent==R/'10_scripts'
    assert io.sha(raw)==row['candidate']['sha256']
    compile(raw,str(target),'exec')
    planned.append((row,target,raw))
def smoke():
    child=r"""
import datetime,hashlib,json,sys
from pathlib import Path
R=Path('/opt/quant-fabric');sys.path.insert(0,str(R/'10_scripts'))
import reporting_snapshot as s,operating_report as o,observer_knowledge_projection as k
import research_program_controller as c
now=datetime.datetime.now(datetime.timezone.utc)
registry=c.load(c.REGISTRY);p=c.load(c.resolve(next(r for r in registry['programs'] if r.get('enabled'))['path']))
selection,evidence=c.program_runtime(p)
snapshot=s.collect_snapshot(R,window_end=s.window_for(now)['end'],observed_at=now)
report=o.project_report(snapshot,as_of=s.window_for(now)['end'],generated_at=now)
body=o.render_markdown(report)
projection=k.project_status(R,now=now)
print(json.dumps({'program_status':selection['status'],'evidence_trials':list(evidence),'report_render_sha256':hashlib.sha256(body.encode()).hexdigest(),'report_chars':len(body),'knowledge_semantic_sha256':projection['semantic_sha256'],'no_seal_or_delivery':True,'no_canonical_write':True}))
"""
    p=subprocess.run([sys.executable,'-B','-'],input=child,text=True,capture_output=True,timeout=100,
                     env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','OPENBLAS_NUM_THREADS':'1'})
    if p.returncode:raise RuntimeError(p.stderr[-3000:])
    return json.loads(p.stdout)
with io.lock(Path('/run/lock/quant-fabric-research-observer.lock')),io.lock(R/'14_ledgers/.research_program_admission.lock'):
    receipt=D/'receipt.json'
    if receipt.exists():
        out=json.loads(receipt.read_bytes())
        assert all(io.sha(t.read_bytes())==row['candidate']['sha256'] for row,t,raw in planned)
        out['replay']=True
    else:
        assert all(io.sha(t.read_bytes())==row['preimage']['sha256'] for row,t,raw in planned),'concurrent_source_change'
        D.mkdir(parents=True,exist_ok=True)
        replaced=[]
        for row,target,raw in planned:io.frozen(D/(target.name+'.preimage'),target.read_bytes())
        try:
            for row,target,raw in planned:
                before=target.read_bytes();io.replace_checked(target,before,raw);replaced.append((target,before,raw))
            behavior=smoke()
            out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'DEPLOYED_BUILDER_VERIFIED_NOT_INDEPENDENTLY_ACCEPTED',
                 'changes':CHANGES,'behavior':behavior,'restart':False,'report_reseal':False,'timers_changed':False,
                 'economic_record_changed':False,'rollback':'CAS candidate to retained exact preimages; keep all historical seals and receipts'}
            io.frozen(receipt,io.encoded(out))
        except BaseException:
            if not receipt.exists():
                for target,before,raw in reversed(replaced):io.replace_checked(target,raw,before)
            raise
print(json.dumps(out))
'''
result=run(code,180)
save('operations-deployment.json',result)
print(json.dumps(result))
