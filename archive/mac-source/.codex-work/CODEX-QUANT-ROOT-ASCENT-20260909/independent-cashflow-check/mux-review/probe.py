"""Independent bounded synthetic files and loopback sockets only."""
import asyncio
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import types
from unittest.mock import patch

OWN=Path(__file__).resolve().parent
SOURCE=OWN.parents[1]/'economic-audit/transport-adjacent'
SNAP=OWN/'snapshot'
SNAP.mkdir(exist_ok=False)
EXPECTED={
    'deploy.py':'b2d644c210f7db71dae3b15424ebfec2be4438e41df0497b3b7c178f468ba8f4',
    'source/worker_transport_mux.py':'290d41cc4df55938993d487e9715a04de53cc8817e21b7a81d79954070a42d55',
    'candidate/worker_transport_mux.py':'e8b79a1156fe8ba66f8881ff8179d3a8778b0b471861e278f397a9025324c7ce',
    'collect.py':'e1badc93f3a5b0c65b855482a29db84d9e30d951d38dc52ddfd10e52f92e6247'}
pins={}
for name in [*EXPECTED,'DEPLOYMENT.md','candidate/worker_transport_mux.patch']:
    raw=(SOURCE/name).read_bytes()
    hashed=hashlib.sha256(raw).hexdigest()
    if name in EXPECTED:
        assert hashed==EXPECTED[name], 'source identity changed: '+name
    dest=SNAP/name
    dest.parent.mkdir(exist_ok=True)
    with dest.open('xb') as handle:
        handle.write(raw)
    pins[name]=hashed
with (OWN/'READ_PINS.json').open('x') as handle:
    json.dump(dict(observed_at=datetime.now(timezone.utc).isoformat(),sha256=pins),handle,indent=2)


def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


d=load('independent_deployer',SNAP/'deploy.py')
old=load('independent_old_mux',SNAP/'source/worker_transport_mux.py')
new=load('independent_new_mux',SNAP/'candidate/worker_transport_mux.py')
RESULTS=[]


def record(name,met,detail):
    row=dict(name=name,met=met,detail=detail)
    RESULTS.append(row)
    print(json.dumps(row),flush=True)


async def protocol_case(module,mode):
    mux_tasks=set()
    backend_tasks=set()
    handled=asyncio.Event()
    received=asyncio.get_running_loop().create_future()
    request=b'G'+bytes(range(256))*1024
    response=b'HTTP/1.1 200 OK\r\n\r\n'+bytes(range(255,-1,-1))*1536
    async def backend(reader,writer):
        backend_tasks.add(asyncio.current_task())
        try:
            if mode=='client_half_close':
                got=await reader.read()
                await asyncio.sleep(.025)
                for offset in range(0,len(response),8191):
                    writer.write(response[offset:offset+8191])
                    await writer.drain()
                writer.close()
            elif mode=='backend_final_eof':
                got=await reader.readexactly(1)
                writer.write(response)
                await writer.drain()
                writer.close()
            else:
                got=await reader.readexactly(1)
                writer.write(b'EARLY-REPLY')
                await writer.drain()
                writer.write_eof()
                got+=await reader.read()
                writer.close()
            if not received.done():
                received.set_result(got)
            await writer.wait_closed()
        except BaseException as exc:
            if not received.done():
                received.set_exception(exc)
        finally:
            writer.close()
            backend_tasks.discard(asyncio.current_task())
    backend_server=await asyncio.start_server(backend,'127.0.0.1',0)
    module.HTTP_BACKEND=('127.0.0.1',backend_server.sockets[0].getsockname()[1])
    async def accept(reader,writer):
        mux_tasks.add(asyncio.current_task())
        try:
            await module.handle_client(reader,writer)
        finally:
            mux_tasks.discard(asyncio.current_task())
            handled.set()
    mux_server=await asyncio.start_server(accept,'127.0.0.1',0)
    reader,writer=await asyncio.open_connection('127.0.0.1',mux_server.sockets[0].getsockname()[1])
    try:
        if mode=='client_half_close':
            writer.write(request)
            await writer.drain()
            writer.write_eof()
            got=await asyncio.wait_for(reader.read(),3)
            sent=await asyncio.wait_for(received,3)
            await asyncio.wait_for(handled.wait(),3)
            return dict(request_bytes=len(sent),response_bytes=len(got),
                        request_exact=sent==request,response_exact=got==response)
        if mode=='backend_final_eof':
            writer.write(b'G')
            await writer.drain()
            got=await asyncio.wait_for(reader.read(),3)
            await asyncio.sleep(.10)
            return dict(response_exact=got==response,handler_finished_without_client_fin=handled.is_set())
        writer.write(b'G')
        await writer.drain()
        got=await asyncio.wait_for(reader.read(),3)
        await asyncio.sleep(.05)
        send_error=None
        try:
            writer.write(b'LATE-UPLOAD-TAIL')
            await writer.drain()
            writer.write_eof()
        except (OSError,RuntimeError) as exc:
            send_error=type(exc).__name__
        sent=await asyncio.wait_for(received,3)
        return dict(response_exact=got==b'EARLY-REPLY',backend_received=sent.decode(),
                    upstream_tail_preserved=sent==b'GLATE-UPLOAD-TAIL',send_error=send_error)
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except (OSError,RuntimeError):
            pass
        mux_server.close();backend_server.close()
        await mux_server.wait_closed();await backend_server.wait_closed()
        pending=list(mux_tasks|backend_tasks)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending,return_exceptions=True)


async def protocols():
    for mode in ('client_half_close','backend_final_eof','backend_half_close'):
        baseline=await protocol_case(old,mode)
        candidate=await protocol_case(new,mode)
        if mode=='client_half_close':
            met=all(baseline.values()) and all(candidate.values())
        elif mode=='backend_final_eof':
            met=baseline['response_exact'] and candidate['response_exact'] and not baseline['handler_finished_without_client_fin'] and candidate['handler_finished_without_client_fin']
        else:
            met=baseline['upstream_tail_preserved'] and candidate['upstream_tail_preserved']
        record(mode,met,dict(old=baseline,candidate=candidate))


asyncio.run(protocols())


def transaction_case(mode):
    root=OWN/'transactions'/mode
    target=root/'live/worker_transport_mux.py'
    candidate=root/'candidate.py'
    stage=root/'stage'
    target.parent.mkdir(parents=True)
    stage.mkdir()
    target.write_bytes((SNAP/'source/worker_transport_mux.py').read_bytes())
    target.chmod(0o755)
    candidate.write_bytes((SNAP/'candidate/worker_transport_mux.py').read_bytes())
    generation=[0]
    calls=[]
    def state():
        return dict(InvocationID='synthetic-'+str(generation[0]),MainPID=str(100+generation[0]))
    def restart():
        calls.append(dict(kind='restart',source=d.digest(target.read_bytes())))
        generation[0]+=1
        if mode=='rollback_restart_failure' and generation[0]==2:
            raise RuntimeError('SYNTHETIC_RESTORE_RESTART_FAILED')
        return state()
    def protocol(source=None,expected=None):
        calls.append(dict(kind='isolated' if source else 'public',source=d.digest(target.read_bytes())))
        if source:
            assert d.digest(source.read_bytes())==expected
            return dict(SYNTHETIC_ONLY=True,expected=expected)
        if mode=='pre_switch_source_drift':
            target.write_bytes(b'SYNTHETIC_OTHER_SOURCE')
        if d.digest(target.read_bytes())==d.NEW and mode in ('rollback_success','rollback_restart_failure','failure_receipt_error'):
            raise RuntimeError('SYNTHETIC_PUBLIC_POSTCHECK_FAILED')
        return dict(SYNTHETIC_ONLY=True,full_bytes=71524)
    def checkpoint(event):
        if mode=='failure_receipt_error' and event=='ROLLED_BACK':
            raise OSError('SYNTHETIC_FINAL_RECEIPT_UNAVAILABLE')
    try:
        report=d.transact(target,candidate,stage,identity=lambda:{'SYNTHETIC_ONLY':True},
            state=state,protocol=protocol,restart=restart,checkpoint=checkpoint)
    except d.TransactionFailed as exc:
        report=exc.report
    actual=d.digest(target.read_bytes())
    if mode=='success':
        met=report['status']=='DEPLOYED' and generation[0]==1 and actual==d.NEW
    elif mode=='pre_switch_source_drift':
        met=report['status']=='ABORTED_BEFORE_SWITCH' and generation[0]==0 and target.read_bytes()==b'SYNTHETIC_OTHER_SOURCE'
    elif mode=='rollback_success':
        met=report['status']=='ROLLED_BACK' and generation[0]==2 and actual==d.BASE and calls[-1]['kind']=='public'
    elif mode=='rollback_restart_failure':
        met=report['status']=='ROLLBACK_FAILED' and actual==d.BASE and bool(report['rollback_errors'])
    else:
        met=report['status']=='ROLLED_BACK' and actual==d.BASE and 'receipt_failure' in report
    record('deployer_'+mode,met,dict(status=report['status'],calls=calls,
        rollback_errors=report.get('rollback_errors'),receipt_failure=report.get('receipt_failure'),
        target_sha256=actual,original_read_timeout_fixed=report['original_read_timeout_fixed']))


for mode in ('success','pre_switch_source_drift','rollback_success','rollback_restart_failure','failure_receipt_error'):
    transaction_case(mode)


def probe_boundary():
    body=b'x'*71524
    ca=b'SYNTHETIC-PUBLIC-CA'
    sha=d.digest(body)
    good=dict(reads=[dict(status=200,body_bytes=len(body),body_sha256=sha,
                        length_matches=True,header_hash_matches=True,chunked=False)])
    value=[good]
    collector=types.SimpleNamespace(probe=lambda *args,**kwargs:copy.deepcopy(value[0]))
    def bounded(path,limit=128*1024):
        return (body if path==d.MANIFEST else ca),None
    rejected=[]
    with patch.object(d,'bounded',bounded),patch.object(d,'module',lambda *args:collector),\
         patch.object(d,'MANIFEST_SHA',sha),patch.object(d,'CA_SHA',d.digest(ca)):
        d.full_probe()
        for key,bad in [('status',206),('body_bytes',71523),('body_sha256','0'*64),
                        ('length_matches',False),('header_hash_matches',False),('chunked',True)]:
            value[0]=copy.deepcopy(good)
            value[0]['reads'][0][key]=bad
            try:
                d.full_probe()
            except RuntimeError:
                rejected.append(key)
        value[0]=dict(error='SYNTHETIC_TLS_FAILURE',reads=[])
        try:
            d.full_probe()
        except RuntimeError:
            rejected.append('transport_error')
    record('full_probe_no_weaker_acceptance',len(rejected)==7,
           dict(rejected=rejected,real_tls_handshake_executed=False))


probe_boundary()
assert all(hashlib.sha256((SOURCE/name).read_bytes()).hexdigest()==sha for name,sha in pins.items())
summary=dict(finished_at=datetime.now(timezone.utc).isoformat(),source_sha256=pins,
    independent_groups_met=sum(row['met'] for row in RESULTS),groups_total=len(RESULTS),
    builder_tests_executed=False,production_calls=False,real_worker_or_manifest_read=False,
    original_manifest_timeout_root='UNKNOWN',formal_acceptance=False,source_unchanged=True,
    results=RESULTS)
with (OWN/'RESULTS.json').open('x') as handle:
    json.dump(summary,handle,indent=2,sort_keys=True)
