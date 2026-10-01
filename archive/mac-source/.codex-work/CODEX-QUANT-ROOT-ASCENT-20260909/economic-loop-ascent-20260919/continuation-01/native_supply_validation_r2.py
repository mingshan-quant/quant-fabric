"""Self-contained model-free test archive with immutable real-input fixture bytes."""
import hashlib,io,json,zipfile
from context import B,REMOTE,run,save,stage_files

files={}
for sub in ('supply','supply-tests','supply-materializer'):
    for p in (B/sub).glob('*.py'):files['continuation-01/'+str(p.relative_to(B))]=p.read_bytes()
for name in ('initial-p0.json','source/10_scripts/deterministic_hypothesis_dsl.py'):
    files['continuation-01/'+name]=(B/name).read_bytes()
package=B.parent/'research-input/correction-r1/package'
taskpath=package/'11_packages/research_programs/economic-loop-btc-turnover-20260919/throttle12.identity-r1.task.json'
params=json.loads(taskpath.read_bytes())['params'];artifact=params['research_input_artifact']
required=[taskpath,taskpath.with_name(params['candidate_id']+'.contract.json'),
 package/'11_packages/research_artifacts'/artifact['bundle_url'].rsplit('/',1)[1],
 package/'11_packages/research_artifacts'/artifact['manifest_url'].rsplit('/',1)[1],
 package/'11_packages'/params['deterministic_validator_metadata']['bundle_filename'],
 B.parent/'research-input/metadata-registry-entries.json']
for p in required:files[str(p.relative_to(B.parent))]=p.read_bytes()
stream=io.BytesIO()
with zipfile.ZipFile(stream,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
    for name,raw in sorted(files.items()):
        info=zipfile.ZipInfo(name,(2026,9,19,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED
        z.writestr(info,raw)
raw=stream.getvalue();identity=hashlib.sha256(raw).hexdigest()
archive=B/('native-tests-'+identity[:16]+'.zip')
if archive.exists():assert archive.read_bytes()==raw
else:archive.write_bytes(raw)
staging=stage_files([archive]);save('native-test-stage-'+identity[:16]+'.json',staging)
code='BASE='+repr(REMOTE)+'\nNAME='+repr(archive.name)+'\nSHA='+repr(identity)+r'''
import datetime,hashlib,json,os,subprocess,sys,zipfile
from pathlib import Path
B=Path(BASE);p=B/NAME;assert hashlib.sha256(p.read_bytes()).hexdigest()==SHA
D=B/('native-tests-'+SHA[:16]);D.mkdir(exist_ok=True)
with zipfile.ZipFile(p) as z:
    for n in z.namelist():
        target=D/n;assert '..' not in Path(n).parts and not Path(n).is_absolute()
        raw=z.read(n);target.parent.mkdir(parents=True,exist_ok=True)
        if target.exists():assert target.read_bytes()==raw
        else:
            with target.open('xb') as f:f.write(raw)
q=subprocess.run([sys.executable,'-B',str(D/'continuation-01/supply-tests/run_tests.py')],capture_output=True,text=True,timeout=120,
 cwd=D,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','OPENBLAS_NUM_THREADS':'1'})
result_path=next((line[7:] for line in q.stdout.splitlines() if line.startswith('RESULT=')),None)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'archive_sha256':SHA,'exit_code':q.returncode,
 'stdout':q.stdout,'stderr':q.stderr,'result_path':result_path,'real_task_admissions':0,'model_calls':0}
if result_path:out['result']=json.loads(Path(result_path).read_bytes())
print(json.dumps(out))
'''
result=run(code,160);save('native-tests-'+identity[:16]+'.json',result)
print(json.dumps({k:result.get(k) for k in ('at','archive_sha256','exit_code','result_path')}))
print(json.dumps({k:result.get('result',{}).get(k) for k in ('tests_run','pass_count','failure_count','error_count','failures','errors')}))
assert result['exit_code']==0
