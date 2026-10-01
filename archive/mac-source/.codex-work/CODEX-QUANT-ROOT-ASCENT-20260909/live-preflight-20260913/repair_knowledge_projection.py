"""Append-only observer correction, then resume the exact pending publication."""
import argparse
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
from context import B, REMOTE, run, save, stage_files

S = B / 'knowledge-adapter/projection-fix'
OLD = '7517449a9d7ff94fc2888600bb69cc519fe38a796a168953fda1797861aa2825'
NEW = '6cd0f4f3569ec57ca30236d8da2dfa1eb3b5becbcbb9cb999682d4aa80dee5d1'
ROOT = 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
INDEX = '735d561d41fe4bb9c56937956bf5725d812ba86a4b43b4cf4fed9b21e3cfa0b9'
REQUEST = 'f04d24d304035d412dfa600775958e2221e23f98e1ec15f4c16e9ae6b182afaa'


def prepare():
    import hashlib
    spec = importlib.util.spec_from_file_location('existing_cas', B / 'hub-integration/r3/deploy_hub_delta.py')
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    plan = {'batch': 'knowledge-observer-identity-correction', 'root_pointer_sha256': ROOT,
            'existing_locks': [str(Path(REMOTE).parent / 'knowledge/runtime/observer-publication.lock')],
            'files': [{'target': '10_scripts/observer_knowledge_projection.py',
                       'source': 'candidate/observer_knowledge_projection.py',
                       'before_sha256': OLD, 'after_sha256': NEW}]}
    assert m.sha((S / plan['files'][0]['source']).read_bytes()) == NEW
    assert m.sha((S / 'preimage/observer_knowledge_projection.py').read_bytes()) == OLD
    # Exercise the actual deployment/restoration primitive, without live mutations.
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / 'root'; stage = Path(temp) / 'stage'
        target = root / plan['files'][0]['target']; target.parent.mkdir(parents=True)
        target.write_bytes((S / 'preimage/observer_knowledge_projection.py').read_bytes())
        pointer = root / '00_root_seed/current_root_package.json'; pointer.parent.mkdir()
        pointer.write_bytes(b'isolated-root')
        source = stage / plan['files'][0]['source']; source.parent.mkdir(parents=True)
        source.write_bytes((S / plan['files'][0]['source']).read_bytes())
        lock = root / 'existing.lock'; lock.touch()
        isolated = copy.deepcopy(plan)
        isolated.update(root_pointer_sha256=m.sha(pointer.read_bytes()), existing_locks=[str(lock)])
        dry = m.apply(root, stage, isolated, 'dry-run')
        applied = m.apply(root, stage, isolated, 'apply'); assert m.sha(target.read_bytes()) == NEW
        restored = m.apply(root, stage, isolated, 'restore-before-first-new-seal')
        assert m.sha(target.read_bytes()) == OLD
    save('knowledge-adapter/projection-fix/deployment-plan.json', plan)
    save('knowledge-adapter/projection-fix/deployment-test.json',
         {'pass': True, 'primitive': 'existing CAS apply/restore', 'dry': dry, 'apply': applied,
          'restore': restored, 'Hub_writes': 0, 'behavior_test': 'test-result-ad8776c0ea371dc90e8ba00c62199fdcddcf01b2bcfea4b5983a335278ccc7a4.json'})
    delta = {'schema': 'qf_scoped_knowledge_repair_v1', 'mission': B.parent.name,
             'relation': 'APPEND_ONLY_POST_FREEZE_KNOWLEDGE_CORRECTION',
             'primary_frozen_manifest_sha256': 'd148d520c9c9300247abbb2898133df0332d2bff262a750bb055a7dba074766b',
             'original_request_sha256': REQUEST, 'committed_index_sha256': INDEX,
             'observer_before_sha256': OLD, 'observer_after_sha256': NEW,
             'files': [{'path': str(p.relative_to(S)), 'sha256': hashlib.sha256(p.read_bytes()).hexdigest(),
                        'bytes': p.stat().st_size} for p in sorted(S.rglob('*')) if p.is_file()],
             'request_mutation': False, 'index_rewrite': False, 'authority_change': False,
             'economic_execution': False, 'independent_acceptance': 'PENDING'}
    save('knowledge-adapter/projection-fix/repair-manifest.json', delta)
    print(json.dumps({'status': 'PREPARED_TESTED', 'files': len(delta['files'])}))


def execute():
    import hashlib
    paths = [p for p in S.rglob('*') if p.is_file() and '__pycache__' not in p.parts]
    paths += [B / 'repair_knowledge_projection.py']
    stage_files(paths)
    delta_sha = hashlib.sha256((S / 'repair-manifest.json').read_bytes()).hexdigest()
    code = 'BASE=' + repr(REMOTE) + '\nDELTA_SHA=' + repr(delta_sha) + r'''
import sys;sys.dont_write_bytecode=True
import datetime,hashlib,importlib.util,json,subprocess,types
from pathlib import Path
B=Path(BASE);D=B.parent;R=Path('/opt/quant-fabric');S=B/'knowledge-adapter/projection-fix'
sys.path.insert(0,str(B/'hub-integration/r3'))
from deploy_hub_delta import apply
def raw(p,sha=None):
 assert p.resolve()==p and p.is_file() and p.stat().st_size<=8388608
 b=p.read_bytes()
 if sha:assert hashlib.sha256(b).hexdigest()==sha,str(p)
 return b
delta=json.loads(raw(S/'repair-manifest.json',DELTA_SHA))
for f in delta['files']:raw(S/f['path'],f['sha256'])
target=D/'knowledge-closure-20260913-live-preflight'
request=json.loads(raw(target/'request.json',delta['original_request_sha256']))
index=D/'knowledge/delivery-checkpoint.json'
raw(index,delta['committed_index_sha256'])
raw(B/'frozen/delivery-manifest.json',delta['primary_frozen_manifest_sha256'])
receipt=S/'live-correction-receipt.json'
assert not receipt.exists(),'existing correction: reconcile instead of repeat'
plan=json.loads(raw(S/'deployment-plan.json'))
before={str(p):hashlib.sha256(raw(p)).hexdigest() for p in [index,target/'request.json',
 R/'09_configs/research_programs_v1.json',
 R/'11_packages/research_programs/root-ascent-paired-620b42b9e73a15f4-w116/program.json']}
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'delta_sha256':DELTA_SHA,'before':before}
out['dry_run']=apply(R,S,plan,'dry-run');out['apply']=apply(R,S,plan,'apply')
observer=R/'10_scripts/observer_knowledge_projection.py'
try:
 raw(observer,delta['observer_after_sha256'])
 p=D/'research-operating-20260913/knowledge-finalization-r2/knowledge_finalize.py'
 raw(p,'b5d5ecfae4fe31cd7fcc9c3d37fad5743ff70e0cb2be42451019721dbc3bd485')
 spec=importlib.util.spec_from_file_location('existing_finalizer',p)
 k=importlib.util.module_from_spec(spec);spec.loader.exec_module(k)
 k.PRIOR='knowledge-closure-20260913-paired-readiness';k.TARGET=target.name
 writer=k.load_module(D/'offline-collaboration-20260911/existing_index_writer.py',request['writer_sha256'],'existing_writer')
 outputs=k.build_records(D,request)
 before_index=raw(target/'index-preimage.json',request['index_before_sha256'])
 assert k.parse(raw(index))==k.index_target(before_index,outputs,request['recorded_at'])
 def deny_index_write(*_):raise RuntimeError('RESUME_MUST_NOT_REWRITE_COMMITTED_INDEX')
 restricted_writer=types.SimpleNamespace(INDEX=writer.INDEX,LOCK=writer.LOCK,
    validate_entry=writer.validate_entry,atomic_json=deny_index_write)
 def publish():
  raw(observer,delta['observer_after_sha256'])
  proc=subprocess.run([sys.executable,'-B',str(observer),'--apply'],capture_output=True,timeout=30)
  assert len(proc.stdout)<=65536 and len(proc.stderr)<=65536,'bounded output'
  result=k.parse(proc.stdout)
  out['native_observer']={'exit_code':proc.returncode,'result':result}
  assert proc.returncode==0,'native observer did not complete'
  return result
 out['publication']=k.advance_index(D,request,restricted_writer,publish,lambda:datetime.datetime.now(datetime.timezone.utc).isoformat())
 out['status']=out['publication']['status']
 out['after']={p:hashlib.sha256(raw(Path(p))).hexdigest() for p in before}
 assert out['after']==before,'unrelated identity changed'
except Exception as exc:
 out['error_type']=type(exc).__name__;out['error']=str(exc)[:1024]
 out['status']='CORRECTION_FAILED_RECONCILE_PUBLICATION'
 # Published summaries are historical facts; never revert them silently.
 if 'native_observer' not in out or out['native_observer']['exit_code']!=0:
  out['restore']=apply(R,S,plan,'restore-before-first-new-seal')
  out['status']='SOURCE_RESTORED_PUBLICATION_PENDING'
out.update(index_rewrites=0,original_request_changed=False,original_freeze_changed=False,
 economic_executions=0,canonical_acceptance_created=False,service_restarts=0)
with receipt.open('x') as f:json.dump(out,f,sort_keys=True,indent=2)
print(json.dumps(out))
'''
    result = run(code, 100)
    p = save('knowledge-adapter/projection-fix/live-correction-transport.json', result)
    stage_files([p])
    print(json.dumps(result))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['prepare', 'execute'])
    args = parser.parse_args()
    (prepare if args.mode == 'prepare' else execute)()
