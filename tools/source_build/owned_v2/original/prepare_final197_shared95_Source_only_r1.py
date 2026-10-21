"""Local data-only assembly. Never imports or executes RUN/API/issuer Sources."""
from pathlib import Path
import argparse, ast, copy, gzip, hashlib, io, json, os, tarfile

HERE = Path(__file__).resolve().parent
T = HERE.parent
PARENT = T / 'first-native196-next-event-source-20261019-r1'
ACTOR = T / 'worker197-actor-transport-forward-source-20261019-r1/Hub95-overlay/ft9_original_qf_ft9_exact_r4_adapter_r2.py'
SI = HERE / 'safe_task_ingestion197.fixed.py'
PARENT_PROFILE = '0ad81f99e0114c638652e3b079f2457a2cad2a941ecf5caa26887ae28fb22aa5'
SI_SHA = None
BOUND_MANIFEST = None

def sha(b): return hashlib.sha256(b).hexdigest()
def enc(v): return (json.dumps(v, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)+'\n').encode()
def compact(v): return json.dumps(v, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
def pin(b): return {'bytes': len(b), 'sha256': sha(b)}
def read(p, expected=None):
    b = p.read_bytes()
    assert p.resolve() == p and 0 < len(b) <= 524288 and b.decode().encode() == b
    if expected is not None: assert sha(b) == expected
    return b
def put(n, b):
    p = HERE / n
    p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with p.open('xb') as f: f.write(b); f.flush(); os.fsync(f.fileno())
    assert p.read_bytes() == b
    return pin(b)
def deps(raw, names):
    out = set()
    for node in ast.walk(ast.parse(raw)):
        mods = ([node.module] if isinstance(node, ast.ImportFrom) and node.module else
                [n.name for n in node.names] if isinstance(node, ast.Import) else [])
        for name in mods:
            pts = name.split('.')
            for i in range(1, len(pts)+1):
                out.update(n for n in ('/'.join(pts[:i])+'.py', '/'.join(pts[:i])+'/__init__.py') if n in names)
    return sorted(out)
def replace_assign(raw, name, value):
    text = raw.decode(); tree = ast.parse(text)
    nodes = [n for n in tree.body if isinstance(n, ast.Assign) and
             any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
    assert len(nodes) == 1
    node = nodes[0]; lines = text.splitlines(True)
    lines[node.lineno-1:node.end_lineno] = [name+'='+repr(value)+'\n']
    return ''.join(lines).encode()
def archive(raws):
    out = io.BytesIO()
    with gzip.GzipFile(fileobj=out, mode='wb', mtime=0, filename='') as gz:
        with tarfile.open(fileobj=gz, mode='w', format=tarfile.USTAR_FORMAT) as tar:
            for i, raw in enumerate(raws):
                info = tarfile.TarInfo(f'{i:03d}'); info.size = len(raw); info.mode = 0o600
                info.uid = info.gid = info.mtime = 0; info.uname = info.gname = ''
                tar.addfile(info, io.BytesIO(raw))
    b = out.getvalue(); assert len(b) <= 524288
    with tarfile.open(fileobj=io.BytesIO(b), mode='r:gz') as tar:
        members = tar.getmembers(); assert len(members) == len(raws)
        for i, (m, raw) in enumerate(zip(members, raws)):
            assert m.name == f'{i:03d}' and m.isfile() and tar.extractfile(m).read() == raw
    return b

def main():
    os.umask(0o077)
    original = read(PARENT/'prepared/current-RUN-profile.json', PARENT_PROFILE)
    profile = json.loads(original); groups = profile['profiles']
    oldrun = profile['source_directory']; oldbase = oldrun.removesuffix('/runtime')
    raws = {n: read(PARENT/'prepared/runtime'/n, h) for g in groups.values() for n,h in g.items()}
    oldpins = {n: sha(b) for n,b in raws.items()}
    assert len(raws) == 95 and {r:len(g) for r,g in groups.items()} == {'control':32, 'material':31, 'result':32}
    raws['safe_task_ingestion.py'] = read(SI, SI_SHA)
    assert len(raws['safe_task_ingestion.py']) == 70953
    # Business changes are exactly the actual197 Host contract pin/version and
    # the original fixed actor transport version; all other semantics remain.
    expected_si = read(PARENT/'prepared/runtime/safe_task_ingestion.py').replace(
        b"lstrip('Vv') != '1.1.23.196'", b"lstrip('Vv') != '1.1.23.197'").replace(
        b'538cd1fe8ab94ccc8e4946a01b723ebc25b973370f935d0a5672dd2a894c7221', BOUND_MANIFEST.encode())
    assert raws['safe_task_ingestion.py'] == expected_si
    oldactor = raws['ft9_original_qf_ft9_exact_r4_adapter_r2.py']
    assert sha(oldactor) == 'e7bf15cd616b4e8819562790f4b42043d731730761e836287ee3ff5ad5d8a729'
    newactor = read(ACTOR, 'c982b96e54ac0b97a4f416a7f1b6cd17c7fe6a41d5cd35f6758fe61b7cc71691')
    assert newactor == oldactor.replace(b"value.get('worker_version')=='1.1.23.196'", b"value.get('worker_version')=='1.1.23.197'")
    raws['ft9_original_qf_ft9_exact_r4_adapter_r2.py'] = newactor
    index = {'schema':'typed_private_implementation_pins_integrated_r1', 'members':{
        n[:-3].removesuffix('/__init__').replace('/','.'):
        {'bytes':len(raws[n]), 'path':'runtime/'+n, 'sha256':sha(raws[n])}
        for n in sorted(raws) if n != 'qf_typed_migration_r2/loaded.py'}}
    ir = enc(index); oldindex = sha(read(PARENT/'prepared/TYPED_IMPLEMENTATION_PINS.json'))
    loaded = 'qf_typed_migration_r2/loaded.py'
    assert raws[loaded].count(oldindex.encode()) == 1
    raws[loaded] = raws[loaded].replace(oldindex.encode(), sha(ir).encode())
    newgroups = {r:{n:sha(raws[n]) for n in sorted(g)} for r,g in groups.items()}
    dependencies = {n:deps(raws[n],raws) for n in sorted(raws)}
    content = sha(compact({'profiles':newgroups,'dependencies':dependencies}))
    newbase = '11_packages/research_supply/run-source-'+content
    profile.update(profiles=newgroups, dependencies=dependencies, source_directory=newbase+'/runtime')
    pr = enc(profile); newprofile = sha(pr)
    total = sum(map(len, raws.values()))
    assert total <= 4194304 and max(map(len, raws.values())) <= 524288
    source_map = {}
    for n,b in sorted(raws.items()):
        ast.parse(b); compile(b, '<Source-only:'+n+'>', 'exec')
        source_map['runtime/'+n] = put('prepared/runtime/'+n,b)
    source_map['TYPED_IMPLEMENTATION_PINS.json'] = put('prepared/TYPED_IMPLEMENTATION_PINS.json',ir)
    source_map['current-RUN-profile.json'] = put('prepared/current-RUN-profile.json',pr)
    source_map['RUN_IMPORT_MODULES_MAIN.source.json'] = put('prepared/RUN_IMPORT_MODULES_MAIN.source.json',read(PARENT/'prepared/RUN_IMPORT_MODULES_MAIN.source.json'))
    put('prepared/PREPARED_SOURCE_MAP.json',enc({'files':source_map,'source_files':95,'source_bytes':total}))
    put('prepared/PROFILE_SOURCE_DELTA.json',enc({'schema':'qf.shared95.RUN.actual197-Host-and-actor.Source-delta.v1',
        'parent_profile_sha256':PARENT_PROFILE,'parent_source_directory':oldrun,
        'profile_sha256':newprofile,'source_directory':profile['source_directory'],
        'source_files':95,'source_bytes':total,'implementation_index_sha256':sha(ir),
        'replaced_only':{n:{'old':oldpins[n],'new':sha(b)} for n,b in raws.items() if oldpins[n]!=sha(b)},
        'groups_unchanged':{r:len(g) for r,g in newgroups.items()},'not_native_not_loaded':True}))
    for n in ('API-owner-scope.json','native-RUN-owner-scope.json'):
        put(n,read(PARENT/n))
    partfiles = [
        [('runtime/'+n,raws[n]) for n in sorted(raws)]+[('TYPED_IMPLEMENTATION_PINS.json',ir)],
        [('profile.json',pr),('owners/API.json',read(HERE/'API-owner-scope.json')),
         ('owners/native-issuer.json',read(HERE/'native-RUN-owner-scope.json'))]]
    stages = []
    for part, files in enumerate(partfiles,1):
        assert len(files)<=96 and sum(len(b)for _,b in files)<=2097152 and max(len(b)for _,b in files)<=131072
        rows = [{'destination':newbase+'/'+n,**pin(b)} for n,b in files]
        ar = archive([b for _,b in files]); put(f'SOURCE_PART{part}.tgz',ar)
        stage = read(PARENT/f'stage_source_part{part}_once.R2.py').replace(oldbase.encode(),newbase.encode())
        stage = replace_assign(stage,'ROWS',rows); stage = replace_assign(stage,'ARCHIVE_SHA',sha(ar))
        if part==2: stage=replace_assign(stage,'PRIOR_ROWS',stages[0]['rows'])
        marker=b'assert os.geteuid()==0 and sys.flags.isolated and sys.flags.ignore_environment and sys.flags.no_site and sys.dont_write_bytecode\n'
        assert stage.count(marker)==1
        assert b'os.umask(0o077)' in stage
        put(f'stage_source_part{part}_once.R2.py',stage)
        root = read(PARENT/f'root_stage_source_part{part}_once.R2.py').replace(oldbase.encode(),newbase.encode())
        root = root.replace(f'stage_source_part{part}_once.py'.encode(),f'stage_source_part{part}_once.R2.py'.encode())
        put(f'root_stage_source_part{part}_once.R2.py',root)
        mp={'schema':'qf.fixed-RUN-Source-stage-map.v1','source_only':True,'create_only':True,'never_imports_or_activates':True,
            'members':len(rows),'whole_bytes':sum(len(b)for _,b in files),'files':[
                {**row,'kind':'text','source':str(HERE/('prepared/'+n if n.startswith('runtime/') or n=='TYPED_IMPLEMENTATION_PINS.json' else 'prepared/current-RUN-profile.json' if n=='profile.json' else 'API-owner-scope.json' if n=='owners/API.json' else 'native-RUN-owner-scope.json'))}
                for (n,b),row in zip(files,rows)]}
        put(f'ROOT_STAGE_SOURCE_PART{part}.json',enc(mp))
        stages.append({'part':part,'rows':rows,'archive':pin(ar),'stage':pin(stage),'driver':pin(root)})
    result={'status':'SOURCE_PREPARED_NOT_PUBLISHED_NOT_NATIVE','source_directory':profile['source_directory'],
        'profile':pin(pr),'implementation_index':pin(ir),'source_files':95,'source_bytes':total,
        'counts':{r:len(g)for r,g in newgroups.items()},'source_delta_only_SI_actor_and_loaded_index':True,
        'safe_task_ingestion':pin(raws['safe_task_ingestion.py']),
        'stages':[{k:v for k,v in x.items()if k!='rows'}for x in stages],
        'process_umask_only':True,'old9e35_unchanged':True,'no_economic_parameter_change':True}
    put('FINAL197_SOURCE_BUILD_RECEIPT.json',enc(result)); print(json.dumps(result))

def bind197():
    global SI_SHA, BOUND_MANIFEST
    parser=argparse.ArgumentParser()
    parser.add_argument('--release-manifest',type=Path,required=True)
    parser.add_argument('--release-manifest-sha256',required=True)
    parser.add_argument('--release-identity',type=Path,required=True)
    parser.add_argument('--release-identity-sha256',required=True)
    args=parser.parse_args()
    mr=read(args.release_manifest,args.release_manifest_sha256)
    identity=json.loads(read(args.release_identity,args.release_identity_sha256))
    manifest=json.loads(mr);sem=sha(json.dumps(manifest,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())
    assert str(manifest['worker_version']).lstrip('Vv')==identity['worker_version']=='1.1.23.197'
    assert identity['manifest_sha256']==sha(mr) and identity['manifest_identity_hash']==sem
    assert identity['source_hash']==manifest['source_hash'] and identity['package_sha256']==manifest['package_hash']
    assert identity['members']==len(manifest['files'])==311
    assert manifest['host_handoff_contract']=='worker_host_handoff_local_v1'
    assert all(sum(x['path']==n and x['sha256']=='4d21e91f3b93354adfbae2e429b0efe6c234553495fa6cad52a9913b9d7be941' and x['size_bytes']==14872 for x in manifest['files'])==1 for n in ('HostHandoffNative.ps1','HostHandoffSubject.ps1'))
    BOUND_MANIFEST=sha(mr)
    raw=read(PARENT/'prepared/runtime/safe_task_ingestion.py','1ee5000fe73d26110b9d287def26a90361cc03656a71e09504fcd93726090d52')
    assert raw.count(b"lstrip('Vv') != '1.1.23.196'")==1 and raw.count(b'538cd1fe8ab94ccc8e4946a01b723ebc25b973370f935d0a5672dd2a894c7221')==1
    raw=raw.replace(b"lstrip('Vv') != '1.1.23.196'",b"lstrip('Vv') != '1.1.23.197'").replace(b'538cd1fe8ab94ccc8e4946a01b723ebc25b973370f935d0a5672dd2a894c7221',BOUND_MANIFEST.encode())
    SI_SHA=sha(raw);put('safe_task_ingestion197.fixed.py',raw)
    put('BOUND197_RELEASE_SOURCE_ONLY.json',enc({'schema':'actual197_build_Source_tuple_only_v1','manifest_sha256':BOUND_MANIFEST,'manifest_identity_hash':sem,'source_hash':manifest['source_hash'],'package_hash':manifest['package_hash'],'worker_version':'1.1.23.197','actual_published_or_adopted':False,'old_task_deadline_or_economic_params_changed':False}))
    main()

if __name__ == '__main__': bind197()
