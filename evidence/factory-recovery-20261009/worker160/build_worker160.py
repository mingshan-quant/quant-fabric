"""Build fixed160 locally; never publish, ingest, claim or issue qualification."""
import ast
import copy
from datetime import datetime, timezone
import difflib
import hashlib
import importlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import zipfile

OUT = Path(__file__).resolve().parent
RUN = OUT.parent
BASE = RUN/'worker159-candidate'
REPO = RUN.parent/'r72-research-continuation-20261002/main-docs'
REF = 'c754c40278d745746d187065006fed63aa3219d0'
PAYLOAD = 'e60ec8376c6e672c338030555149103325f96bce'
NS = 'evidence/windows-catalog-name-r5-20261009'
CLOUD_MANIFEST_SHA = '782c257410e94e719e2433095acb8a4d9335950d2210169011c7a983ce2824aa'
OLD_ZIP = '56ad629ffdfa1211df4c2cdef5e17e8de13a08032eed9b811b824e2180f89d80'
OLD_MANIFEST = '0e1447f16fb8ae748f81dda29b0aee8db6228ea8f4f5571967b8cd4f193f6d74'
OLD_PUBLISHER = '874f4c7bfcc8ba75387b46f081018674740121af71b554b4ba96b3ee4bf6c5f7'
HELPER_SHA = 'fe403e147143970af2abc9423f880278361ad445606f155937f0a9e1032d11dd'
sha = lambda b: hashlib.sha256(b).hexdigest()

def save(name, raw):
    path = OUT/name
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        s=path.lstat()
        assert stat.S_ISREG(s.st_mode) and not path.is_symlink() and s.st_nlink==1
        assert path.read_bytes()==raw, ('partial_build_identity_mismatch',name)
        return
    with path.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())

def enc(j):return (json.dumps(j,ensure_ascii=False,indent=2)+'\n').encode()
def replace_once(raw, old, new):
    assert raw.count(old)==1, ('ambiguous_literal',old)
    return raw.replace(old,new)

def helper_delta(old,new):
    a,b=ast.parse(old),ast.parse(new)
    def nodes(t):return {n.name:n for n in t.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
    an,bn=nodes(a),nodes(b);assert an.keys()==bn.keys()
    changed=[n for n in an if ast.dump(an[n])!=ast.dump(bn[n])]
    assert set(changed)=={'catalog_path','catalog_path_diagnostic','Native'}
    native=copy.deepcopy(bn['Native'])
    vals=[n for n in ast.walk(native) if isinstance(n,ast.Constant) and n.value=='qf_catalog_info_path_observation_v2']
    assert len(vals)==1;vals[0].value='qf_catalog_info_path_observation_v1'
    assert ast.dump(native)==ast.dump(an['Native']), 'native_trust_logic_delta'
    # The only gate delta is the filename alphabet, not roots/ACL/trust/member policy.
    path=copy.deepcopy(bn['catalog_path'])
    edits=0
    for n in ast.walk(path):
        if isinstance(n,ast.Constant) and isinstance(n.value,str) and '~' in n.value:
            n.value=n.value.replace('~','');edits+=1
    assert edits==1 and ast.dump(path)==ast.dump(an['catalog_path'])
    def strip_functions(tree):
        t=copy.deepcopy(tree)
        t.body=[n for n in t.body if not isinstance(n,(ast.FunctionDef,ast.ClassDef))]
        return ast.dump(t)
    assert strip_functions(a)==strip_functions(b), 'non_function_policy_changed'
    return {'changed_ast_nodes':changed,'native_only_diagnostic_schema_delta':True,
            'catalog_gate_only_tilde_alphabet_delta':True,'other_nodes_and_constants_unchanged':True}

def main():
    assert not (OUT/'build.json').exists(), 'immutable_build_exists'
    def blob(name):return subprocess.check_output(['git','-C',str(REPO),'show',REF+':'+NS+'/'+name])
    manifest_raw=blob('manifest.json');assert sha(manifest_raw)==CLOUD_MANIFEST_SHA
    cm=json.loads(manifest_raw)
    assert cm['commit']==PAYLOAD and cm['repository_id']==1400728485 and cm['namespace']==NS
    cloud={}
    for e in cm['files']:
        assert e['path'].startswith(NS+'/')
        name=e['path'][len(NS)+1:]
        assert not PurePosixPath(name).is_absolute() and '..' not in PurePosixPath(name).parts
        raw=blob(name);assert len(raw)==e['size_bytes'] and sha(raw)==e['sha256']
        cloud[name]=raw
    assert len(cloud)==cm['total_files']==14 and sum(map(len,cloud.values()))==cm['total_bytes']==159395
    def audit(event,args):
        if event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.posix_spawn','os.exec','ctypes.dlopen'):
            raise RuntimeError('BUILD_NO_NATIVE_PROCESS_OR_NETWORK')
        if event=='open':
            path,mode,flags=args
            if isinstance(path,(str,bytes,os.PathLike)) and (flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)):
                assert Path(path).resolve().is_relative_to(OUT.resolve()), 'BUILD_WRITE_SCOPE'
    sys.dont_write_bytecode=True
    # Load ctypes before the hook only to resolve Python stdlib; no Windows DLL.
    import ctypes
    sys.addaudithook(audit)
    oz=(BASE/'local-worker-client_windows_v1.1.23.159.zip').read_bytes()
    om=(BASE/'local-worker-client_windows_v1.1.23.159_manifest.json').read_bytes()
    op=(BASE/'publish_worker159.py').read_bytes()
    assert (sha(oz),sha(om),sha(op))==(OLD_ZIP,OLD_MANIFEST,OLD_PUBLISHER)
    old_manifest=json.loads(om)
    with zipfile.ZipFile(io.BytesIO(oz)) as z:
        infos=z.infolist();old={i.filename:z.read(i.filename) for i in infos}
    assert len(old)==len(infos)==len(old_manifest['files'])==72 and len({n.casefold() for n in old})==72
    for i in infos:
        p=PurePosixPath(i.filename)
        assert not p.is_absolute() and '..' not in p.parts and '\\' not in i.filename and not stat.S_ISLNK(i.external_attr>>16)
    for e in old_manifest['files']:assert sha(old[e['path']])==e['sha256'] and len(old[e['path']])==e['size_bytes']
    for name in ('qf_harness_maintenance.py','qf_process_scope.py','qf_worker_lifecycle.py'):
        assert old[name]==cloud['runtime/worker/'+name]
    private_cloud=cloud['runtime/worker/qf_windows_private_maintenance.py']
    old_private=old['qf_windows_private_maintenance.py']
    assert private_cloud==replace_once(replace_once(old_private,b'preflight-20261009-v6',b'preflight-20261009-v3'),b'private-preflight-006',b'private-preflight-003')
    helper=cloud['runtime/worker/qf_system_executable_custody.py'];assert sha(helper)==HELPER_SHA
    delta=helper_delta(old['qf_system_executable_custody.py'],helper)
    private=replace_once(replace_once(old_private,b'preflight-20261009-v6',b'preflight-20261009-v7'),b'private-preflight-006',b'private-preflight-007')
    client=replace_once(replace_once(old['local_worker_client.py'],b'VERSION = "1.1.23.159"',b'VERSION = "1.1.23.160"'),b'preflight-20261009-v6',b'preflight-20261009-v7')
    files=dict(old)
    files.update({'local_worker_client.py':client,'qf_windows_private_maintenance.py':private,'qf_system_executable_custody.py':helper})
    changed=sorted(n for n in files if files[n]!=old[n])
    assert changed==['local_worker_client.py','qf_system_executable_custody.py','qf_windows_private_maintenance.py']
    save('cloud/manifest.json',manifest_raw)
    for name,raw in cloud.items():save('cloud/'+name,raw)
    for n in ('local_worker_client.py','qf_windows_private_maintenance.py','qf_system_executable_custody.py','qf_factory_maintenance_snapshot.py','qf_worker_lifecycle.py','qf_harness_maintenance.py','qf_process_scope.py','deepseek_harness_canary.py'):
        save('runtime/worker/'+n,files[n])
    sys.path.insert(0,str(OUT/'runtime/worker'))
    pre=importlib.import_module('qf_windows_private_maintenance');snapshot=importlib.import_module('qf_factory_maintenance_snapshot')
    assert pre.TASK_ID.endswith('-007') and pre.CONTRACT.endswith('-v7')
    assert snapshot.SCOPE==old_manifest['factory_maintenance_snapshot']
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for info in infos:z.writestr(copy.copy(info),files[info.filename])
    package=buf.getvalue();m=copy.deepcopy(old_manifest)
    m.update(worker_version='V1.1.23.160',current_worker_version='V1.1.23.160',generated_at=datetime.now(timezone.utc).isoformat(),
        package_hash=sha(package),package_size_bytes=len(package),zip_sha256=sha(package),source_hash=sha(client),
        download_url=m['download_url'].replace('1.1.23.159.zip','1.1.23.160.zip'),windows_private_maintenance=copy.deepcopy(pre.SCOPE),
        files=[{'path':n,'sha256':sha(raw),'size_bytes':len(raw)} for n,raw in sorted(files.items())])
    allowed={'worker_version','current_worker_version','generated_at','package_hash','package_size_bytes','zip_sha256','source_hash','download_url','windows_private_maintenance','files'}
    assert all(m[k]==v for k,v in old_manifest.items() if k not in allowed)
    mr=enc(m)
    values={'NEW_ZIP':sha(package),'NEW_MANIFEST':sha(mr),'NEW_SOURCE':sha(client),'OLD_ZIP':OLD_ZIP,'OLD_MANIFEST':OLD_MANIFEST,'OLD_SOURCE':old_manifest['source_hash']}
    assignments={n.targets[0].id:n.value.value for n in ast.parse(op).body if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) and isinstance(n.value,ast.Constant)}
    changes={(k+' = "'+assignments[k]+'"').encode():(k+' = "'+v+'"').encode() for k,v in values.items()}
    changes.update({b'1.1.23.159.zip':b'1.1.23.160.zip',b'1.1.23.159_manifest':b'1.1.23.160_manifest',b'1.1.23.158"':b'1.1.23.159"',b'worker158-preimage':b'worker159-preimage',b'idle158':b'idle159',b'read-only159':b'read-only160',b'qf159-r1-next':b'qf160-r1-next',
        b'fixed_zero_model_readonly_private006_catalog_path_diagnostic_only_snapshot003_and004_and005_preserved_no_redispatch':b'fixed_zero_model_readonly_private007_catalog_tilde_compat_only_snapshot003_and003_to006_preserved_no_redispatch'})
    assert all(k in op for k in changes)
    pattern=re.compile(b'|'.join(re.escape(k) for k in sorted(changes,key=len,reverse=True)))
    pub=pattern.sub(lambda x:changes[x[0]],op)
    assert not any(n in pub for n in (b'1.1.23.158',b'worker158',b'idle158',b'qf159-r1-next',b'private006'))
    payload={'task_id':pre.TASK_ID,'task_type':'worker_system_observability','target_node':'local-01','priority':30,'require_worker_version':'1.1.23.160',
        'params':{'maintenance_contract':pre.CONTRACT,'read_only':True,'no_model_call':True,'research_only':True,'trading_forbidden':True,'live_forbidden':True,'deploy_forbidden':True}}
    pr=enc(payload)
    record={'schema':'qf_worker160_candidate_v1','phase':'BUILT_NOT_REVIEWED_NOT_PUBLISHED','builder_thread_id':os.environ.get('CODEX_THREAD_ID'),
        'package_sha256':sha(package),'manifest_sha256':sha(mr),'publisher_sha256':sha(pub),'source_hash':sha(client),
        'baseline_package_sha256':OLD_ZIP,'baseline_manifest_sha256':OLD_MANIFEST,'baseline_publisher_sha256':OLD_PUBLISHER,
        'cloud_metadata_commit':REF,'cloud_payload_commit':PAYLOAD,'cloud_manifest_sha256':CLOUD_MANIFEST_SHA,
        'source_pins':{n:sha(files[n]) for n in changed+['qf_factory_maintenance_snapshot.py']},'files':72,'changed':changed,'added':[],'preserved_files':69,
        'payload':{'filename':pre.TASK_ID+'.json','sha256':sha(pr)},'helper_delta':delta,'old003_to006_preserved_no_redispatch':True,'snapshot003_preserved':True,
        'native_qualification':'NOT_RUN','formal_acceptance':False,'model_calls':0,'economic_results':0,'production_modified':False,'publication_executed':False,
        'independent_reviewer':'Ampere','publisher_owner':'Main'}
    for name,raw in [('local-worker-client_windows_v1.1.23.160.zip',package),('local-worker-client_windows_v1.1.23.160_manifest.json',mr),('publish_worker160.py',pub),(pre.TASK_ID+'.json',pr),('build.json',enc(record))]:save(name,raw)
    for n in changed:save('diff/'+n+'.diff',''.join(difflib.unified_diff(old[n].decode().splitlines(True),files[n].decode().splitlines(True),fromfile='159/'+n,tofile='160/'+n)).encode())
    save('diff/publisher.diff',''.join(difflib.unified_diff(op.decode().splitlines(True),pub.decode().splitlines(True),fromfile='159/publisher',tofile='160/publisher')).encode())
    assert not (OUT/'review/results.json').exists() and not (OUT/'publication.json').exists()
    print(json.dumps(record,ensure_ascii=False))

if __name__=='__main__':main()
