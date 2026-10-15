"""Fixed 305-member offline release definition. No publisher or application imports."""
import argparse
import ast
from copy import deepcopy
from datetime import datetime
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import unicodedata
import zipfile
import zlib

HERE=Path(__file__).absolute().parent
SOURCE=HERE.parent
MISSION=SOURCE.parent
RUN=MISSION.parent
BASE193=RUN/'worker193-actual192-forward-preparation-r1'
BASE194=RUN/'worker194-pre-v6-control-r1'
API=RUN.parents[1]/'r72-research-continuation-20261002/main-docs/runtime/api/main.py'
VERSION='1.1.23.195'
STAMP='2026-10-15T05:26:15+00:00'
PACKAGE='local-worker-client_windows_v'+VERSION+'.zip'
META=PACKAGE.removesuffix('.zip')+'_manifest.json'
SCOPE='worker_next_single_305_offline_release_definition_195_r1'
INPUT_SHA='20a9bc43e18074dc60c6e3654db36a231c4e37ce2ed1abc3131a215a9ac7b8c2'
OCCUPANCY_NAME='WORKER_FUTURE195_NAMED_OCCUPANCY_READ_ONLY.json'
OCCUPANCY_SHA='d286195132327f4f35a45f999cfc446b2c8a5c42e6c2f8342b0db70547409245'
PINS={
 'builder193':'ed15a3ea39b3ac3075a8f9114ce8210b597777702e27c03168ff5732e77f864f',
 'builder194':'1be464e4a109aa66eff780a05fcdedc814eff0c00e39f6ef3557c10d9ef2aa33',
 'adapter193':'163f5752c66af62a56e94e261b0aaf661e69663f1df800da5b797b22368763b4',
 'engine169':'66913246b39e5597c902277e6f8c8877c8606355a0db9409dc2faed315548ae6',
 'api':'3d7b30de943a0dcc6971aec8752bcc764712c15ecda153ba1e1488be8dd4e407',
 'zip193':'0d03fab0812121384feca91007a72ce0b7019b72dca335fae6bfb937e5724778',
 'meta193':'0b436536ec287a34dfaca879cf191f46ba078937839cb8ca454ab403675b3e1a',
 'identity193':'50dd8c69000d3440e9d578abaa53cddb6fb7395d40517ba0231ec5d7980184a7',
 'zip194':'e22fe485af98647f88d7287849bbbb44a43b3daf95911bb4c8e21402e59e5cab',
 'meta194':'e5546d99f50c9944627f233fad5182f9d710bf5a142d414b9a102ef330e3e745',
 'identity194':'5d460093ab824146b736eb11dd39a78b9f3d66049082343be5a616c9c0c1d56f'}
TOOLCHAIN={'implementation':'cpython','python':[3,13,3],'zlib_compile':'1.2.12','zlib_runtime':'1.2.12',
 'zipfile_source_sha256':'6c4dc603a4e63d262a3ddb8671dd68eeacfe26ab868bd8898ca52e85885fca44'}
INHERIT=('schema_version','immutable_release_manifest','host_handoff_contract','capabilities',
 'required_capabilities','routing_capabilities','runtime_capabilities','supported_task_types','capability_layers',
 'hash_semantics','manifest_identity_hash_semantics','credential_delivery_contract','public_package_credentials')


def need(ok,code):
    if not ok:raise ValueError(code)


def sha(raw):return hashlib.sha256(raw).hexdigest()
def canonical(value):return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
def encoded(value):return (json.dumps(value,sort_keys=True,indent=2,ensure_ascii=True,allow_nan=False)+'\n').encode()
def unique(pairs):
    out={}
    for key,value in pairs:need(key not in out,'DUPLICATE_JSON_KEY');out[key]=value
    return out
def parsed(raw):return json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _:need(False,'NONFINITE_JSON'))


def read(path,pin=None):
    path=Path(path).absolute()
    need(path.resolve(strict=True)==path,'INPUT_ALIAS')
    before=path.lstat()
    need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and before.st_size<=16*1024**2,'INPUT_FILE_BOUND')
    shape=lambda s:(s.st_dev,s.st_ino,s.st_mode,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as stream:
        need(shape(os.fstat(stream.fileno()))==shape(before),'INPUT_OPEN_DRIFT')
        raw=stream.read(16*1024**2+1)
        need(shape(os.fstat(stream.fileno()))==shape(before),'INPUT_READ_DRIFT')
    need(shape(path.lstat())==shape(before) and len(raw)==before.st_size,'INPUT_PATH_DRIFT')
    need(pin is None or sha(raw)==pin,'INPUT_PIN:'+path.name)
    return raw


def safe(name):
    need(type(name) is str and name and len(name)<=200 and unicodedata.normalize('NFC',name)==name,'MEMBER_NAME')
    p=PurePosixPath(name)
    need(p.parts and not p.is_absolute() and str(p)==name and '\\' not in name and ':' not in name and '\0' not in name,'MEMBER_PATH')
    reserved={'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}
    for part in p.parts:
        need(part not in ('.','..') and part.rstrip(' .')==part and
             not any(ord(ch)<32 or ch in '<>"|?*' for ch in part) and part.split('.')[0].upper() not in reserved,'WINDOWS_MEMBER_ALIAS')
    return name


def inventory(files):
    folded=set()
    for name,raw in files.items():
        safe(name);need(type(raw) is bytes,'SOURCE_BYTES')
        need(name.casefold() not in folded,'CASEFOLD_COLLISION');folded.add(name.casefold())
    for name in files:
        need(not any(str(p).casefold() in folded for p in PurePosixPath(name).parents if str(p)!='.'),'FILE_DIRECTORY_COLLISION')
    need(len(files)<=512 and sum(map(len,files.values()))<=32*1024**2,'ZIP_TOTAL_BOUND')
    return [dict(path=n,size_bytes=len(raw),sha256=sha(raw)) for n,raw in sorted(files.items())]


def validate_zip(blob,rows):
    need(len(blob)<=16*1024**2 and type(rows) is list,'ZIP_ENVELOPE_BOUND')
    expected={}
    for row in rows:
        safe(row['path']);need(row['path'] not in expected,'DUPLICATE_MANIFEST_MEMBER')
        need(type(row['size_bytes']) is int and 0<=row['size_bytes']<=4*1024**2 and
             type(row['sha256']) is str and re.fullmatch('[0-9a-f]{64}',row['sha256']),'MANIFEST_MEMBER_SHAPE')
        expected[row['path']]=row
    need(sum(r['size_bytes'] for r in rows)<=32*1024**2,'ZIP_DECLARED_TOTAL_BOUND')
    result={}
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        need(archive.comment==b'','ZIP_COMMENT')
        infos=archive.infolist()
        need(len(infos)==len(expected) and {i.filename for i in infos}==set(expected),'ZIP_EXACT_INVENTORY')
        for info in infos:
            name=safe(info.filename)
            need(name not in result and not info.is_dir() and info.create_system==3 and
                 stat.S_ISREG(info.external_attr>>16) and not info.flag_bits&1 and
                 info.compress_type==zipfile.ZIP_DEFLATED and not info.extra and not info.comment,'ZIP_MEMBER_KIND')
            row=expected[name]
            need(info.file_size==row['size_bytes'],'ZIP_DECLARED_MEMBER_SIZE')
            with archive.open(info) as stream:raw=stream.read(row['size_bytes']+1)
            need(len(raw)==row['size_bytes'] and sha(raw)==row['sha256'],'ZIP_MEMBER_BYTES:'+name)
            result[name]=raw
    inventory(result)
    return result


def literal(raw,name):
    nodes=[n for n in ast.parse(raw).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in n.targets)]
    need(len(nodes)==1,'DECLARATION_ABI:'+name)
    return ast.literal_eval(nodes[0].value)


def select_functions(raw,names,namespace,filename):
    tree=ast.parse(raw);nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
    need({n.name for n in nodes}==set(names),'SELECTED_ORIGINAL_FUNCTION_ABI')
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(filename),'exec',dont_inherit=True),namespace)


def toolchain():
    return {'implementation':sys.implementation.name,'python':list(sys.version_info[:3]),
        'zlib_compile':zlib.ZLIB_VERSION,'zlib_runtime':zlib.ZLIB_RUNTIME_VERSION,
        'zipfile_source_sha256':sha(read(Path(zipfile.__file__)))}


def package(files,stamp,original_builder):
    inventory(files);need(toolchain()==TOOLCHAIN,'FIXED_DETERMINISTIC_TOOLCHAIN_REQUIRED')
    env={'datetime':datetime,'io':io,'zipfile':zipfile,'stat':stat,'safe':safe}
    select_functions(original_builder,{'package'},env,BASE193/'build_fixed193.py')
    blob=env['package'](files,{'generated_utc':stamp})
    need(validate_zip(blob,inventory(files))==files,'PACKAGED_SAME_BYTES')
    return blob


def source_inputs():
    raw=read(SOURCE/'DELIVERY_MANIFEST.json',INPUT_SHA);delivery=parsed(raw)
    need(delivery['file_count']==len(delivery['files'])==345 and sum(r['bytes'] for r in delivery['files'])==8783666,'RECEIVED_345_BYTE_SCOPE')
    received={}
    for row in delivery['files']:
        name=safe(row['path']);need(name not in received,'SOURCE_DELIVERY_DUPLICATE')
        body=read(SOURCE/name,row['sha256']);need(len(body)==row['bytes'],'SOURCE_DELIVERY_SIZE')
        received[name]=body
    source=parsed(received['candidate/SOURCE_INVENTORY.json']);need(source['worker_version']==VERSION and source['members']==305,'FUTURE_SOURCE_VERSION')
    files={r['path']:received['candidate/package-source/'+safe(r['path'])] for r in source['files']}
    need(inventory(files)==source['files'],'EXACT_305_SOURCE_INVENTORY')
    need(literal(files['local_worker_client.py'],'VERSION')==VERSION and sha(files['local_worker_client.py'])==source['source_hash'],'FUTURE_WORKER_IDENTITY')
    return received,files


def original_definition(version):
    root=BASE193/'release193' if version=='193' else BASE194/'release194'
    name='local-worker-client_windows_v1.1.23.'+version+'.zip';meta_name=name.removesuffix('.zip')+'_manifest.json'
    blob=read(root/name,PINS['zip'+version]);raw=read(root/meta_name,PINS['meta'+version]);ident_raw=read(root/'RELEASE_IDENTITY.json',PINS['identity'+version])
    meta=parsed(raw);identity=parsed(ident_raw);files=validate_zip(blob,meta['files'])
    need(identity['package_sha256']==meta['package_hash']==meta['zip_sha256']==sha(blob) and
         identity['manifest_sha256']==sha(raw) and identity['manifest_identity_hash']==sha(canonical(meta)) and
         identity['source_hash']==meta['source_hash']==sha(files['local_worker_client.py']) and
         meta['worker_version']==meta['current_worker_version']=='V1.1.23.'+version,'ORIGINAL_PACKAGE_MANIFEST_ABI')
    return blob,raw,ident_raw,files


def validate_closure(files):
    for name,prefix in (('resource191/TYPED_IMPLEMENTATION_PINS.json','resource191/'),('resource191/RESOURCE_COMPAT_ORIGINAL_PINS.json','')):
        for module,row in parsed(files[name])['members'].items():
            raw=files[safe(prefix+row['path'])]
            need(len(raw)==row['bytes'] and sha(raw)==row['sha256'],'CLOSED_SOURCE_ORIGIN:'+module)
    need(literal(files['resource191/runtime/qf_typed_migration_r2/loaded.py'],'INDEX_SHA')==sha(files['resource191/TYPED_IMPLEMENTATION_PINS.json']),'LOADED_INDEX_BINDING')
    need('qf_active_state_results.py' in literal(files['qf_d_readonly_bootstrap.py'],'READ_CLOSURE'),'BOUNDED_HELPER_IN_READ_CLOSURE')


def manifest_candidate(old193,old194,files,blob):
    meta={}
    for key in INHERIT:
        need(old193[key]==old194[key],'ORIGINAL193194_STABLE_MANIFEST_FIELD:'+key)
        meta[key]=deepcopy(old193[key])
    old_url=old193['download_url'];need(old_url.rsplit('/',1)[-1]=='local-worker-client_windows_v1.1.23.193.zip','ORIGINAL_DOWNLOAD_ROUTE')
    meta.update(worker_version='V'+VERSION,current_worker_version='V'+VERSION,
        manifest_id='local-worker-client_windows_v1_V'+VERSION,generated_at=STAMP,updated_at=STAMP,
        source_hash=sha(files['local_worker_client.py']),package_hash=sha(blob),zip_sha256=sha(blob),package_size_bytes=len(blob),
        files=inventory(files),download_url=old_url.rsplit('/',1)[0]+'/'+PACKAGE,
        manifest_url=old193['manifest_url'],independent_package_acceptance=False,
        offline_source_build_only=True,publication=False,native_acceptance=False,signature=None)
    return meta


def source_inverse(candidate,original,changes):
    result=dict(candidate)
    need(set(result)==set(original)|{r['path'] for r in changes if r['old_sha256'] is None},'INVERSE_CANDIDATE_SET')
    for row in changes:
        name=row['path'];need(sha(result[name])==row['sha256'],'INVERSE_FUTURE_PREIMAGE')
        if row['old_sha256'] is None:del result[name]
        else:
            need(sha(original[name])==row['old_sha256'],'INVERSE_ORIGINAL_PREIMAGE');result[name]=original[name]
    need(result==original,'INVERSE_EXACT_193_RECONSTRUCTION')
    return result


def outputs():
    received,files=source_inputs();validate_closure(files)
    b193=read(BASE193/'build_fixed193.py',PINS['builder193']);b194=read(BASE194/'assemble_control194.py',PINS['builder194'])
    adapter=read(BASE193/'publication193/publish_next_worker.py',PINS['adapter193'])
    engine=read(BASE193/'publication193/reuse/publish_worker169.py',PINS['engine169']);api=read(API,PINS['api'])
    oldzip,oldraw,oldidentity,original=original_definition('193')
    zip194,raw194,identity194,source194=original_definition('194')
    oldmeta,meta194=parsed(oldraw),parsed(raw194)
    # Prove the selected original package() ABI, not a renamed compose() or receipt.
    need(package(original,oldmeta['generated_at'],b193)==oldzip,'ORIGINAL193_ZIP_RECONSTRUCTION')
    blob=package(files,STAMP,b193);need(blob==package(dict(reversed(list(files.items()))),STAMP,b193),'DETERMINISTIC_ORDER')
    meta=manifest_candidate(oldmeta,meta194,files,blob);raw=encoded(meta);semantic=canonical(meta)
    need(len(raw)<=256*1024 and sha(blob)==meta['package_hash'] and semantic==canonical(parsed(raw)),'MANIFEST_RECALCULATION')
    changes=parsed(received['COMPOSITION_RECEIPT.json'])['changed_members'];recovered=source_inverse(files,original,changes)
    need(package(recovered,oldmeta['generated_at'],b193)==oldzip,'SOURCE_INVERSE_RECOVERS_ORIGINAL_ZIP')
    occupancy=read(MISSION/OCCUPANCY_NAME,OCCUPANCY_SHA);observation=parsed(occupancy);observed=parsed(observation['stdout'])
    need(observation['rc']==0 and observed['reservation_created'] is False and observed['not_publication_qualification'] is True,'OCCUPANCY_OBSERVATION_ONLY')
    packages_node=next(n.value for n in ast.parse(engine).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='PACKAGES' for t in n.targets))
    need(ast.unparse(packages_node)=="Path('/opt/quant-fabric/11_packages')",'ORIGINAL169_PACKAGES_ABI')
    identity={'schema':'future305_offline_release_definition_v1','scope':SCOPE,'worker_version':VERSION,
        'package_name':PACKAGE,'manifest_name':META,'package_sha256':sha(blob),'package_bytes':len(blob),
        'manifest_sha256':sha(raw),'manifest_bytes':len(raw),'manifest_identity_hash':sha(semantic),
        'source_hash':meta['source_hash'],'members':305,'private_index_sha256':sha(files['resource191/TYPED_IMPLEMENTATION_PINS.json']),
        'private_index_members':len(parsed(files['resource191/TYPED_IMPLEMENTATION_PINS.json'])['members']),
        'loaded_checker_sha256':sha(files['resource191/runtime/qf_typed_migration_r2/loaded.py']),
        'composed_source_delivery_sha256':INPUT_SHA,'original193_definition_identity_sha256':PINS['identity193'],
        'source_only':True,'publication':False,'execution_eligible':False,'independent_acceptance':False,'native_acceptance':False,
        'version_reserved':False,'signature':None}
    definition={'schema':'offline_future_release_build_definition_r1','fixed_build_seed_utc':STAMP,'version':VERSION,
        'toolchain':TOOLCHAIN,'original_package_function_source_sha256':sha(b193),'input_manifest_sha256':INPUT_SHA,
        'source_inventory_sha256':sha(received['candidate/SOURCE_INVENTORY.json']),'artifact_identity':identity,
        'manifest_fields_inherited_by_value_only':list(INHERIT),
        'old_manifest_fields_not_carried':sorted(set(oldmeta)-set(meta)),
        'occupancy':{'path':OCCUPANCY_NAME,'sha256':OCCUPANCY_SHA,'snapshot_utc':observed['utc'],
            'meaning':'HISTORICAL_MAIN_READ_ONLY_OBSERVATION_NOT_RESERVATION_OR_CURRENT_PUBLISH_PERMISSION'},
        'native_authority_or_resource_acceptance':False}
    inverse={'schema':'offline_exact193_definition_reconstruction_r1','original193_identity_sha256':PINS['identity193'],
        'original193_zip_sha256':sha(oldzip),'original193_manifest_sha256':sha(oldraw),'original193_semantic_sha256':sha(canonical(oldmeta)),
        'unchanged_sources':sum(files.get(n)==v for n,v in original.items()),
        'restore_from_exact_retained193_zip':[r['path'] for r in changes if r['old_sha256'] is not None],
        'remove_only_candidate_added_sources':[r['path'] for r in changes if r['old_sha256'] is None],
        'source_inverse_rebuilds_original_zip':True,'live_rollback_or_state_clearance':False}
    out={'candidate/'+PACKAGE:blob,'candidate/'+META:raw,'candidate/SEMANTIC_MANIFEST.json':semantic,
        'candidate/RELEASE_IDENTITY.json':encoded(identity),'BUILD_DEFINITION.json':encoded(definition),
        'SOURCE_INVERSE.json':encoded(inverse),'original193/'+parsed(oldidentity)['package_name']:oldzip,
        'original193/'+parsed(oldidentity)['manifest_name']:oldraw,'original193/SEMANTIC_MANIFEST.json':canonical(oldmeta),
        'original193/RELEASE_IDENTITY.json':oldidentity,'inputs/OCCUPANCY_SNAPSHOT.json':occupancy,
        'inputs/build_fixed193.py':b193,'inputs/assemble_control194.py':b194,
        'inputs/publish_next_worker193.py':adapter,'inputs/publish_worker169.py':engine,
        'inputs/ORIGINAL194_RELEASE_IDENTITY.json':identity194,
        'inputs/ORIGINAL194_MANIFEST.json':raw194}
    # Keep only the exact router body as local source evidence, not an API app.
    fn=next(n for n in ast.parse(api).body if isinstance(n,ast.FunctionDef) and n.name=='package_download')
    out['inputs/PACKAGE_DOWNLOAD_ORIGINAL_AST_SLICE.py']=b''.join(api.splitlines(True)[fn.lineno-1:fn.end_lineno])
    out['inputs/PACKAGE_DOWNLOAD_ORIGINAL_AST_SLICE.json']=encoded({'source_path':str(API),'whole_sha256':PINS['api'],
        'first_line':fn.lineno,'last_line':fn.end_lineno,'body_sha256':sha(out['inputs/PACKAGE_DOWNLOAD_ORIGINAL_AST_SLICE.py']),
        'source_checkout_not_live_API':True})
    return out


def materialize(out,write=False,root=HERE):
    root=Path(root).absolute();need(root==HERE or root.is_relative_to(HERE/'fixtures'),'FIXED_OFFLINE_WRITE_LAYOUT')
    # Check all existing bytes before creating any missing sibling output.
    for name,raw in out.items():
        path=root/safe(name)
        for parent in (path.parent,*path.parent.parents):
            need(not parent.is_symlink(),'OUTPUT_DIRECTORY_ALIAS')
            if parent.exists():need(parent.is_dir(),'OUTPUT_PARENT_NOT_DIRECTORY')
        if os.path.lexists(path):need(read(path)==raw,'CREATE_ONLY_EXISTING_DRIFT:'+name)
        elif not write:need(False,'MISSING_FIXED_OUTPUT:'+name)
    if write:
        for name,raw in out.items():
            path=root/name
            if not os.path.lexists(path):
                path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
                need(path.parent.resolve(strict=True)==path.parent,'OUTPUT_ALIAS')
                fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
                with os.fdopen(fd,'wb') as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())


def audit(event,args):
    if event.startswith(('socket.','subprocess.','ctypes.')) or event in ('sqlite3.connect','os.system','os.exec','os.posix_spawn','os.fork'):
        raise RuntimeError('OFFLINE_DEFINITION_ONLY:'+event)
    if event=='open':
        path,mode,flags=args
        if isinstance(path,int):return
        if (isinstance(mode,str) and any(c in mode for c in 'wax+')) or (isinstance(flags,int) and flags&(os.O_CREAT|os.O_WRONLY|os.O_RDWR|os.O_TRUNC|os.O_APPEND)):
            need(Path(path).absolute().is_relative_to(HERE),'ONLY_RELEASE_DEFINITION_WRITES')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--materialize',action='store_true');args=parser.parse_args()
    sys.dont_write_bytecode=True;sys.addaudithook(audit)
    out=outputs();materialize(out,args.materialize)
    print(json.dumps({'status':'OFFLINE_RELEASE_DEFINITION_VERIFIED','identity':parsed(out['candidate/RELEASE_IDENTITY.json']),
                      'publication_or_adoption':False}))
