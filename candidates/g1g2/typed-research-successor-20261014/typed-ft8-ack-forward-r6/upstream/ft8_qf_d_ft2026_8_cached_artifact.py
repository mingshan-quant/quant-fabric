"""Bounded existing-cache-only consumer of the exact original artifact body.

Private Path/hash/Zip/import aliases constrain original cache validation. No
module/global patch, materialization/download, writer authority or zero ledger.
"""
from copy import deepcopy
from datetime import datetime,timezone
from io import BytesIO
from pathlib import Path
from types import FunctionType,CodeType,SimpleNamespace
from urllib.parse import urlparse
from zipfile import ZipFile
import ast,builtins,hashlib,importlib.util,json,math,ntpath,os,re,time,types,uuid
import qf_d_ft2026_8_parent_preparation as prep
from qf_d_storage import consumer as c
from qf_d_storage.checkpoint import plain
from qf_d_owned_file_producer import source_pin
from qf_research_d_io import ResearchDIO,input_identity,TASK_TYPES

MODE='original_ft2026_8_existing_artifact_reader_v1'
MAX_ZIP=32*1024*1024
MAX_FILE=8*1024*1024
MAX_OBSERVED=64*1024*1024
METHOD_PINS={'_research_artifact_url_allowed': 'b011d4a9d04cd6c4fcd47c7438d76eaa9ffb646b973d867852f37bf086fc269c', '_research_artifact_sha256': '9dabbff08b213db2ad7f4bcab2024dfbe34336b523fd469b6c589bc95089433b', '_research_artifact_canonical_json': 'afc310e5a67f25c2b5e244d1569c4be28112477b18e6b2fbf89e7d8e1dd178e9', '_research_artifact_member_name': '4b90d35f1e4faeafa03e38a8512b1a3a6b1ed6f049ac90bc7d8a39559035e96f', '_research_artifact_path_budget': '41997c07de68caafe9da4cc03574198d9fb62d14f5393be9efc8312deba578f7', '_research_artifact_local_path': 'c0ae336e3c236f9004041a7f9e634a761576b2ae302663145a84e67d1e0e55d5', '_research_artifact_compact_workspace': 'c6bf545941f7bfb7458b59234e5d74170b98920c40cda301cd7dc799bb8325c5', '_research_artifact_identity_from_params': '948f838c6a3bc25a49fd8a968cb8b1e73610fe2593a7f48b5737cef9532e4cd6', '_research_artifact_load_rows': 'faa377e41d74fc189afb858a07a79ea7ca09e95605a3a816fb418ae560d4a570', '_research_artifact_prepared_result': '0bc2bedbeb639bb37ca2f2f5d44c47f949b15451f05c0fad0fa5fd4b80cece6e', '_prepare_research_input_artifact': '724debb5f6ce88704e221ead3a8e9c1e3ad508d91c7a4e4f346329c2c2d3d2e0', '_timerange_bounds_ms': '5e687a823c538f544b99d8c2714078f85247a3cb41c72d16af303e581040b8ef'}
TRANSPORT_SHA='b774e3fdad1bc64b0d3919ad079a28e49563d595a2841923ef3498253db5b00b'


def need(ok,why):c.require(ok,'D_FT_cached_artifact:'+why)


def transport_source():
    spec=importlib.util.find_spec('qf_research_artifact_transport')
    need(spec is not None and type(spec.origin) is str,'actual_transport_import_source_required')
    path=Path(spec.origin);raw=prep.bounded_bytes(path,128*1024)
    need(hashlib.sha256(raw).hexdigest()==TRANSPORT_SHA,'transport_source_CHANGED')
    module=types.ModuleType('_qf_private_cache_transport');module.__file__=str(path)
    exec(compile(raw,str(path),'exec'),module.__dict__)
    return module,path


def actual_functions(worker):
    functions={name:getattr(worker,name) for name in METHOD_PINS}
    actual={name:getattr(value,'__func__',value) for name,value in functions.items()}
    need(all(isinstance(v,FunctionType) and not v.__closure__ for v in actual.values()),'original_loaded_methods_required')
    paths={Path(v.__code__.co_filename) for v in actual.values()};need(len(paths)==1,'original_method_source_identity')
    path=paths.pop();raw=prep.bounded_bytes(path,1024*1024);tree=ast.parse(raw)
    klass=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='LocalWorker')
    nodes={n.name:n for n in klass.body if isinstance(n,ast.FunctionDef) and n.name in METHOD_PINS}
    need(set(nodes)==set(METHOD_PINS) and all(hashlib.sha256(ast.dump(nodes[k],include_attributes=False).encode()).hexdigest()==v
        for k,v in METHOD_PINS.items()),'original_cached_body_CHANGED')
    code=prep._class_code(compile(raw,str(path),'exec'));codes={v.co_name:v for v in code.co_consts if isinstance(v,CodeType)}
    need(all(prep.ft.code_identity(actual[k].__code__)==prep.ft.code_identity(codes[k]) for k in actual),'loaded_cached_body_CHANGED')
    return actual,nodes,{str(path):hashlib.sha256(raw).hexdigest()}


def existing_artifact(worker,io,task_id,params):
    need(isinstance(io,ResearchDIO) and io.worker is worker and io._task is not None and
        io._task['task_type'] in TASK_TYPES and len(io.scope['persistent_roots'])==11 and io._task['task_id']==task_id and
        params==io._task['params'] and io.active is not None and io.active['task_id']==task_id and
        io.active['decision']['admission_allowed'] is True,'actual_original_admitted_task_required')
    need(type(params.get('research_input_artifact')) is dict,'actual_original_artifact_spec_required')
    saved=deepcopy(io._task)
    need(Path(io.active_path('artifact'))==Path(io.paths(task_id,input_identity(saved))['artifact']),
        'actual_original_artifact_slot_REQUIRED')
    functions,nodes,pins=actual_functions(worker);module,transport_path=transport_source()
    pins[str(transport_path)]=TRANSPORT_SHA
    for module_path in (__file__,prep.__file__,prep.ft.__file__):pins[str(Path(module_path))]=source_pin(module_path)
    observed={};observed_bytes=0;denied=[];started=datetime.now(timezone.utc);tick=time.monotonic()
    class ReadPath(type(Path())):
        def read_bytes(self):
            nonlocal observed_bytes
            limit=MAX_ZIP if self.name=='transport.zip' else MAX_FILE
            raw=prep.bounded_bytes(Path(str(self)),limit);observed_bytes+=len(raw)
            need(observed_bytes<=MAX_OBSERVED,'aggregate_cached_read_bound')
            observed[str(self)]=hashlib.sha256(raw).hexdigest();return raw
        def read_text(self,encoding='utf-8',errors=None):return self.read_bytes().decode(encoding,errors or 'strict')
        def open(self,mode='r',*args,**kwargs):
            if mode!='rb':return self.refuse('open:'+str(mode))
            return BytesIO(self.read_bytes())
        def refuse(self,what):
            if not denied:denied.append(what)
            raise ValueError('D_FT_cached_artifact:readonly_effect_denied')
        def mkdir(self,*a,**k):return self.refuse('mkdir')
        def write_bytes(self,*a,**k):return self.refuse('write_bytes')
        def write_text(self,*a,**k):return self.refuse('write_text')
        def unlink(self,*a,**k):return self.refuse('unlink')
        def rename(self,*a,**k):return self.refuse('rename')
        def replace(self,*a,**k):return self.refuse('replace')
        def rmdir(self,*a,**k):return self.refuse('rmdir')
    def bounded_hash(value):return hashlib.sha256(ReadPath(value).read_bytes()).hexdigest()
    def readonly_zip(value,mode):
        need(mode=='r','readonly_original_ZIP_required');raw=ReadPath(value).read_bytes()
        result=ZipFile(BytesIO(raw),'r');need(len(result.infolist())<=256 and all(0<=v.file_size<=MAX_FILE for v in result.infolist()),
            'bounded_original_ZIP_members_required');return result
    def no_download(*a,**k):
        if not denied:denied.append('download')
        raise ValueError('D_FT_cached_artifact:download_UNSUPPORTED')
    import_alias=SimpleNamespace(ArtifactDownloadError=module.ArtifactDownloadError,download_atomic=no_download)
    def private_import(name,*a,**k):
        return import_alias if name=='qf_research_artifact_transport' else builtins.__import__(name,*a,**k)
    Proxy=type('_OriginalCachedWorker',(),{})
    for name,original in functions.items():
        env=dict(original.__globals__);env.update(Path=ReadPath,file_hash=bounded_hash,zipfile=SimpleNamespace(ZipFile=readonly_zip))
        env['__builtins__']={**vars(builtins),'__import__':private_import}
        scoped=FunctionType(original.__code__,env,name,original.__defaults__);scoped.__kwdefaults__=original.__kwdefaults__
        decorators={n.id for n in nodes[name].decorator_list if isinstance(n,ast.Name)}
        setattr(Proxy,name,staticmethod(scoped) if 'staticmethod' in decorators else classmethod(scoped) if 'classmethod' in decorators else scoped)
    proxy=Proxy();proxy.node_id=worker.node_id;proxy.api_url=worker.api_url;proxy.work_dir=ReadPath(worker.work_dir)
    proxy._research_d_io=SimpleNamespace(active=io.active,active_path=lambda name:ReadPath(io.active_path(name)))
    # Precompute the same original immutable workspace before running the full
    # original cache branch; absent caches stop before original stage mkdir.
    spec=params['research_input_artifact'];identity=proxy._research_artifact_identity_from_params(params)
    workspace={'schema_version':'research_input_artifact_materialization_v2','task_id':str(task_id),'consumer_node':worker.node_id,
        'artifact_id':str(spec.get('artifact_id') or ''),'artifact_version':str(spec.get('artifact_version') or ''),
        'bundle_sha256':str(spec.get('bundle_sha256') or '').lower(),'manifest_sha256':str(spec.get('manifest_sha256') or '').lower(),
        'research_identity_sha256':hashlib.sha256(proxy._research_artifact_canonical_json(identity)).hexdigest()}
    root,final,stage=proxy._research_artifact_compact_workspace(workspace);plain(Path(str(final)))
    need(final.is_dir(),'existing_original_artifact_cache_required')
    with io._guard() as boundary:
        prepared=proxy._prepare_research_input_artifact(task_id,deepcopy(params))
        need(not denied and prepared.get('ok') is True and prepared.get('cache_hit') is True and
            prepared.get('verification')=='revalidated_materialized_artifact','original_cache_validation_FAILED_or_effect_denied')
        need(Path(prepared['root'])==Path(str(final)) and Path(prepared['data_root'])==Path(str(final/'data')) and
            Path(io.active_path('artifact')) in Path(prepared['root']).parents,'actual_original_artifact_root_REQUIRED')
    # All original outer custody, stable data and source reads precede pure
    # actual lease/day/wall/monotonic validation. No observation is redated.
    for path,sha in observed.items():
        limit=MAX_ZIP if Path(path).name=='transport.zip' else MAX_FILE
        need(hashlib.sha256(prep.bounded_bytes(path,limit)).hexdigest()==sha,'terminal_cached_input_CHANGED')
    need(all(source_pin(path,1024*1024)==sha for path,sha in pins.items()),'terminal_cache_source_CHANGED')
    now=datetime.now(timezone.utc)
    need(started<=now<c.instant(boundary['lease_expires_at']) and prep.day.day(now)==prep.day.day(started) and
        0<=time.monotonic()-tick<=10,'terminal_cache_clock_or_original_lease_CHANGED')
    return {'schema':MODE,'prepared':prepared,'task_input_sha256':input_identity(saved),'source_pins':pins,
        'ready_input_source_pins':observed,'observed_bytes':observed_bytes,'new_files':0,'download_allowed':False,
        'recomputed_boundary':False,'external_pending_complete':False,'execution_eligible':False}
