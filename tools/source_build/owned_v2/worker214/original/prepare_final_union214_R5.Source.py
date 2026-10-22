"""Exact 213 Source plus reviewed R3 task-page delta. Offline/create-only.

No compiler, extraction, shell, publisher, runtime, credential or network calls.
Main may point baseline at its already verified original213 ZIP extraction.
The output is not release eligible until actual new facts/anchor/build/review.
"""
import argparse,hashlib,json,os,stat
from pathlib import Path,PurePosixPath


def need(ok,why):
    if not ok:raise ValueError('final214_Source:'+why)


def sha(raw):return hashlib.sha256(raw).hexdigest()


def enc(value):return json.dumps(value,sort_keys=True,indent=2).encode()+b'\n'


def safe(name):
    need(type(name)is str and '\\'not in name and ':'not in name,'RELATIVE_MEMBER')
    p=PurePosixPath(name)
    need(not p.is_absolute()and str(p)==name and p.parts and
        all(v not in('','.','..')for v in p.parts),'SAFE_MEMBER')
    return name


def read(path,size,digest):
    path=Path(path).absolute()
    need(path.resolve(strict=True)==path and not any(p.is_symlink()for p in(path,*path.parents)),
        'PHYSICAL_SOURCE')
    before=path.lstat()
    need(type(size)is int and 0<=size<=2*1024**2 and before.st_size==size and
        stat.S_ISREG(before.st_mode)and before.st_nlink==1,'BOUNDED_SINGLE_LINK_SOURCE')
    ident=lambda s:(s.st_dev,s.st_ino,s.st_mode,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW),'rb')as f:
        need(ident(os.fstat(f.fileno()))==ident(before),'SOURCE_OPEN_CHANGED')
        raw=f.read(size+1)
        need(ident(os.fstat(f.fileno()))==ident(before)and ident(path.lstat())==ident(before),
            'SOURCE_READ_CHANGED')
    need(len(raw)==size and sha(raw)==digest,'SOURCE_WHOLE')
    return raw


def prepare(baseline,inventory,overlay,output):
    baseline,inventory,overlay,output=(Path(v).absolute()for v in(baseline,inventory,overlay,output))
    inv=json.loads(read(inventory,72364,
        'cb340225066265cd286a4d2014c88a1a87dabc5a0bcd6a1bfaf7d0b081f8c720'))
    manifest=json.loads(read(overlay/'SOURCE_OVERLAY_MANIFEST.json',6684,
        '9e3a8b1818ec725e81b6659654aa529f8f642eac23b3e7920df8e9ae8e6f7543'))
    files={};before={}
    for row in inv['files']:
        name=safe(row['path']);need(name not in files,'BASE_DUPLICATE')
        files[name]=read(baseline/name,row['size_bytes'],row['sha256'])
        before[name]={'bytes':len(files[name]),'sha256':sha(files[name])}
    need(len(files)==378 and sum(map(len,files.values()))==8693688,'BASE_213_378')
    expected={'qf_r19_owned_cli_v2/'+n for n in
        ('contract.py','native.py','runner.py','entry.py','inputs.py','daily_catalog.py')}
    expected|={'resource191/runtime/qf_ft9_received_cost_r1.py','local_worker_client.py','qf_owned_leaf_economics_v2.py',
        'resource191/runtime/ft9_original_qf_owned_leaf_economics_v2.py',
        'resource191/runtime/qf_r19_native_cli_r1/private_kernel/qf_owned_leaf_economics_v2.py'}
    expected|={'resource191/runtime/qf_r19_native_cli_r1/private_kernel/'+n for n in
        ('SOURCE_INDEX.json','qf_ft9_kernel_entry_r5.py','qf_ft9_kernel_command_r5.py')}
    rows=manifest['files'];need(len(rows)==14 and {r['package_path']for r in rows}==expected,
        'EXACT_FOURTEEN_FINAL_DELTA')
    changes=[]
    for row in rows:
        name=safe(row['package_path']);raw=read(overlay/safe(row['path']),row['bytes'],row['sha256'])
        need(before.get(name)==row['baseline'],'ACTUAL_BASELINE_BEFORE_IMAGE')
        files[name]=raw;changes.append({'path':name,'before':row['baseline'],
            'after':{'bytes':len(raw),'sha256':sha(raw)}})
    need(len(files)==379 and sum(map(len,files.values()))<=16*1024**2 and
        max(map(len,files.values()))<=2*1024**2,'FINAL_SOURCE_SIZE_CAP')
    facts=json.loads(files['qf_r19_owned_cli_v2/OWNED_V2_MODULE_BUILD_FACTS.json'])
    need(len(facts['modules'])==32 and
        sha(files['qf_r19_owned_cli_v2/OWNED_V2_MODULE_BUILD_FACTS.json'])==
        'a2e08fd256ea2fef16d8c27e06512aaccb61b8294c74c494ea965d45d524e3aa',
        'ORIGINAL_32_FACTS_DEPENDENCY_SELECTION_ONLY')
    dependency={}
    for module,row in facts['modules'].items():
        if module.startswith('qf_r19_owned_cli_v2.'):continue
        choices=[p for p in(module.replace('.','/')+'.py',
            'resource191/runtime/'+module.replace('.','/')+'.py')if p in files]
        need(len(choices)==1,'EXACT_ORIGINAL_MODULE_PATH:'+module)
        name=choices[0]
        # New pure helpers are real selected functions, not ignored globals or
        # old facts reused under a new Source hash.
        selection=None if module in('qf_owned_leaf_economics_v2',
            'ft9_original_qf_owned_leaf_economics_v2')else sorted(row['functions'])
        dependency[module]={'path':str(output/'package-source'/name),'functions':selection}
    need(not output.exists()and output.parent.resolve(strict=True)==output.parent and
        not any(p.is_symlink()for p in(output.parent,*output.parent.parents)),
        'CREATE_ONLY_PHYSICAL_OUTPUT')
    output.mkdir(mode=0o700)
    def put(name,raw):
        p=output/safe(name);p.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb')as f:f.write(raw)
    for name,raw in sorted(files.items()):
        put('package-source/'+name,raw)
        if name.startswith('qf_r19_owned_cli_v2/')and len(PurePosixPath(name).parts)==2 and name.endswith('.py'):
            put('facts-source/'+name,raw)
    put('DEPENDENCY_MAP.json',enc(dependency))
    put('PATCH_MANIFEST.json',enc({'schema':'final214_Source_delta_v3','changes':changes,
        'unchanged_baseline':sum(name not in expected for name in before),
        'facts_and_independent_anchor_still_provisional':True}))
    inventory={'schema':'final214_provisional_Source_inventory_v3','worker_version':'1.1.23.214',
        'release_build_eligible':False,'files':[{'path':name,'size_bytes':len(raw),'sha256':sha(raw)}
            for name,raw in sorted(files.items())]}
    put('SOURCE_INVENTORY_PROVISIONAL.json',enc(inventory))
    result={'schema':'final214_offline_Source_union_result_v3',
        'status':'PROVISIONAL_NEW_FACTS_ANCHOR_ORIGINAL_BUILD_REVIEW_REQUIRED',
        'files':len(files),'expanded_bytes':sum(map(len,files.values())),
        'max_member_bytes':max(map(len,files.values())),'overlay_manifest_sha256':
            '9e3a8b1818ec725e81b6659654aa529f8f642eac23b3e7920df8e9ae8e6f7543',
        'old_facts_reused':False,'new_modulefacts_built':False,
        'new_daily_module':'qf_r19_owned_cli_v2.daily_catalog',
        'compiler':'actual CPython3.11.15 original build_owned_v2_facts.Source.py',
        'facts_args':['--source-root',str(output/'facts-source'),'--fingerprint-source',
            str(output/'package-source/qf_r19_code_fingerprint.py'),'--dependency-map',
            str(output/'DEPENDENCY_MAP.json'),'--output',str(output/'ACTUAL_NEW_MODULE_BUILD_FACTS.json')],
        'Root_Windows_Native_calls':0,'effective_research_bytes':0,'production_effect':False}
    put('UNION_RESULT.json',enc(result));raw=(output/'UNION_RESULT.json').read_bytes()
    return {'path':str(output),'bytes':len(raw),'sha256':sha(raw),'files':len(files),
        'expanded_bytes':result['expanded_bytes']}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--baseline',type=Path,required=True);p.add_argument('--inventory',type=Path,required=True)
    p.add_argument('--overlay',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();print(json.dumps(prepare(a.baseline,a.inventory,a.overlay,a.output)))
