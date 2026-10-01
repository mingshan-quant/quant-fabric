"""All Hub access through the Mission host guard; own cold-archive paths only."""
import base64
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

B = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('batch_context', B.parent.parent / 'context.py')
context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)
REMOTE = context.REMOTE + '/hermes-upgrade/cold-archive'


def prepare():
    old = B.parent / 'cleanup-refresh'
    manifest = json.loads((old / 'MANIFEST.json').read_text())
    for name in ('archive_index_check.py', 'restore_smoke.py', 'test_archive_index_check.py'):
        raw = (old / name).read_bytes()
        entry = manifest['files'][name]
        assert hashlib.sha256(raw).hexdigest() == (entry['sha256'] if isinstance(entry, dict) else entry)
        target = B / name
        if target.exists():
            assert target.read_bytes() == raw
        else:
            with target.open('xb') as stream:
                stream.write(raw)
    old_data = json.loads((old / 'readonly-refresh.json').read_text())
    scope = {'static_paths': sorted(old_data['live_files']), 'history_paths': sorted(old_data['history_files']),
             'runbook_sha256': hashlib.sha256((old / 'ARCHIVE-PROCEDURE.md').read_bytes()).hexdigest(),
             'prior_evidence_sha256': hashlib.sha256((old / 'readonly-refresh.json').read_bytes()).hexdigest(),
             'original_helper_manifest_sha256': hashlib.sha256((old / 'MANIFEST.json').read_bytes()).hexdigest()}
    (B / 'scope.json').write_text(json.dumps(scope, indent=2) + '\n')
    return {'status': 'EXACT_HELPERS_REUSED', 'static_paths': len(scope['static_paths']), 'history_paths': len(scope['history_paths'])}


def main():
    action = sys.argv[1]
    if action == 'prepare':
        result = prepare()
    elif action == 'preflight':
        common = (B / 'common.py').read_text()
        scope = json.loads((B / 'scope.json').read_text())
        result = context.run('SCOPE=' + repr(scope) + '\n' + common + r'''
os.nice(19);os.sched_setaffinity(0,{max(os.sched_getaffinity(0))})
subprocess.run(['ionice','-c','3','-p',str(os.getpid())],check=True)
out={}
for name in EXPECTED:
 p=ROOT/name;inv=inventory(p)
 proof=consumers(SCOPE,name)
 out[name]={'admission':admission(p,inv,ROOT),'counters':inv['counters'],
            'metadata_aggregate_sha256':inv['aggregate_sha256'],'consumers':proof}
print(json.dumps(out))
''', 180)
        target = B / 'initial-preflight.json'
        assert not target.exists()
        target.write_text(json.dumps(result, indent=2) + '\n')
        result = {k: {'admission': v['admission'], 'counters': v['counters'],
                       'consumers_clear': v['consumers']['clear'], 'consumer_errors': v['consumers']['errors'],
                       'history_files': len(v['consumers']['history'])} for k, v in result.items()}
    elif action == 'stage':
        names = ('common.py', 'supervisor.py', 'archive_worker.py', 'native_namespace.py',
                 'archive_index_check.py', 'restore_smoke.py', 'scope.json')
        files = {}
        for name in names:
            raw = (B / name).read_bytes()
            if name.endswith('.py'):
                ast.parse(raw, filename=name)
            assert len(raw) < 200000
            files[name] = {'base64': base64.b64encode(raw).decode(), 'sha256': hashlib.sha256(raw).hexdigest()}
        seal = {name: row['sha256'] for name, row in files.items()}
        raw = (json.dumps(seal, indent=2) + '\n').encode()
        (B / 'INPUTS.json').write_bytes(raw)
        files['INPUTS.json'] = {'base64': base64.b64encode(raw).decode(), 'sha256': hashlib.sha256(raw).hexdigest()}
        result = context.run('DEST=' + repr(REMOTE) + '\nFILES=' + repr(files) + r'''
import base64,hashlib,json,os
from pathlib import Path
B=Path(DEST);os.umask(0o077)
assert not B.exists()
B.mkdir(mode=0o700)
for name,row in FILES.items():
 assert Path(name).name==name
 raw=base64.b64decode(row['base64']);assert hashlib.sha256(raw).hexdigest()==row['sha256']
 with (B/name).open('xb') as stream:stream.write(raw)
assert all(hashlib.sha256((B/name).read_bytes()).hexdigest()==row['sha256'] for name,row in FILES.items())
print(json.dumps({'status':'STAGED_READBACK_VERIFIED','hashes':{k:v['sha256'] for k,v in FILES.items()}}))
''', 40)
        (B / 'stage-receipt.json').write_text(json.dumps(result, indent=2) + '\n')
    elif action == 'launch':
        from common import EXPECTED
        name = sys.argv[2]
        assert name in EXPECTED
        result = context.run('DEST=' + repr(REMOTE) + '\nNAME=' + repr(name) + r'''
import datetime,hashlib,json,os,subprocess
from pathlib import Path
B=Path(DEST);case=B/NAME
assert B.is_dir() and not B.is_symlink() and not case.exists()
run=B.parent/'main-cutover-attempt1'
assert json.loads((run/'receipt.json').read_text())['phase']=='complete' and (run/'exit').read_text().strip()=='0'
for name,digest in json.loads((B/'INPUTS.json').read_text()).items():
 assert hashlib.sha256((B/name).read_bytes()).hexdigest()==digest
if NAME=='hermes-agent-v0.21.1-2237be355906-20260909':
 assert json.loads((B/'hermes-agent-v0.21.0-20260902T003000+0800/status.json').read_text())['phase']=='PASS_CLEANED'
os.umask(0o077);case.mkdir(mode=0o700)
python='/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11'
args=['/usr/bin/timeout','--signal=TERM','--kill-after=30s','3600s','/usr/bin/nice','-n','19',
 '/usr/bin/ionice','-c','3','/usr/bin/taskset','-c',str(max(os.sched_getaffinity(0))),
 python,'-I','-B',str(B/'supervisor.py'),NAME]
env={'PATH':'/usr/bin:/bin','HOME':str(case),'PYTHONDONTWRITEBYTECODE':'1','LANG':'C.UTF-8',
 'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','GIT_OPTIONAL_LOCKS':'0'}
with (case/'launcher.private.log').open('xb') as log:
 child=subprocess.Popen(args,cwd=B,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':child.pid,'args':args}
(case/'launch.json').write_text(json.dumps(out,indent=2)+'\n')
print(json.dumps(out))
''', 40)
        case = B / name
        case.mkdir()
        (case / 'launch.json').write_text(json.dumps(result, indent=2) + '\n')
    elif action in ('status', 'collect'):
        from common import EXPECTED
        name = sys.argv[2]
        assert name in EXPECTED
        names = ['status.json', 'progress.json', 'failure.json', 'result.json', 'completion.json', 'admission.json']
        if action == 'collect':
            names += ['consumers-before.json', 'consumers-after-archive.json', 'consumers-final.json',
                      'commands.json', 'source-before.json', 'source-after-archive.json', 'source-final.json',
                      'restored-content.json', 'archive.json', 'index-check.json', 'native-drill.json',
                      'native-isolation.json', 'custody.json']
        payload = context.run('DEST=' + repr(REMOTE + '/' + name) + '\nNAMES=' + repr(names) + r'''
import base64,hashlib,json
from pathlib import Path
B=Path(DEST);out={}
for name in NAMES:
 p=B/name
 if not p.exists():continue
 assert p.is_file() and not p.is_symlink() and p.stat().st_size<500000
 raw=p.read_bytes();out[name]={'base64':base64.b64encode(raw).decode(),'sha256':hashlib.sha256(raw).hexdigest()}
print(json.dumps(out))
''', 40)
        result = {}
        for filename, row in payload.items():
            raw = base64.b64decode(row['base64'])
            assert hashlib.sha256(raw).hexdigest() == row['sha256']
            if action == 'collect':
                (B / name / filename).write_bytes(raw)
            if filename in ('status.json', 'progress.json', 'failure.json', 'result.json', 'completion.json', 'admission.json'):
                result[filename] = json.loads(raw)
        if action == 'collect':
            (B / name / 'COLLECTED.json').write_text(json.dumps({k: v['sha256'] for k, v in payload.items()}, indent=2) + '\n')
    else:
        raise ValueError(action)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
