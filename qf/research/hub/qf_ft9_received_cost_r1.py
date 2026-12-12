"""Original evidence-index custody plus explicit FT9 native/cashflow replay.

No application, engine, DB, network, signer or writer is imported. Canonical
rows are supplied by the original controller transaction, never by the Worker.
The original v1 consumer and its public arithmetic namespace are unchanged.
"""
import builtins
from datetime import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import types

TYPE='freqtrade_typed_ft9_source_capsule_v2'
DOCUMENT='typed_FT9_received_result_v1'
MAX_CAPSULE=6*1024*1024
MAX_DOCUMENT=256*1024
MAX_RECOMPUTED=16*1024*1024
MAX_ROWS=1000
MAX_REPLAYS=4
PINS = {'qf_research_cashflow': 'bd4d0960a2b93b692e20adf639c263fc1b561ad25475e51530a2e9a9a124ba5b', 'qf_native_cashflow_v2': 'bbcbf592c293724ced013d6cbce243e949ec30c61d61959e24da6939eabe4603', 'qf_native_execution_contract': 'bb584ea7505a29cb6429768f7f41c285b841c94c9f97cc49beeee5d16cbd558b', 'qf_ft9_memory_export_r1': '4aa405b41b0970542ed6208b9d33d469887102816b15672cdb64ac606e4fa741', 'qf_ft9_capsule_forward_r2': '906633aabf57594692ad9ef462c8a91831afb48139408312d0e912bf7723e72a', 'qf_ft9_exact_r4_adapter_r2': '2c4f890f6eaeeb63daaea033609d02e0975d4fdfaff355bc374fe078b2c89e8e', 'qf_owned_leaf_economics_v2': '48273d30e9e409be1405d0486983a3930f8f3541a243144971ba2b19e338e15d'}


def need(ok,code):
    if not ok:raise ValueError('ft9_received_r1:'+code)


def sha(raw):return hashlib.sha256(raw).hexdigest()
def encoded(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def digest(value):return sha(encoded(value))


def plain_read(path,limit):
    """Bound bytes and object identity on one FD; refuse aliases/reparse paths."""
    path=Path(path)
    need(path.is_absolute(),'ABSOLUTE_SOURCE')
    shape=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_nlink)
    for item in (path,*path.parents):
        info=item.lstat()
        need(not stat.S_ISLNK(info.st_mode) and not getattr(info,'st_file_attributes',0)&0x400,'PLAIN_PATH')
    before=path.lstat()
    need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and 0<before.st_size<=limit,'FILE_BOUND')
    fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
    with os.fdopen(fd,'rb') as stream:
        need(shape(os.fstat(stream.fileno()))==shape(before),'FILE_OPEN_CHANGED')
        raw=stream.read(limit+1)
        need(shape(os.fstat(stream.fileno()))==shape(before),'FILE_READ_CHANGED')
    need(len(raw)==before.st_size and shape(path.lstat())==shape(before),'FILE_FINAL_CHANGED')
    return raw


def cost():
    """Private original graph; no public sys.modules substitution/bytecode writes."""
    root=Path(__file__).absolute().parent;modules={}
    standard={'ast','copy','hashlib','io','json','math','pathlib','re','stat','zipfile','decimal','datetime','_strptime'}
    def get(name):
        if name in modules:return modules[name]
        need(name in PINS,'COST_IMPORT')
        filename=name+'.py' if name=='qf_owned_leaf_economics_v2' else 'ft9_original_'+name+'.py'
        raw=plain_read(root/filename,256*1024)
        need(sha(raw)==PINS[name],'COST_SOURCE')
        module=types.ModuleType('_original_received_'+name)
        module.__file__=str(root/filename)
        modules[name]=module
        def importer(target,globals=None,locals=None,fromlist=(),level=0):
            need(level==0,'COST_RELATIVE_IMPORT')
            if target in PINS:return get(target)
            need(target.split('.')[0] in standard or (name=='qf_owned_leaf_economics_v2' and target=='os'),'COST_IMPORT')
            return builtins.__import__(target,globals,locals,fromlist,level)
        module.__dict__['__builtins__']=dict(vars(builtins),__import__=importer)
        exec(compile(raw,module.__file__,'exec',dont_inherit=True),module.__dict__)
        return module
    return get('qf_ft9_capsule_forward_r2'),get('qf_research_cashflow')


def seconds(text):
    need(type(text) is str,'CANONICAL_TIME')
    value=datetime.fromisoformat(text.replace('Z','+00:00'))
    need(value.tzinfo is not None,'CANONICAL_TIME')
    return value.timestamp()


def process(value):
    fields={'schema','returncode','elapsed_seconds','timeout','stdout_bytes','stdout_sha256','stderr_bytes','stderr_sha256',
            'raw_stderr_exported','input_fully_sent','pipe_threads_closed','tree_exit_confirmed','job_close_confirmed',
            'request_sha256','automatic_retry','refund','terminal_marker_committed'}
    need(type(value) is dict and set(value)==fields and value.get('schema') in
         ('typed_FT9_memory_kernel_process_r7','typed_FT9_verifier_process_r4') and
         value.get('raw_stderr_exported') is False and value.get('automatic_retry') is False and value.get('refund') is False and
         type(value.get('elapsed_seconds')) in (int,float) and math.isfinite(value['elapsed_seconds']) and 0<=value['elapsed_seconds']<=1800 and
         all(type(value.get(k)) is int and 0<=value[k]<=16*1024*1024 for k in ('stdout_bytes','stderr_bytes')) and
         all(type(value.get(k)) is str and re.fullmatch('[0-9a-f]{64}',value[k]) for k in ('stdout_sha256','stderr_sha256','request_sha256')),
         'PROCESS_RECEIPT_FIELDS')
    need(type(value) is dict and type(value.get('returncode')) is int and value['returncode']==0 and
         value.get('timeout') is False and value.get('input_fully_sent') is True and
         value.get('pipe_threads_closed') is True and value.get('tree_exit_confirmed') is True and
         value.get('job_close_confirmed') is True and value.get('terminal_marker_committed') is True,
         'OWNED_PROCESS_TERMINAL')


def project_worker_summary(raw,params,context,window,paired):
    """Project ALREADY owned-verifier output, not a third parent cost run.

    Source-qualified parent.run owns provenance of paired; this pure helper
    cannot authenticate a Worker or mint its own original verifier receipt.
    Hub calls it only with its freshly recomputed paired report below.
    """
    capsule,legacy=cost();source,parts=capsule.read_capsule(raw)
    capsule.context(context);capsule.execution_window(window)
    need(source['context']==context and source['execution_window_seconds']==window and
         context['params_sha256']==capsule.params_digest(params),'PAIRED_CONTEXT')
    need(type(paired) is dict and paired.get('capsule_sha256')==sha(raw) and paired.get('context')==context and
         (paired.get('schema')=='typed_FT9_paired_native_candidate_v2' and 'typed_R4_execution' not in params or
          paired.get('schema')=='typed_FT9_paired_native_candidate_exact_R4_v1' and 'typed_R4_execution' in params and
          paired.get('exact_R4_projection')==capsule.exact_r4.cost_projection_record(params)) and
         all(paired.get(k) is False for k in ('archive_or_audit_authentication','loaded_runtime_proven','resource_qualification','execution_eligible','economic_admission')),
         'PAIRED_REPORT')
    report=paired['report'];checks=report.get('checks') or {}
    need(len(checks)==8 and checks.get('result_binding',{}).get('quality')=='NOT_SUPPLIED' and
         all(v.get('quality')=='MATCH' for k,v in checks.items() if k!='result_binding'),'NATIVE_VERIFIER_CANDIDATE')
    native=legacy.load_export_bytes(parts['stats.json'])['strategy'][params['strategy_class']]
    cash=report['cashflow']
    need(cash.get('status')=='VALID' and cash.get('valid') is True and cash.get('complete') is True and
         cash.get('canonical_sha256')==digest({k:v for k,v in cash.items() if k!='canonical_sha256'}),'CASHFLOW_COMPLETE')
    value={'native_profit_fields':legacy.native_profit_fields_for_json(native),
           'total_trades':native['total_trades'],'profit_total_abs':float(native['profit_total_abs']),
           'profit_total_pct':float(native['profit_total_pct']) if native.get('profit_total_pct') is not None else float(native['profit_total'])*100,
           'strategy':params['strategy_class'],'pairs':native['pairlist'],
           'timeframe':native['timeframe'],'timerange':native['timerange'],
           'trade_cashflow_evidence':cash}
    need(len(encoded(value))<=MAX_RECOMPUTED,'FINITE_RECOMPUTED_RESULT')
    return value,source


def summary(raw,params,context,window):
    """Hub independently reruns original cashflow arithmetic and all8 checks."""
    capsule,_=cost();paired=capsule.recompute_paired(raw,params,context,window)
    value,source=project_worker_summary(raw,params,context,window,paired)
    bound=capsule.recompute_paired(raw,params,context,window,summary=value)
    need(len(bound['report']['checks'])==8 and all(v.get('quality')=='MATCH' for v in bound['report']['checks'].values()),'NATIVE_RECOMPUTE')
    return value,paired,bound,source


def authenticate(row,claim,params):
    need(type(row) is dict and row.get('node_id')=='local-01' and row.get('task_id')==claim.get('task_id'),'RECEIPT_TASK_NODE')
    need(claim.get('target_node')=='local-01' and type(claim.get('claim_id')) is str and
         type(claim.get('worker_generation')) is str,'CANONICAL_CLAIM')
    att=row.get('producer_attestation') or {};line=att.get('lineage') or {};runtime=att.get('runtime_identity') or {}
    need(att.get('attestation_status')=='VERIFIED' and att.get('runtime_identity_match') is True and
         att.get('authenticated_scope')=='node_bound' and not att.get('conflicts') and att.get('node_id')=='local-01',
         'AUTHENTICATED_RECEIPT')
    need(line.get('task_id')==claim['task_id'] and line.get('claim_id')==claim['claim_id'] and
         line.get('evidence_id')==row.get('evidence_id') and type(row.get('evidence_id')) is str,'RECEIPT_LINEAGE')
    binding=att.get('artifact_binding') or {}
    need(binding.get('bound') is True and binding.get('hub_computed') is True and
         binding.get('artifact_id')==row.get('stored_as') and binding.get('artifact_sha256')==row.get('content_sha256'),
         'HUB_COMPUTED_BYTES')
    if 'typed_R4_execution' in params:
        capsule,_=cost();control=capsule.exact_r4.validate(params)
        binding=capsule.exact_r4.actor_transport(control['actor_transport_binding'])
        expected=dict(version=binding['worker_version'],package_hash=binding['package_hash'],source_hash=binding['source_hash'],manifest_identity_hash=binding['manifest_identity_hash'])
    else:expected=params['require_cashflow_worker_identity']
    need(str(runtime.get('worker_version','')).lstrip('Vv')==expected['version'] and
         all(runtime.get(k)==expected[k] for k in ('package_hash','source_hash','manifest_identity_hash')) and
         runtime.get('runtime_instance_id')==claim['worker_generation'] and
         ('worker_generation' not in runtime or runtime['worker_generation']==claim['worker_generation']),'RECEIPT_RUNTIME')
    seq=row.get('kernel_commit_seq');start=claim.get('_v8_commit_seq')
    need(type(seq) is int and type(start) is int and 0<start<seq,'CANONICAL_RECEIPT_ORDER')


def read_received(root,row,limit):
    name=row.get('stored_as')
    need(type(name) is str and name not in ('.','..') and re.fullmatch('[A-Za-z0-9_.:-]{1,240}',name),'INBOX_BASENAME')
    raw=plain_read(Path(root).absolute()/'03_evidence/inbox'/name,limit)
    need(type(row.get('size_bytes')) is int and len(raw)==row['size_bytes'] and sha(raw)==row.get('content_sha256'),'RECEIVED_BYTES')
    return raw


def capsule_params_equal(left,right):
    return digest(left)==digest(right)


def development(params):
    need(type(params) is dict and params.get('freqtrade_version')=='2026.9' and
         params.get('D_ft_child_export') in ('typed-FT9-finite-backtesting-memory-r5','typed-FT9-native-CLI-parent-capture-r19-v1') and
         params.get('runtime_profile')=='freqtrade-2026.9-staged-v1' and params.get('candidate_stage') in ('development','discovery','developmental') and not params.get('forward_timerange') and
         params.get('evidence_authority_class','DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS')=='DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS' and
         params.get('research_only') is True and params.get('live_forbidden') is True and
         params.get('dry_run_forbidden') is True and not params.get('oos_timerange') and
         params.get('auto_download_missing_data') is False and params.get('require_trade_cashflows') is True,
         'DEVELOPMENT_ONLY')
    if 'typed_R4_execution' in params:
        capsule,_=cost();capsule.exact_r4.validate(params) # Original economic-v1 parent retained, explicit v2 projection only.
    else:need(params.get('require_native_execution_contract_v1') is not True,'NO_V1_RELABELLING')


def recompute_received(ev,result_index,evidence_indexes,params,claim,root):
    """Canonical original transaction supplies indexes and claim, not payload."""
    development(params);authenticate(result_index,claim,params)
    need(result_index.get('evidence_type')=='freqtrade_min_backtest','RESULT_RECEIPT_TYPE')
    need(type(claim.get('params')) is dict and capsule_params_equal(claim['params'],params),'CANONICAL_CLAIM_PARAMS')
    need(ev.get('schema')==DOCUMENT and ev.get('task_id')==claim['task_id'] and ev.get('node_id')=='local-01' and
         ev.get('status_ok') is True and ev.get('result_status')=='success' and ev.get('engine_started') is True and
         ev.get('formal_acceptance') is False and ev.get('economic_admission') is False and
         ev.get('external_fetch_allowed') is False and ev.get('timerange')==params['timerange'],'RESULT_DOCUMENT')
    need(type(evidence_indexes) is list and len(evidence_indexes)<=MAX_ROWS,'INDEX_CUT_BOUND')
    parent=ev.get('D_FT9_kernel') or {}
    owned_resource_join=None
    owned_final_result_join=None
    revision=params.get('source_revision')
    if type(revision) is dict and revision.get('schema')=='r19_owned_worker_leaf_execution_contract_v2':
        from qf_owned_leaf_received_v2 import process as owned_process, accepted_result
        owned_resource_join=owned_process(parent,claim,params,result_index,root)
        owned_final_result_join=accepted_result(parent,claim,params,result_index,root)
    else:
        need(parent.get('parent_execution_contract')!='owned-worker-job-fixed-leaf-v2','EXPLICIT_OWNED_LEAF_PARAMETERS_REQUIRED')
        process(parent.get('process'));process(parent.get('verifier_process'))
    expected=parent.get('source_context');capsule,_=cost();capsule.context(expected)
    need(expected['task_id']==claim['task_id'] and expected['claim_id']==claim['claim_id'] and
         expected['worker_generation']==claim['worker_generation'] and expected['params_sha256']==capsule.params_digest(params),
         'CANONICAL_CONTEXT')
    # These three hashes bind authenticated parent observations; they are NOT
    # a Hub-issued grant, READY or resource proof and cannot authorize a run.
    pointer=parent.get('received_capsule') or {}
    need(set(pointer)=={'sha256','bytes'} and type(pointer['bytes']) is int and 0<pointer['bytes']<=MAX_CAPSULE and
         type(pointer['sha256']) is str and re.fullmatch('[0-9a-f]{64}',pointer['sha256']),'CAPSULE_POINTER')
    window=parent.get('capture_identity',{}).get('execution_window_seconds');capsule.execution_window(window)
    need(window[0]>=math.floor(seconds(claim.get('claimed_at')))-2 and
         window[1]-window[0]<=params['timeout_seconds']+60,'CLAIM_EXECUTION_WINDOW')
    sources=[]
    for row in evidence_indexes:
        if row.get('task_id')!=claim['task_id'] or row.get('evidence_type')!=TYPE:continue
        if (row.get('producer_attestation') or {}).get('lineage',{}).get('claim_id')!=claim['claim_id']:continue
        if type(row.get('kernel_commit_seq')) is not int:need(False,'CANONICAL_RECEIPT_ORDER')
        if row['kernel_commit_seq']>=result_index['kernel_commit_seq']:continue
        authenticate(row,claim,params)
        need(row.get('content_sha256')==pointer['sha256'] and row.get('size_bytes')==pointer['bytes'],'CONFLICTING_CLAIM_CAPSULE')
        need(window[1]<=math.ceil(seconds(row.get('timestamp')))+2,'EXECUTION_AFTER_RECEIPT')
        sources.append(row);need(len(sources)<=MAX_REPLAYS,'REPLAY_BOUND')
    need(bool(sources),'SOURCE_RECEIPT_MISSING')
    actual_document=read_received(root,result_index,MAX_DOCUMENT)
    decoded=capsule.decode(actual_document,MAX_DOCUMENT)
    need(decoded==ev,'RESULT_OBJECT_BYTES')
    refs=[];calculated=None;first_raw=None
    for row in sources:
        raw=read_received(root,row,MAX_CAPSULE)
        if first_raw is not None:
            need(raw==first_raw,'REPLAY_CONFLICT')
        else:
            value,paired,bound,source=summary(raw,params,expected,window)
            need({k:v for k,v in value.items() if k!='trade_cashflow_evidence'}==ev.get('structured_backtest_result') and
                 digest(value['trade_cashflow_evidence'])==parent.get('cashflow_sha256') and
                 digest(paired)==parent.get('candidate_sha256'),'PRODUCER_RECOMPUTE_MISMATCH')
            need(source['runtime_identity']==parent.get('capture_identity',{}).get('runtime_identity'),'CAPTURE_RUNTIME')
            need(source['files']['stats.json']['sha256']==parent['capture_identity'].get('stats_sha256') and
                 source['files']['export_metadata.json']['sha256']==parent['capture_identity'].get('metadata_sha256'),'CAPTURE_BYTES')
            calculated=value;first_raw=raw
        refs.append({k:row[k] for k in ('evidence_id','kernel_commit_seq','stored_as','content_sha256','size_bytes')})
    return {'structured':calculated,'report':{k:v for k,v in bound['report'].items() if k!='cashflow'},'cashflow_sha256':digest(calculated['trade_cashflow_evidence']),'sources':refs,'hub_recomputed':True,
            'claim_id':claim['claim_id'],'worker_generation':claim['worker_generation'],
            'context_authority':'AUTHENTICATED_PARENT_OBSERVATION_NOT_RESOURCE_GRANT',
            'formal_acceptance':False,'economic_promotion':False,'execution_eligible':False,
            **({'owned_leaf_resource_join':owned_resource_join,'owned_leaf_final_result_join':owned_final_result_join} if owned_resource_join is not None else {})}
