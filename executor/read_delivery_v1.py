"""Opt-in fixed feedback policy and HTTPS routes on the existing API only."""
import asyncio, hashlib, json, logging, os, re, sqlite3, stat, tempfile
from pathlib import Path
from producer.contract_v1 import ContractError, canonical, strict_json, sha256
from executor.feedback_v1 import Feedback

POLICY_RELATIVE = '09_configs/research_executor_v1/feedback_policy_v1.json'
LOG = logging.getLogger(__name__)


def fixed_document(root, relative, expected, *, owner=0, private=False):
    root=Path(root);path=root/relative
    if path.resolve(strict=True)!=path:raise ContractError('feedback_policy_physical')
    current=root
    for part in Path(relative).parts[:-1]:
        current=current/part;s=current.lstat()
        if not stat.S_ISDIR(s.st_mode)or s.st_uid!=owner or s.st_mode&0o022:
            raise ContractError('feedback_policy_protection')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        before=os.fstat(fd);raw=os.read(fd,16385);after=os.fstat(fd)
        identity=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
        if (not stat.S_ISREG(before.st_mode)or before.st_uid!=owner or before.st_nlink!=1
            or before.st_mode&0o022 or (private and stat.S_IMODE(before.st_mode)!=0o600)
            or not 0<len(raw)<=16384
            or len(raw)!=before.st_size or identity(before)!=identity(after)or identity(after)!=identity(path.lstat())):
            raise ContractError('feedback_policy_protection')
    finally:os.close(fd)
    if hashlib.sha256(raw).hexdigest()!=expected:
        raise ContractError('feedback_policy_pin')
    return raw


def load_policy(root, *, owner=0):
    raw=fixed_document(root,POLICY_RELATIVE,os.environ.get('QF_RESEARCH_FEEDBACK_POLICY_SHA256'),
                       owner=owner,private=True)
    doc=strict_json(raw,limit=16384)
    if (type(doc)is not dict or set(doc)!={'schema_version','mode','live','read_owners'}
        or type(doc['schema_version'])is not int or doc['schema_version']!=1
        or doc['mode']!='TEST' or doc['live'] is not False):
        raise ContractError('feedback_policy_schema')
    return doc['read_owners']


def load_capacity(root, *, owner=0):
    from executor.research_result_v1 import Capacity
    expected=os.environ.get('QF_RESEARCH_RESULT_CAPACITY_SHA256')
    if type(expected)is not str or re.fullmatch('[0-9a-f]{64}',expected)is None:
        raise ContractError('feedback_adopted_capacity_required')
    raw=fixed_document(root,'09_configs/research_intake_v1/result_capacity_v1.json',expected,owner=owner)
    if len(raw)>4096:raise ContractError('feedback_adopted_capacity_bound')
    return Capacity.from_document(strict_json(raw,limit=4096))


def open_delivery(store,root):
    if os.environ.get('QF_RESEARCH_FEEDBACK_V1')!='1':return None
    from executor.research_result_v1 import Capacity
    capacity=(store.research_result_capacity if isinstance(store.research_result_capacity,Capacity)
              else load_capacity(root))
    after=os.environ.get('QF_ROUND_EXECUTION_AFTER_CURSOR')
    if after is not None and re.fullmatch(r'0|[1-9][0-9]{0,18}',after)is None:
        raise ContractError('feedback_execution_activation_cursor')
    return Feedback(store,load_policy(root),capacity=capacity,
                    execution_after_cursor=None if after is None else int(after))


def attach_routes(app, service):
    from fastapi import APIRouter, Request, HTTPException
    from fastapi.responses import Response
    from executor.read_projection_v1 import ReadProjection
    routes=APIRouter()
    async def read_auth(request):
        if request.url.scheme!='https' or request.scope.get('query_string',b''):
            raise HTTPException(400,'feedback_https_empty_query_required')
        if request.headers.get('content-length','0')!='0' or request.headers.get('transfer-encoding'):
            raise HTTPException(400,'feedback_GET_body_forbidden')
        try:message=await asyncio.wait_for(request.receive(),timeout=1)
        except asyncio.TimeoutError:raise HTTPException(408,'feedback_GET_body_timeout')from None
        if message.get('type')!='http.request' or message.get('body') or message.get('more_body',False):
            raise HTTPException(400,'feedback_GET_body_forbidden')
        headers=[v for k,v in request.scope['headers']if k.lower()==b'x-qf-read-envelope']
        if len(headers)!=1:raise HTTPException(401,'read_signature_required')
        try:
            value=strict_json(headers[0],limit=4096)
            if type(value)is not dict:raise ContractError('read_auth_schema')
            actor=value['producer_id'];service.scope(actor)
            ReadProjection(service.store.db,producer_id=actor,clock=service.clock).authenticate(headers[0],request.url.path)
            return actor
        except (ContractError,KeyError,ValueError):raise HTTPException(401,'feedback_read_auth')from None
        except (sqlite3.Error,OSError,ImportError):
            raise HTTPException(503,'feedback_storage_or_auth_unavailable',headers={'Retry-After':'5'})from None
    def reply(value):return Response(canonical(value),media_type='application/json',headers={'Cache-Control':'no-store'})
    @routes.get('/api/research/feedback/{after}/{limit}')
    async def page(request:Request,after:int,limit:int):
        actor=await read_auth(request)
        accept = [v for k,v in request.scope['headers'] if k.lower()==b'accept']
        options = {'flat_account':True} if accept==[getattr(service,'flat_account_accept',None)] else {}
        try:return reply(service.page(actor,after,limit,**options))
        except ContractError as e:raise HTTPException(422,str(e))from None
        except sqlite3.Error:raise HTTPException(503,'feedback_storage_busy_or_unavailable',headers={'Retry-After':'5'})from None
    @routes.get('/api/research/result_receipt/{owner}/{digest}')
    async def receipt(request:Request,owner:str,digest:str):
        actor=await read_auth(request)
        try:value=service.receipt(actor,owner,digest)
        except ContractError as e:raise HTTPException(401,str(e))from None
        except sqlite3.Error:raise HTTPException(503,'feedback_storage_busy_or_unavailable',headers={'Retry-After':'5'})from None
        if value is None:raise HTTPException(404,'research_result_not_received')
        return reply(value)
    @routes.get('/api/research/package_receipt/{owner}/{digest}')
    async def package_receipt(request:Request,owner:str,digest:str):
        actor=await read_auth(request)
        try:value=service.package_receipt(actor,owner,digest)
        except ContractError as e:raise HTTPException(401,str(e))from None
        except (sqlite3.Error,OSError,ImportError):
            raise HTTPException(503,'feedback_storage_or_auth_unavailable',headers={'Retry-After':'5'})from None
        if value is None:raise HTTPException(404,'research_package_not_received')
        return reply(value)
    @routes.post('/api/research/feedback/ack')
    async def ack(request:Request):
        if request.url.scheme!='https' or request.scope.get('query_string',b''):
            raise HTTPException(400,'feedback_https_empty_query_required')
        if request.headers.get('content-type','').split(';')[0]!='application/json' or request.headers.get('content-encoding','identity')!='identity':
            raise HTTPException(415,'feedback_ack_json_identity_required')
        async def bounded_body():
            raw=bytearray()
            async for part in request.stream():
                if len(raw)+len(part)>16000:raise HTTPException(413,'feedback_ack_byte_limit')
                raw.extend(part)
            return bytes(raw)
        try:raw=await asyncio.wait_for(bounded_body(),timeout=3)
        except asyncio.TimeoutError:raise HTTPException(408,'feedback_ack_body_timeout')from None
        try:return reply(service.ack(raw))
        except ContractError as e:
            code=503 if 'capacity' in str(e)else 422
            raise HTTPException(code,str(e),headers={'Retry-After':'5'}if code==503 else None)from None
        except (sqlite3.Error,OSError,ImportError):
            raise HTTPException(503,'feedback_storage_or_auth_unavailable',headers={'Retry-After':'5'})from None
    existing=set(app.openapi().get('paths',{}))
    if existing&{r.path for r in routes.routes}:raise RuntimeError('feedback_routes_already_present')
    app.include_router(routes);app.openapi_schema=None


def _save_pending(path, document):
    """Private before rename too: no crash window containing a 0444 pending."""
    from executor.feedback_v1 import native_bytes
    fd, temporary = tempfile.mkstemp(prefix='.feedback-pending-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as output:
            os.fchmod(output.fileno(),0o600)
            output.write(native_bytes(document));output.flush();os.fsync(output.fileno())
        os.replace(temporary,path)
        directory=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(directory)
        finally:os.close(directory)
    finally:
        if os.path.exists(temporary):os.unlink(temporary)


def _delivery_error(exc, operation):
    from datetime import datetime, timezone
    trace=exc.__traceback__
    while trace is not None and trace.tb_next is not None:trace=trace.tb_next
    statement=None if trace is None else '%s:%s:%s'%(
        Path(trace.tb_frame.f_code.co_filename).name,trace.tb_frame.f_code.co_name,trace.tb_lineno)
    return {'observed_at':datetime.now(timezone.utc).isoformat(),
            'error_class':type(exc).__module__+'.'+type(exc).__qualname__,
            'error_message':str(exc),'operation':operation,
            'sql_statement_id':statement if isinstance(exc,sqlite3.Error)else None,
            'sqlite_errorcode':getattr(exc,'sqlite_errorcode',None),
            'sqlite_errorname':getattr(exc,'sqlite_errorname',None)}


def persist_feedback_snapshot(consumer, record, snapshot, control):
    """Original observer only, after its gate save; never grants an order.

    A failed cross-DB delivery retains this original snapshot in the current
    run's protected control directory. A later original observer tick first
    retries that exact document, then current data. It is not a new queue or
    observer, and feedback failure cannot stop position/risk management.
    """
    if os.environ.get('QF_RESEARCH_FEEDBACK_V1') != '1':
        return {'state':'DISABLED'}
    import logging, stat
    from executor.freqtrade_consumer import _json
    MAX_SOURCE = 4_000_000
    pending = consumer.directory / record['package_sha256'] / 'control/feedback_pending_v1.json'
    source = {'schema_version':1,'record_sha256':sha256(canonical(record)),
              'snapshot':snapshot,'control':control}
    operation='consumer.authoritative'
    try:
        record = consumer._authoritative(record)
        from executor.feedback_v1 import native_document
        operation='feedback.open_delivery'
        service = open_delivery(consumer.intake, consumer.intake.directory.parents[1])
        if pending.exists() or pending.is_symlink():
            operation='feedback.pending_validate'
            st = pending.lstat()
            if (pending.resolve()!=pending or not stat.S_ISREG(st.st_mode)or st.st_nlink!=1
                or st.st_uid!=consumer.db.stat().st_uid or stat.S_IMODE(st.st_mode)!=0o600
                or not 0<st.st_size<=MAX_SOURCE+100000):
                raise ContractError('feedback_pending_protection')
            saved = native_document(pending.read_bytes(),limit=MAX_SOURCE+100000)
            if set(saved)!=set(source)or saved['schema_version']!=1 or saved['record_sha256']!=source['record_sha256']:
                raise ContractError('feedback_pending_binding')
            operation='feedback.publish_retained'
            service.publish(record,saved['snapshot'],saved['control'])
            operation='feedback.pending_unlink'
            pending.unlink()
            fd=os.open(pending.parent,os.O_RDONLY|os.O_DIRECTORY)
            try:os.fsync(fd)
            finally:os.close(fd)
        operation='feedback.publish_current'
        # Keep the frozen trading collector/start identity intact. This optional
        # evidence read happens after the original gate and retained retry.
        from executor.feedback_v1 import retain_entry_request_originals, source_snapshot, ENTRY_FIELDS
        fresh_requests = 'entry_request_originals' not in snapshot and 'events' in snapshot
        try:
            snapshot=retain_entry_request_originals(consumer.directory/record['package_sha256']/'state',record,snapshot)
        except Exception as exc:
            snapshot=dict(snapshot,entry_request_originals=[],entry_request_evidence_status='UNKNOWN',
                          entry_request_evidence_reason=type(exc).__name__,entry_request_missing=[])
        snapshot=source_snapshot(record,snapshot,control)
        source['snapshot']=snapshot
        if len(_json(source))>MAX_SOURCE+100000:
            if snapshot.pop('nr_peer_inputs',None) is None or len(_json(source))>MAX_SOURCE+100000:
                snapshot={k:v for k,v in snapshot.items() if k not in ENTRY_FIELDS}
                source['snapshot']=snapshot
        options = {}
        if fresh_requests and record['mode']=='LIVE' and getattr(service,'flat_account_accept',None) is not None:
            options['live_sources'] = consumer.directory/'live_sources'
        result=service.publish(record,snapshot,control,**options)
        return {'state':'PERSISTED','result':result}
    except Exception as exc:
        # Preserve the replay payload's exact four-field contract for rollback.
        # This is a diagnostic record, not a second queue or a retry authority.
        retained=False
        try:
            if not pending.exists() and not pending.is_symlink():
                if len(_json(source))>MAX_SOURCE+100000:
                    raise ContractError('feedback_pending_bound')
                _save_pending(pending,source)
            if pending.is_file() and not pending.is_symlink():
                from executor.feedback_v1 import native_document, rounds
                saved = native_document(pending.read_bytes(),limit=MAX_SOURCE+100000)
                if saved.get('record_sha256') != source['record_sha256']:
                    raise ContractError('feedback_pending_binding')
                rounds(record,saved['snapshot'],saved['control'])
                retained=True
        except Exception:
            logging.getLogger(__name__).error('research_feedback_pending_not_written original_native_databases_must_be_retained')
        error={'error_class':type(exc).__module__+'.'+type(exc).__qualname__,
               'operation':operation,'error_message':'UNAVAILABLE_UNRENDERABLE_EXCEPTION'}
        try:
            error=_delivery_error(exc,operation)
            _save_pending(pending.with_suffix('.error.json'),error)
        except Exception as write_error:
            LOG.error('research_feedback_error_not_written error_class=%s',
                      type(write_error).__module__+'.'+type(write_error).__qualname__)
        LOG.warning('research_feedback_delivery_pending retained=%s error_type=%s error=%s',
                    retained,type(exc).__name__,json.dumps(error,ensure_ascii=True,sort_keys=True))
        return {'state':'PENDING_RETRY','original_snapshot_retained':retained,
                'original_native_databases_must_be_retained':True}

