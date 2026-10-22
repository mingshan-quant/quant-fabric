"""Finite offline 214 finalizer and mechanical original ZIP/WR adapter.

No compiler, shell, network, publisher, signer, Worker, service, grant or Task.
Actual Root 3.11.15 compilation and a new honest receipt are required inputs.
Original ZIP/WR packaging separately requires its exact 3.13.3 toolchain.
"""
import argparse,ast,builtins,dis,hashlib,io,json,os,re,stat,sys,types,unicodedata,zipfile,zlib
from copy import deepcopy
from datetime import datetime,timezone
from pathlib import Path,PurePosixPath
from types import SimpleNamespace

VERSION='1.1.23.214'
TOOLCHAIN={'implementation':'cpython','python':[3,13,3],'zlib_compile':'1.2.12',
    'zlib_runtime':'1.2.12','zipfile_source_sha256':
    '6c4dc603a4e63d262a3ddb8671dd68eeacfe26ab868bd8898ca52e85885fca44'}
ORIGINAL197_REF=(8650,'87550e1113c3a3b2bacc25b2a260b026ac2933092072c7d6b5ddf21149666539')
ORIGINAL_PACKAGE_PIN='ed15a3ea39b3ac3075a8f9114ce8210b597777702e27c03168ff5732e77f864f'
WR_PIN='ee269de88b82a87bb2e92b0a43e9a859d9aaf75874892704bb1752d0a0c3cfab'
FACTS_BUILDER_REF=(6407,'99b9a17d294a1c97ccc75b7d6ebff9d3b25146de89e047a4446ab8ddb5e84fe0')


def need(value,code):
    if not value:raise ValueError('original214_offline:'+code)


def sha(raw):return hashlib.sha256(raw).hexdigest()


def safe(name):
    need(type(name)is str and '\\'not in name and ':'not in name,'RELATIVE_MEMBER')
    p=PurePosixPath(name)
    need(p.parts and not p.is_absolute()and str(p)==name and
        all(x not in('','.','..')for x in p.parts),'PHYSICAL_RELATIVE_MEMBER')
    return name


def read(path,cap,pin=None):
    path=Path(path).absolute();before=path.lstat()
    need(path.resolve(strict=True)==path and not any(p.is_symlink()for p in(path,*path.parents))and
        stat.S_ISREG(before.st_mode)and before.st_nlink==1 and
        0<before.st_size<=cap,'BOUNDED_SINGLE_LINK_INPUT')
    ident=lambda v:(v.st_dev,v.st_ino,v.st_mode,v.st_nlink,v.st_size,v.st_mtime_ns,v.st_ctime_ns)
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW),'rb')as f:
        need(ident(os.fstat(f.fileno()))==ident(before),'INPUT_OPEN_CHANGED')
        raw=f.read(cap+1)
        need(ident(os.fstat(f.fileno()))==ident(before)and ident(path.lstat())==ident(before),
            'INPUT_READ_CHANGED')
    need(len(raw)==before.st_size and(pin is None or sha(raw)==pin),'WHOLE_INPUT')
    return raw


def referenced(root,ref,cap):
    need(type(ref)is dict and set(ref)=={'path','bytes','sha256'}and
        type(ref['bytes'])is int and 0<ref['bytes']<=cap and
        type(ref['sha256'])is str and re.fullmatch('[0-9a-f]{64}',ref['sha256']),
        'EXACT_WHOLE_INPUT_REF')
    raw=read(Path(root)/safe(ref['path']),cap,ref['sha256'])
    need(len(raw)==ref['bytes'],'EXACT_INPUT_BYTES')
    return raw


def parsed(raw):
    def pairs(items):
        value={}
        for k,v in items:need(k not in value,'DUPLICATE_JSON_KEY');value[k]=v
        return value
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:need(False,'NONFINITE_JSON'))


def encoded(value):return(json.dumps(value,sort_keys=True,indent=2,ensure_ascii=False)+'\n').encode()


def inventory(files):
    return[{'path':name,'size_bytes':len(raw),'sha256':sha(raw)}for name,raw in sorted(files.items())]


def create(directory,name,raw):
    name=safe(name);p=Path(directory)/name
    need(p.parent==Path(directory)and len(raw)<=4*1024**2,'FINITE_BUILD_OUTPUT_ONLY')
    with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb')as f:f.write(raw)


def utc(value):
    need(type(value)is str and re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)',value),
        'FULL_AWARE_UTC_REQUIRED')
    return datetime.fromisoformat(value.replace('Z','+00:00')).astimezone(timezone.utc)


def validate_request(root,request):
    need(type(request)is dict and set(request)=={'schema','event_id','worker_version',
        'build_seed_utc','actual_Main_decision_ref','final_Source_review_manifest_ref',
        'parent_manifest_ref','parent_zip_ref','union_inventory_ref','facts_input_manifest_ref','facts_ref',
        'facts_receipt_ref','original197_Source_ref','original_WR_Source_ref',
        'original_package_Source_ref','facts_builder_Source_ref'}and
        request['schema']=='Main_actual214_finite_offline_build_inputs_v1'and
        request['worker_version']==VERSION and type(request['event_id'])is str and
        re.fullmatch(r'R25-SDK214-[A-Za-z0-9_.-]{1,80}',request['event_id']),
        'FINAL214_EXACT_REQUEST_NO_OLD213_CORRECTIVE_RECEIPT')
    utc(request['build_seed_utc'])
    d=referenced(root,request['actual_Main_decision_ref'],8192)
    need(len(d)==1500 and sha(d)=='e7f20a28b3f895389c36297b47df5354d11063c0716abc2caea1cb0ccfab2334',
        'ACTUAL214_MAIN_VERSION_DECISION')
    r=referenced(root,request['final_Source_review_manifest_ref'],32768)
    need(len(r)==5513 and sha(r)=='67c6ce46f29558a083fbfb8689e350c03a2c3f5b34530418abbcafca22e5fe8d',
        'FINAL_R5_SOURCE_REVIEW_CUSTODY')
    for key,expected in(('original197_Source_ref',ORIGINAL197_REF),
        ('facts_builder_Source_ref',FACTS_BUILDER_REF)):
        raw=referenced(root,request[key],65536)
        need((len(raw),sha(raw))==expected,'ORIGINAL_BUILD_SOURCE_PIN:'+key)
    need(sha(referenced(root,request['original_WR_Source_ref'],65536))==WR_PIN and
        sha(referenced(root,request['original_package_Source_ref'],65536))==ORIGINAL_PACKAGE_PIN,
        'ORIGINAL_WR_PACKAGE_SOURCE_PINS')
    parent=parsed(referenced(root,request['parent_manifest_ref'],256*1024))
    blob=referenced(root,request['parent_zip_ref'],4*1024**2)
    need(Path(request['parent_manifest_ref']['path']).name==
        'local-worker-client_windows_v1.1.23.213_manifest.json','FIXED_ACTUAL213_PARENT_BASENAME')
    need(str(parent.get('worker_version')).removeprefix('V')=='1.1.23.213'and
        parent.get('package_hash')==parent.get('zip_sha256')==sha(blob)and
        parent.get('package_size_bytes')==len(blob)and len(parent.get('files',[]))==378,
        'ACTUAL_CURRENT213_MANIFEST_ZIP')
    return parent


def verify_actual_facts(root,request,files):
    raw=referenced(root,request['facts_ref'],1048576);facts=parsed(raw)
    receipt=parsed(referenced(root,request['facts_receipt_ref'],16384))
    fields={'schema','event_id','status','compiler_started_at','compiler_finished_at',
        'compiler_exit_code','compiler_identity','platform','facts_builder_Source_ref',
        'source_inputs_manifest_ref','facts_ref','stdout_ref','stderr_bytes','stderr_sha256',
        'fixture_only','native_research_service_or_ledger_write'}
    need(type(receipt)is dict and set(receipt)==fields and
        receipt['schema']=='actual_Root214_modulefacts_compile_receipt_v1'and
        receipt['event_id']==request['event_id']and receipt['status']=='ACTUAL_COMPILE_FINISHED'and
        receipt['compiler_exit_code']==0 and type(receipt['compiler_exit_code'])is int and
        receipt['fixture_only']is False and receipt['native_research_service_or_ledger_write']is False and
        receipt['compiler_identity']==facts.get('compiler')=={'cache_tag':'cpython-311',
            'fingerprint_schema':'cpython311_finite_exact_code_graph_v2',
            'implementation':'cpython','magic_number':'a70d0d0a','optimize':0,'version':[3,11,15]}and
        type(facts['compiler']['optimize'])is int and
        receipt['platform']=='linux'and receipt['facts_builder_Source_ref']==request['facts_builder_Source_ref']and
        receipt['source_inputs_manifest_ref']==request['facts_input_manifest_ref']and
        receipt['facts_ref']==request['facts_ref']and receipt['stderr_bytes']==0 and
        receipt['stderr_sha256']==sha(b''),'NEW_ACTUAL_ROOT214_COMPILER_RECEIPT_REQUIRED')
    need(utc(receipt['compiler_started_at'])<=utc(receipt['compiler_finished_at']),
        'ACTUAL_COMPILER_EVENT_ORDER')
    stdout=parsed(referenced(root,receipt['stdout_ref'],8192))
    need(stdout=={'bytes':len(raw),'sha256':sha(raw)},'COMPLETE_COMPILER_TERMINAL_STDOUT_JOIN')
    need(facts.get('schema')=='r19_owned_leaf_build_facts_v1'and type(facts.get('modules'))is dict,
        'ACTUAL_NEW_MODULEFACTS')
    old=parsed(files['qf_r19_owned_cli_v2/OWNED_V2_MODULE_BUILD_FACTS.json'])
    names=set(old['modules'])|{'qf_r19_owned_cli_v2.daily_catalog'}
    need(len(names)==33 and set(facts['modules'])==names,'FULL_EXACT33_NEW_MODULE_CLOSURE')
    inputs=parsed(referenced(root,request['facts_input_manifest_ref'],256*1024))
    need(type(inputs)is dict and set(inputs)=={'bundle_bytes','bundle_sha256',
        'datafacts_rebuilt','files','schema','version'}and
        inputs['schema']=='r19_exact_offline_facts_input_allowlist_v1'and
        inputs['version']==VERSION and inputs['datafacts_rebuilt']is False and
        type(inputs['files'])is dict and len(inputs['files'])==36,
        'ACTUAL_COMPILE34_PLUS_TWO_TOOLS_MANIFEST')
    source_keys={'bound-sources/'+n.replace('.','/')+'.py'for n in names}
    source_keys.add('bound-sources/qf_r19_owned_cli_v2/qualified.py')
    need(set(inputs['files'])==source_keys|{'tools/build_owned_v2_facts.Source.py',
        'tools/functions.final.json'}and
        inputs['files']['tools/build_owned_v2_facts.Source.py']=={
            'bytes':FACTS_BUILDER_REF[0],'sha256':FACTS_BUILDER_REF[1]},
        'EXACT34_SOURCE_AND_ORIGINAL_TWO_TOOLS')
    anchor=files['qf_r19_owned_cli_v2/qualified.py'].decode()
    node=next(n for n in ast.parse(anchor).body if isinstance(n,ast.Assign)and
        any(isinstance(t,ast.Name)and t.id=='FACTS_REF'for t in n.targets))
    fragment=ast.get_source_segment(anchor,node)
    unbound=anchor.replace(fragment,'FACTS_REF = None',1).encode()
    need(inputs['files']['bound-sources/qf_r19_owned_cli_v2/qualified.py']=={
        'bytes':len(unbound),'sha256':sha(unbound)},'INDEPENDENT_UNBOUND_ANCHOR_ACTUAL_INPUT')
    for name,row in facts['modules'].items():
        candidates=[n for n in(name.replace('.','/')+'.py','resource191/runtime/'+name.replace('.','/')+'.py')if n in files]
        need(len(candidates)==1,'MODULE_PATH_JOIN:'+name)
        source=files[candidates[0]]
        need(row.get('bytes')==len(source)and row.get('sha256')==sha(source)and
            type(row.get('functions'))is dict,'MODULE_SOURCE_WHOLE_JOIN:'+name)
        need(inputs['files']['bound-sources/'+name.replace('.','/')+'.py']=={
            'bytes':len(source),'sha256':sha(source)},'ACTUAL_ROOT_SOURCE_INPUT_JOIN:'+name)
        if name in old['modules']:
            need(set(old['modules'][name]['functions'])<=set(row['functions']),
                'OLD_SELECTED_FUNCTION_NOT_DROPPED:'+name)
        if name in('qf_owned_leaf_economics_v2','ft9_original_qf_owned_leaf_economics_v2'):
            all_functions={n.name for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)}
            need(all_functions==set(row['functions'])and
                {'daily_selected','_daily_page','_daily_strategy'}<=all_functions,
                'ALL_OLD_AND_NEW_ECONOMIC_HELPERS_QUALIFIED')
        if name=='qf_r19_owned_cli_v2.daily_catalog':
            source_functions={n.name for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)}
            need(source_functions==set(row['functions']),'ALL_CONTEXT_FUNCTIONS_QUALIFIED')
        for f in row['functions'].values():
            need(type(f)is dict and set(f)=={'code_sha256','defaults_repr','kwdefaults_repr'}and
                re.fullmatch('[0-9a-f]{64}',f['code_sha256'])and
                type(f['defaults_repr'])is str and type(f['kwdefaults_repr'])is str,
                'FUNCTION_FACT_SHAPE')
    resource=facts.get('build_resource')
    need(type(resource)is dict and resource.get('allocation_limit_kind')=='RLIMIT_AS'and
        type(resource.get('allocation_limit_bytes'))is int and
        0<resource['allocation_limit_bytes']<=512*1024**2 and
        type(resource.get('peak_rss_bytes'))is int and
        0<resource['peak_rss_bytes']<=resource['allocation_limit_bytes'],
        'ORIGINAL_BOUNDED_ROOT_COMPILER_RESOURCE')
    return raw,receipt


def finalize(root,request,union,output):
    root,union,output=map(lambda p:Path(p).absolute(),(root,union,output))
    parent=validate_request(root,request)
    inv=parsed(referenced(root,request['union_inventory_ref'],256*1024))
    need(inv.get('schema')=='final214_provisional_Source_inventory_v3'and
        inv.get('release_build_eligible')is False and inv.get('worker_version')==VERSION and
        len(inv['files'])==379,'PROVISIONAL_379_UNION')
    files={}
    for row in inv['files']:
        name=safe(row['path']);need(name not in files,'NO_DUPLICATE_UNION_MEMBER')
        if row['size_bytes']==0:
            p=union/'package-source'/name;s=p.lstat()
            need(row['sha256']==sha(b'')and p.resolve(strict=True)==p and
                not p.is_symlink()and stat.S_ISREG(s.st_mode)and s.st_nlink==1 and s.st_size==0,
                'EMPTY_SOURCE_WHOLE');body=b''
        else:body=read(union/'package-source'/name,2*1024**2,row['sha256'])
        need(len(body)==row['size_bytes'],'UNION_MEMBER_BYTES');files[name]=body
    need(sum(map(len,files.values()))<=16*1024**2,'EXPANDED_SOURCE_LIMIT')
    newfacts,receipt=verify_actual_facts(root,request,files)
    anchor='qf_r19_owned_cli_v2/qualified.py';old=files[anchor].decode()
    node=next(n for n in ast.parse(old).body if isinstance(n,ast.Assign)and
        any(isinstance(t,ast.Name)and t.id=='FACTS_REF'for t in n.targets))
    previous=ast.literal_eval(node.value)
    need(previous is None or previous=={'basename':'OWNED_V2_MODULE_BUILD_FACTS.json','bytes':127069,
        'sha256':'a2e08fd256ea2fef16d8c27e06512aaccb61b8294c74c494ea965d45d524e3aa'},
        'ORIGINAL213_OR_EXPLICIT_UNBOUND_INDEPENDENT_ANCHOR')
    fragment=ast.get_source_segment(old,node);need(old.count(fragment)==1,'ONE_ANCHOR')
    ref={'basename':'OWNED_V2_MODULE_BUILD_FACTS.json','bytes':len(newfacts),'sha256':sha(newfacts)}
    files[anchor]=old.replace(fragment,'FACTS_REF = '+repr(ref),1).encode()
    files['qf_r19_owned_cli_v2/OWNED_V2_MODULE_BUILD_FACTS.json']=newfacts
    need(not output.exists()and output.parent.resolve(strict=True)==output.parent and
        not any(p.is_symlink()for p in(output.parent,*output.parent.parents)),
        'CREATE_ONLY_PHYSICAL_FINAL_COMPOSITION')
    output.mkdir(mode=0o700);(output/'package-source').mkdir(mode=0o700)
    for name,body in sorted(files.items()):
        p=output/'package-source'/name;p.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb')as f:f.write(body)
    base={'worker_version':'1.1.23.213','manifest_sha256':request['parent_manifest_ref']['sha256'],
        'package_sha256':request['parent_zip_ref']['sha256'],'source_hash':parent['source_hash'],
        'members':378}
    result={'schema':'actual214_offline_composition_with_new_Root_facts_v1','worker_version':VERSION,
        'source_only':True,'publication':False,'native_or_research_executed':False,
        'fixture_only':False,'base_identity':base,'members_current':379,'member_count_final':379,
        'typed_transition_source_integrated':True,'build_seed_utc':request['build_seed_utc'],
        'actual214_request':deepcopy(request),'facts_receipt_sha256':request['facts_receipt_ref']['sha256'],
        'Root214_compiler_exit_code':receipt['compiler_exit_code'],'new_module_count':33,
        'old213_corrective_receipt_reused':False,'release_build_eligible':True}
    create(output,'SOURCE_INVENTORY.json',encoded({'profile_integrated':True,'files':inventory(files)}))
    create(output,'COMPOSITION_RESULT.json',encoded(result))
    return result


def original_namespace(root,request):
    source=referenced(root,request['original197_Source_ref'],65536)
    names={'original_functions','original_dependency_closure','read_inventory_member','build'}
    nodes=[n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)and n.name in names]
    need({n.name for n in nodes}==names,'EXACT_ORIGINAL_FOUR_PURE_FUNCTIONS')
    c=SimpleNamespace(need=need,read=read,parsed=parsed,sha=sha,safe=safe,inventory=inventory,
        create=create,VERSION=VERSION,MAX_MEMBER=2*1024**2,
        BASE=(Path(root)/request['parent_manifest_ref']['path']).parent,
        BASE_META=request['parent_manifest_ref']['sha256'])
    env=dict(globals(),c=c,ALG=(Path(root)/request['original_WR_Source_ref']['path']).parent.parent)
    need((env['ALG']/'wr/build_definition.py').absolute()==
        (Path(root)/request['original_WR_Source_ref']['path']).absolute()and
        (env['ALG']/'wr/inputs/build_fixed193.py').absolute()==
        (Path(root)/request['original_package_Source_ref']['path']).absolute(),
        'EXACT_ORIGINAL_ALGORITHM_DIRECTORY_LAYOUT')
    rendered=[]
    replacements={"'local-worker-client_windows_v1.1.23.196_manifest.json'":
        "'local-worker-client_windows_v1.1.23.213_manifest.json'",
        'worker197_actual196_PS5_actor_forward_v1':'worker214_actual213_task_scoped_daily_SDK_v1',
        'worker197_offline_release_identity_v1':'worker214_offline_release_identity_v1',
        'worker197_single_original_package_build_v1':'worker214_single_original_package_build_v1'}
    for n in nodes:
        text=ast.get_source_segment(source.decode(),n)
        if n.name=='build':
            for old,new in replacements.items():
                need(text.count(old)==1,'ONE_ORIGINAL_BUILD_LITERAL:'+old);text=text.replace(old,new,1)
        rendered.append(text)
    exec(compile('\n\n'.join(rendered),'<pinned-original-four-functions-214-labels>','exec',dont_inherit=True),env)
    return env


def verify_zip(blob,files):
    need(0<len(blob)<=4*1024**2 and sum(map(len,files.values()))<=16*1024**2,
        'EXACT214_ZIP_AND_EXPANDED_CAP')
    with zipfile.ZipFile(io.BytesIO(blob))as archive:
        seen=set();total=0
        for item in archive.infolist():
            name=safe(item.filename);mode=(item.external_attr>>16)&0xffff
            need(name not in seen and name in files and not item.is_dir()and
                not stat.S_ISLNK(mode)and not(item.flag_bits&1)and
                item.file_size==len(files[name])<=2*1024**2 and
                archive.read(item)==files[name],'EXACT_MEMBER_PHYSICAL_WHOLE_SIZE')
            total+=item.file_size;seen.add(name)
        need(seen==set(files)and total==sum(map(len,files.values())),'ALL_EXACT_MEMBERS')
    return True


def build(root,request,composition,output):
    root,composition,output=map(lambda p:Path(p).absolute(),(root,composition,output))
    validate_request(root,request)
    result=parsed(read(composition/'COMPOSITION_RESULT.json',256*1024))
    need(result.get('schema')=='actual214_offline_composition_with_new_Root_facts_v1'and
        result.get('actual214_request')==request and result.get('new_module_count')==33 and
        result.get('Root214_compiler_exit_code')==0 and result.get('fixture_only')is False and
        result.get('release_build_eligible')is True,'FINAL_ACTUAL214_COMPOSITION')
    env=original_namespace(root,request)
    # Original global/dependency and exact toolchain checks execute unchanged.
    identity=env['build'](composition,output,request['build_seed_utc'])
    files={r['path']:(composition/'package-source'/r['path']).read_bytes()
        for r in parsed(read(composition/'SOURCE_INVENTORY.json',256*1024))['files']}
    verify_zip(read(output/identity['package_name'],4*1024**2),files)
    return identity


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('mode',choices=('finalize','build'))
    p.add_argument('--input-root',type=Path,required=True);p.add_argument('--request',type=Path,required=True)
    p.add_argument('--union',type=Path);p.add_argument('--composition',type=Path,required=True)
    p.add_argument('--output',type=Path)
    a=p.parse_args();request=parsed(read(a.request,32768))
    if a.mode=='finalize':
        need(a.union is not None and a.output is None,'FINALIZE_ARGS')
        result=finalize(a.input_root,request,a.union,a.composition)
        print(json.dumps({'status':'OFFLINE_COMPOSITION_ONLY','members':result['member_count_final'],
            'version':VERSION,'publication':False}))
    else:
        need(a.union is None and a.output is not None,'BUILD_ARGS')
        build(a.input_root,request,a.composition,a.output)
