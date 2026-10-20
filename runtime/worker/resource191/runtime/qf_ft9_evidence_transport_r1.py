"""Bounded FT9 branch of the ORIGINAL evidence outbox and upload endpoint.

Only a source-qualified, already STARTED parent window may write or replay.
No native rerun, claim acquisition, cleanup/refund or alternate evidence service.
All ACKs are observations; the Hub consumer independently reads canonical rows.
"""
from copy import deepcopy
from pathlib import Path
import re
from urllib.request import Request
import qf_ft9_received_cost_r1 as received

KIND='typed_ft9_evidence_v1'
MAX_META=8192
MAX_ACK=16384
TIMEOUT=30
FAILURE_CODES=frozenset(('ABSOLUTE_SOURCE', 'ACK_BYTE_BOUND', 'ACK_RECEIPT_BOUND', 'ACK_RECEIPT_CONFLICT', 'ACTUAL_CLAIM_CHANGED', 'ACTUAL_LEASE_TOKEN', 'AUTHENTICATED_RECEIPT', 'CANONICAL_CLAIM', 'CANONICAL_CLAIM_PARAMS', 'CANONICAL_CONTEXT', 'CANONICAL_RECEIPT_ORDER', 'CANONICAL_TIME', 'CAPSULE_POINTER', 'CAPSULE_REFERENCE', 'CAPTURE_BYTES', 'CAPTURE_RUNTIME', 'CASHFLOW_COMPLETE', 'CLAIM_EXECUTION_WINDOW', 'CONFLICTING_CLAIM_CAPSULE', 'COST_IMPORT', 'COST_RELATIVE_IMPORT', 'COST_SOURCE', 'DEVELOPMENT_ONLY', 'DOCUMENT_BYTE_BOUND', 'EXECUTION_AFTER_RECEIPT', 'FILE_BOUND', 'FILE_FINAL_CHANGED', 'FILE_OPEN_CHANGED', 'FILE_READ_CHANGED', 'FINITE_RECOMPUTED_RESULT', 'HUB_COMPUTED_BYTES', 'INBOX_BASENAME', 'INDEX_CUT_BOUND', 'MULTIPART_BOUND', 'NATIVE_RECOMPUTE', 'NATIVE_VERIFIER_CANDIDATE', 'NO_V1_RELABELLING', 'ORIGINAL_ARTIFACT_PREPARED', 'ORIGINAL_OUTBOX_CAPSULE_PATH', 'OWNED_PROCESS_TERMINAL', 'PAIRED_CONTEXT', 'PAIRED_REPORT', 'PARENT_CONTEXT', 'PINNED_TLS', 'PLAIN_PATH', 'PROCESS_RECEIPT_FIELDS', 'PRODUCER_RECOMPUTE_MISMATCH', 'RECEIPT_LINEAGE', 'RECEIPT_RUNTIME', 'RECEIPT_TASK_NODE', 'RECEIVED_BYTES', 'REPLAY_BOUND', 'REPLAY_BYTES', 'REPLAY_CLAIM', 'REPLAY_CONFLICT', 'REPLAY_CONTEXT', 'REPLAY_METADATA_IDENTITY', 'REPLAY_ORIGINAL_WINDOW_REQUIRED', 'REPLAY_PATH', 'REPLAY_SOURCE', 'REPLAY_SOURCE_CONTEXT', 'REPLAY_TYPE', 'REPLAY_WINDOW_CHANGED', 'RESPONSE_REDIRECT_STATUS', 'RESULT_DOCUMENT', 'RESULT_OBJECT_BYTES', 'RESULT_RECEIPT_TYPE', 'RESULT_REFERENCE_BOUND', 'RETIRE_METADATA_BYTES', 'RETIRE_NATIVE_BYTES', 'RETIRE_NATIVE_CLOSE', 'RETIRE_NATIVE_DISPOSITION', 'RETIRE_NATIVE_OPEN', 'RETIRE_NATIVE_SIZE', 'RETIRE_NATIVE_UNCONFIRMED', 'RETIRE_ONLY_OWN_QUEUE_METADATA', 'SIDECAR_BOUND', 'SOURCE_RECEIPT_MISSING', 'STORED_ACK_BYTES', 'TRANSPORT_OR_CLAIM_CHANGED', 'UPLOAD_BYTES_BOUND', 'UPLOAD_FIXED_NAME_NODE'))


def need(ok,code):
    if not ok:raise ValueError('ft9_evidence_r1:'+code)


def claim(prepared):
    prepared.window.budget_check()
    task=prepared.task;current=prepared.worker._current_claim_context
    need(type(current) is dict and all(current.get(k)==task.get(k) for k in ('task_id','claim_id','worker_generation')),
         'ACTUAL_CLAIM_CHANGED')
    token=current.get('lease_token')
    need(type(token) is str and 0<len(token)<=4096,'ACTUAL_LEASE_TOKEN')
    return {k:current[k] for k in ('task_id','claim_id','worker_generation','lease_token')}


def ack(raw,value):
    need(type(value) is dict and value.get('status')=='stored' and
         type(value.get('file_id')) is str and re.fullmatch('[A-Za-z0-9_.:-]{1,240}',value['file_id']) and
         value['file_id']!='duplicate_local' and value.get('evidence_id')!='duplicate_local' and
         type(value.get('size_bytes')) is int and value['size_bytes']==len(raw) and
         value.get('content_sha256')==received.sha(raw),'STORED_ACK_BYTES')
    return {k:value[k] for k in ('status','file_id','size_bytes','content_sha256')}


def multipart(task_id,filename,evidence_type,raw,boundary):
    # Exact original _encode_multipart field/framing, fixed bounded field set.
    fields={'node_id':'local-01','task_id':task_id,'evidence_type':evidence_type}
    parts=[f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k,v in fields.items()]
    parts += [f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode(),raw+b'\r\n',f'--{boundary}--\r\n'.encode()]
    return b''.join(parts)


def upload(prepared,path,raw,evidence_type):
    """No old unbounded file/response read, retries or fallback API client."""
    from qf_typed_resource_heartbeat_r1 import custody
    from qf_typed_migration_r2 import loaded
    import sys
    loaded.module(sys.modules[__name__]);loaded.module(received)
    need(evidence_type in (received.TYPE,'freqtrade_min_backtest') and
         type(raw) is bytes and 0<len(raw)<=(received.MAX_CAPSULE if evidence_type==received.TYPE else received.MAX_DOCUMENT),
         'UPLOAD_BYTES_BOUND')
    need(re.fullmatch('[A-Za-z0-9_.-]{1,160}',path.name) and prepared.worker.node_id=='local-01','UPLOAD_FIXED_NAME_NODE')
    current=claim(prepared);c=custody();snapshot=c.begin(prepared.worker);failure=None;value=None
    try:
        client=snapshot.client
        need(client.base_url.startswith('https://') and client.ssl_context is not None and client.ca_file,'PINNED_TLS')
        boundary='----FT9OriginalEvidence'+received.sha(raw)[:32]
        body=multipart(current['task_id'],path.name,evidence_type,raw,boundary)
        need(len(body)<=len(raw)+2048,'MULTIPART_BOUND')
        url=client.base_url+'/api/evidence/upload'
        request=Request(url,data=body,headers={'Authorization':'Bearer '+client.token,
            'Content-Type':'multipart/form-data; boundary='+boundary,'node-id':'local-01',
            'task-id':current['task_id'],'evidence-type':evidence_type,'claim-id':current['claim_id'],
            'lease-token':current['lease_token'],'worker-generation':current['worker_generation']},method='POST')
        with client.open(request,timeout=TIMEOUT) as response:
            need(response.status==200 and response.geturl()==url,'RESPONSE_REDIRECT_STATUS')
            reply=response.read(MAX_ACK+1)
        need(len(reply)<=MAX_ACK,'ACK_BYTE_BOUND')
        capsule,_=received.cost();value=capsule.decode(reply,MAX_ACK)
        need(c.current(snapshot) and claim(prepared)==current,'TRANSPORT_OR_CLAIM_CHANGED')
        value=ack(raw,value)
    except BaseException as error:failure=error
    finally:
        try:c.close(snapshot)
        except BaseException as error:
            if failure is None:failure=error
            else:
                try:failure.ft9_evidence_secondary='TRANSPORT_CLOSE_UNPROVEN'
                except BaseException:pass
    if failure is not None:raise failure
    return value


def queue_metadata(prepared,path,raw,evidence_type,context):
    return {'kind':KIND,'task_id':prepared.task['task_id'],'node_id':'local-01',
        'claim_id':prepared.task['claim_id'],'worker_generation':prepared.task['worker_generation'],
        'evidence_type':evidence_type,'queued_file':path.name,'bytes':len(raw),'sha256':received.sha(raw),
        'source_context_sha256':received.digest(context),'automatic_retry':False,'refund':False}


def queued(prepared,path,raw,evidence_type,context):
    """Sidecar shares the original evidence outbox; no duplicate capsule copy.

    No token, task params, source bytes or full result is stored in metadata.
    Existing typed CP custody owns both exclusive writes. Payloads are retained;
    only these delivery sidecars retire after both strict ACKs and a saved receipt.
    """
    from qf_ft9_kernel_parent_r7 import preparation
    metadata=queue_metadata(prepared,path,raw,evidence_type,context)
    encoded=received.encoded(metadata);need(len(encoded)<=MAX_META,'SIDECAR_BOUND')
    preparation.write_new(prepared,path.with_name(path.name+'.json'),encoded)
    return metadata


def document(prepared,raw,parent):
    task=prepared.task;params=task['params'];received.development(params)
    context=parent['capsule_reference']['context']
    received.process(parent['process']);received.process(parent['verifier_process'])
    window=parent['capture_identity']['execution_window_seconds']
    paired=parent['candidate']
    structured,source=received.project_worker_summary(raw,params,context,window,paired)
    need(context['task_id']==task['task_id'] and context['claim_id']==task['claim_id'] and
         context['worker_generation']==task['worker_generation'],'PARENT_CONTEXT')
    # Original cache consumer produced this record, not fabricated task defaults.
    actual=parent['parent_preparation']['retained_artifact']['prepared']
    expected=params['research_input_artifact']
    need(actual.get('ok') is True and all(actual.get(k)==expected[k] for k in
         ('artifact_id','artifact_version','bundle_sha256','manifest_sha256','research_identity')),'ORIGINAL_ARTIFACT_PREPARED')
    artifact={k:actual[k] for k in ('ok','artifact_id','artifact_version','bundle_sha256','manifest_sha256','research_identity')}
    # The audit original has already been paired with the exact metadata bundle
    # and v3 contract by received.summary; no task version is promoted alone.
    value={'schema':received.DOCUMENT,'task_id':task['task_id'],'node_id':'local-01',
        'status_ok':True,'result_status':'success','engine_started':True,'research_only':True,
        'external_fetch_allowed':False,'timerange':params['timerange'],
        'research_input_artifact':artifact,'deterministic_validator_metadata':{
            'runtime_audit_valid':True,'execution_contract_sha256':params['execution_contract_sha256']},
        'structured_backtest_result':{k:v for k,v in structured.items() if k!='trade_cashflow_evidence'},'D_FT9_kernel':{
            'source_context':deepcopy(context),'received_capsule':{'sha256':received.sha(raw),'bytes':len(raw)},
            'candidate_sha256':received.digest(paired),'cashflow_sha256':received.digest(structured['trade_cashflow_evidence']),
            'capture_identity':{k:deepcopy(parent['capture_identity'][k]) for k in
                ('stats_sha256','metadata_sha256','runtime_identity','execution_window_seconds')},
            'process':deepcopy(parent['process']),'verifier_process':deepcopy(parent['verifier_process'])},
        'formal_acceptance':False,'economic_admission':False,'execution_eligible':False,
        'automatic_retry':False,'refund':False,'old_charge_released':False}
    result=received.encoded(value);need(len(result)<=received.MAX_DOCUMENT,'DOCUMENT_BYTE_BOUND')
    return result


def finalize(prepared,raw,parent):
    """One capsule + immutable result; ACK/result bus sees references only."""
    from qf_ft9_kernel_parent_r7 import preparation
    from qf_typed_migration_r2 import loaded
    import sys
    loaded.module(sys.modules[__name__]);loaded.module(received)
    stage='WINDOW';predicate=None;receipts={};encoded=None;error_class=None;source_layer=None
    try:
        window=prepared.window;window.budget_check()
        directory=Path(prepared.io.active['paths']['evidence_outbox'])
        window.mkdir(directory)
        capsule=Path(parent['capsule_reference']['path'])
        need(capsule.parent==directory,'ORIGINAL_OUTBOX_CAPSULE_PATH')
        need(parent['capsule_reference']['bytes']==len(raw) and parent['capsule_reference']['sha256']==received.sha(raw),'CAPSULE_REFERENCE')
        stage='RESULT_DOCUMENT';encoded=document(prepared,raw,parent);context=parent['capsule_reference']['context']
        report=directory/('ft9-result-'+received.digest(context)[:24]+'.evidence')
        stage='RESULT_PERSIST';preparation.write_new(prepared,report,encoded)
        stage='CAPSULE_SIDECAR';capsule_meta=queued(prepared,capsule,raw,received.TYPE,context)
        stage='RESULT_SIDECAR';report_meta=queued(prepared,report,encoded,'freqtrade_min_backtest',context)
        # Queue complete BEFORE first POST. Lost ACK retains identical bytes.
        stage='CAPSULE_UPLOAD';receipts['capsule']=upload(prepared,capsule,raw,received.TYPE)
        stage='RESULT_UPLOAD';receipts['result']=upload(prepared,report,encoded,'freqtrade_min_backtest')
        stage='ACK_RETIREMENT';retire_pair(prepared,capsule,report,capsule_meta,report_meta,receipts)
    except Exception as error:
        error_class=type(error).__name__ if type(error).__name__ in ('ValueError','KeyError','TypeError','OSError','TimeoutError','HTTPError','URLError','FileNotFoundError','JSONDecodeError') else 'OTHER'
        predicate='ORIGINAL_DEPENDENCY_UNPROVEN';source_layer='ORIGINAL_DEPENDENCY'
        if isinstance(error,ValueError) and len(error.args)==1 and type(error.args[0]) is str:
            for namespace in ('ft9_evidence_r1:','ft9_received_r1:'):
                if error.args[0].startswith(namespace) and error.args[0][len(namespace):] in FAILURE_CODES:
                    predicate=error.args[0][len(namespace):];source_layer=namespace[:-1];break
        if error_class in ('HTTPError','URLError','TimeoutError'):
            source_layer='ORIGINAL_EVIDENCE_UPLOAD';predicate='TRANSPORT_'+error_class.upper()
    result={'schema':'typed_FT9_evidence_reference_return_r1','task_id':prepared.task['task_id'],
        'result_status':'success' if predicate is None else 'partial','status_ok':predicate is None,
        'engine_started':True,'research_only':True,'capsule':{'sha256':received.sha(raw),'bytes':len(raw)},
        'result_evidence':None if encoded is None else {'sha256':received.sha(encoded),'bytes':len(encoded)},'uploads':receipts,
        'failure_schema':'bounded_FT9_evidence_first_failure_r1','failure_stage':None if predicate is None else stage,
        'failure_predicate':predicate,'source_layer':source_layer,'exception_class':error_class,
        'first_failure_preserved':True,'financial_status':'HELD' if predicate else 'OBSERVED_NOT_ECONOMIC_ACCEPTED',
        'source_evidence_retained':True,'queue_metadata_pending':False if predicate is None else (True if stage in ('CAPSULE_UPLOAD','RESULT_UPLOAD') else None),
        'raw_error_exported':False,'economic_outcome':False,'execution_eligible':False,
        'refund':False,'automatic_retry':False,'old_charge_released':False}
    need(len(received.encoded(result))<=8192,'RESULT_REFERENCE_BOUND');return result


def replay(worker,meta_path,directory):
    """Existing flush hook only; never reacquire a grant/claim or launch engine.

    Retry requires the SAME admitted finite window. Settled/replaced/expired
    custody holds these retained originals, rather than using a new claim.
    """
    from qf_ft9_kernel_parent_r7 import parent
    io=getattr(worker,'_research_d_io',None);window=getattr(io,'_typed_window',None)
    need(io is not None and window is not None and io._task is not None,'REPLAY_ORIGINAL_WINDOW_REQUIRED')
    raw=received.plain_read(Path(meta_path).absolute(),MAX_META);capsule,_=received.cost();meta=capsule.decode(raw,MAX_META)
    need(meta.get('kind')==KIND and meta.get('node_id')=='local-01' and
         all(meta.get(k)==io._task.get(k) for k in ('task_id','claim_id','worker_generation')),'REPLAY_CLAIM')
    directory=Path(directory);name=meta.get('queued_file')
    need(type(name) is str and re.fullmatch('[A-Za-z0-9_.-]{1,160}',name) and
         Path(meta_path)==directory/(name+'.json') and directory==Path(io.active['paths']['evidence_outbox']),'REPLAY_PATH')
    evidence_type=meta.get('evidence_type');need(evidence_type in (received.TYPE,'freqtrade_min_backtest'),'REPLAY_TYPE')
    limit=received.MAX_CAPSULE if evidence_type==received.TYPE else received.MAX_DOCUMENT
    data=received.plain_read((directory/name).absolute(),limit)
    need(type(meta.get('bytes')) is int and meta['bytes']==len(data) and meta.get('sha256')==received.sha(data),'REPLAY_BYTES')
    if io._task['params'].get('D_ft_child_export') == 'typed-FT9-native-CLI-parent-capture-r19-v1':
        from qf_r19_native_cli_r1 import parent
    prepared=parent.prepare(worker,deepcopy(io._task))
    # prepare validates source/IO/window but neither starts a Job nor writes.
    need(prepared.window is window,'REPLAY_WINDOW_CHANGED')
    if evidence_type==received.TYPE:
        source,_=capsule.read_capsule(data);ctx=source['context']
        result_path=directory/('ft9-result-'+received.digest(ctx)[:24]+'.evidence')
        return replay(worker,result_path.with_name(result_path.name+'.json'),directory)
    if evidence_type=='freqtrade_min_backtest':
        doc=capsule.decode(data,received.MAX_DOCUMENT);ctx=doc['D_FT9_kernel']['source_context']
        need(meta.get('source_context_sha256')==received.digest(ctx) and
             all(ctx.get(k)==io._task.get(k) for k in ('task_id','claim_id','worker_generation')) and
             ctx.get('params_sha256')==capsule.params_digest(io._task['params']),'REPLAY_CONTEXT')
        cap=directory/('source-capsule-'+received.digest(ctx)[:24]+'.zip')
        capsule_raw=received.plain_read(cap.absolute(),received.MAX_CAPSULE)
        need(doc['D_FT9_kernel']['received_capsule']=={'sha256':received.sha(capsule_raw),'bytes':len(capsule_raw)},'REPLAY_SOURCE')
        source,_=capsule.read_capsule(capsule_raw)
        need(source['context']==ctx and source['execution_window_seconds']==doc['D_FT9_kernel']['capture_identity']['execution_window_seconds'],
             'REPLAY_SOURCE_CONTEXT')
        # Original immutable bytes are resent, no new success/verification body
        # is fabricated. Hub authenticates receipt and recomputes independently.
        cap_ack=upload(prepared,cap,capsule_raw,received.TYPE) # Source always precedes result.
        result_ack=upload(prepared,directory/name,data,evidence_type)
        cap_meta=queue_metadata(prepared,cap,capsule_raw,received.TYPE,ctx)
        expected_result_meta=queue_metadata(prepared,directory/name,data,'freqtrade_min_backtest',ctx)
        need(meta==expected_result_meta,'REPLAY_METADATA_IDENTITY')
        cap_sidecar=cap.with_name(cap.name+'.json')
        if cap_sidecar.exists():
            need(capsule.decode(received.plain_read(cap_sidecar.absolute(),MAX_META),MAX_META)==cap_meta,'REPLAY_METADATA_IDENTITY')
        # If capsule metadata already retired, the deterministic old pair ACK
        # receipt must match this exact metadata and both newly observed ACKs.
        # retire_pair reuses only identical receipt bytes; never recreates a
        # retired sidecar or deletes source evidence.
        retire_pair(prepared,cap,directory/name,cap_meta,meta,{'capsule':cap_ack,'result':result_ack})
        return result_ack
    need(False,'REPLAY_TYPE')


def retire_pair(prepared,capsule,report,capsule_meta,report_meta,receipts):
    """Preserve originals+strict ACK receipt before retiring TWO queue sidecars.

    This is delivery-metadata retirement, never evidence deletion, D-charge
    refund, result rerun or source-file cleanup. Existing pending scan remains
    unchanged: both original payloads and receipt use non-.json extensions.
    """
    from qf_ft9_kernel_parent_r7 import preparation
    ctx=received.digest(capsule_meta) # Fixed pair/claim identity, no clock input.
    record={'schema':'typed_FT9_original_evidence_ACK_pair_r1','capsule_metadata':capsule_meta,
            'result_metadata':report_meta,'stored_receipts':receipts,'refund':False,'old_charge_released':False}
    raw=received.encoded(record);need(len(raw)<=MAX_META,'ACK_RECEIPT_BOUND')
    path=capsule.parent/('ft9-pair-'+ctx[:24]+'.ack')
    if path.exists():need(received.plain_read(path.absolute(),MAX_META)==raw,'ACK_RECEIPT_CONFLICT')
    else:preparation.write_new(prepared,path,raw)
    for payload,meta in ((capsule,capsule_meta),(report,report_meta)):
        sidecar=payload.with_name(payload.name+'.json')
        if sidecar.exists():retire_sidecar(prepared,sidecar,received.encoded(meta))
    prepared.window.budget_check()
    return {'sha256':received.sha(raw),'bytes':len(raw)}


def retire_sidecar(prepared,path,expected):
    """Delete only our exact queue metadata using one exclusive native handle.

    SetFileInformationByHandle(FileDispositionInfo=4) needs DELETE access.
    No arbitrary path/delete API is exposed. Payloads and ACK receipts survive.
    """
    import ctypes
    import importlib
    from qf_typed_engine_r1.source import read_source,checked_class
    from qf_ft9_kernel_parent_r7 import preparation
    need(type(expected) is bytes and 0<len(expected)<=MAX_META and path.name.endswith(('.zip.json','.evidence.json')) and
         path.parent==Path(prepared.io.active['paths']['evidence_outbox']),'RETIRE_ONLY_OWN_QUEUE_METADATA')
    worker_writer=importlib.import_module('qf_d_project_owned_writer')
    read_source(worker_writer.__file__,preparation.WRITER_SHA);checked_class(worker_writer,preparation.WRITER_SHA,'NativeFile')
    need(received.plain_read(path.absolute(),MAX_META)==expected,'RETIRE_METADATA_BYTES')
    prepared.window.occupy('metadata',path,0);claim(prepared)
    native=worker_writer.NativeFile();native.k.ReadFile.argtypes=[native.w.HANDLE,ctypes.c_void_p,native.w.DWORD,ctypes.POINTER(native.w.DWORD),ctypes.c_void_p]
    handle=native.k.CreateFileW(str(path),0x80010000,0,None,3,0x00200000,None)
    need(handle not in (None,ctypes.c_void_p(-1).value),'RETIRE_NATIVE_OPEN');failure=None
    try:
        allocated,size=native.info(handle);need(size==len(expected),'RETIRE_NATIVE_SIZE')
        buffer=ctypes.create_string_buffer(MAX_META+1);count=native.w.DWORD()
        need(native.k.ReadFile(handle,buffer,MAX_META+1,ctypes.byref(count),None) and count.value==len(expected) and
             buffer.raw[:count.value]==expected,'RETIRE_NATIVE_BYTES')
        native.info(handle);claim(prepared)
        deleted=ctypes.c_ubyte(1)
        need(native.k.SetFileInformationByHandle(handle,4,ctypes.byref(deleted),ctypes.sizeof(deleted)),'RETIRE_NATIVE_DISPOSITION')
    except BaseException as error:failure=error
    finally:
        try:need(native.k.CloseHandle(handle),'RETIRE_NATIVE_CLOSE')
        except BaseException as error:
            if failure is None:failure=error
    if failure is not None:raise failure
    need(not path.exists(),'RETIRE_NATIVE_UNCONFIRMED');prepared.window.budget_check()
