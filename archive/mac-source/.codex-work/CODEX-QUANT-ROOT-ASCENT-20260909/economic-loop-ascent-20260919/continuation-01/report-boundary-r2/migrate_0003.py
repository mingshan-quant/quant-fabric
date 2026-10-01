"""Exact report-pair migration through the existing generator; never sends."""
import argparse
import contextlib
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import socket
import sys
import urllib.request
import uuid

RID='qf-daily-20260920-bj0600'
END='2026-09-19T22:00:00+00:00'
ROOT=Path('/opt/quant-fabric')

def sha(raw):return hashlib.sha256(raw).hexdigest()

def load(path,name):
    s=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def checked(root,ref):
    relative=Path(ref['path'])
    if relative.is_absolute() or '..' in relative.parts:raise ValueError('PATH_SCOPE')
    path=root/relative
    if any(p.is_symlink() for p in (path,*path.parents)):raise ValueError('SYMLINK_SUBJECT')
    if not path.is_file() or sha(path.read_bytes())!=ref['sha256']:raise ValueError('HASH_MISMATCH:'+ref['path'])
    return path

def no_send_intent(folder):
    for name in ('delivery.json','delivery_message.md'):
        p=folder/name
        if p.exists() or p.is_symlink():raise ValueError('INITIAL_SEND_MARKER')
    queue=folder/'revision_delivery'
    if queue.is_symlink():raise ValueError('QUEUE_SYMLINK')
    if queue.exists():
        children=list(queue.iterdir())
        if len(children)>64:raise ValueError('QUEUE_BOUND')
        for child in children:
            if child.is_symlink() or not child.is_dir():raise ValueError('QUEUE_ENTRY')
            for name in ('intent.json','terminal.json','provider-response.json'):
                p=child/name
                if p.exists() or p.is_symlink():raise ValueError('CORRECTION_SEND_MARKER')
    return 'NO_LOCAL_SEND_INTENT_OBSERVED_NOT_PROVIDER_ABSENCE_PROOF'

def historical_order(report,dimensions):
    """Recover insertion order from pinned producer rules and retained item order."""
    value=copy.deepcopy(report)
    ds=value['seven_dimensions']['dimensions']
    paired=any('paired_development_receipts' in d['metrics'] for d in ds)
    gs=dimensions.groups(paired)
    if len(ds)!=len(gs):raise ValueError('HISTORICAL_DIMENSION_COUNT')
    for d,name,group in zip(ds,dimensions.NAMES,gs):
        if d['name']!=name:raise ValueError('HISTORICAL_DIMENSION_IDENTITY')
        if name==dimensions.NAMES[3]:group+=('engineering_net_change',)
        if set(group)!=set(d['metrics']):raise ValueError('HISTORICAL_METRIC_SCOPE')
        d['metrics']={key:d['metrics'][key] for key in group}
    sep=value['separations'];items=sep['items']
    ids=[item['task_id'] for item in items]
    if ids!=sorted(set(ids)):raise ValueError('HISTORICAL_ITEM_ORDER')
    order=list(dict.fromkeys(item['bucket'] for item in items))
    if set(order)!=set(sep['buckets']):raise ValueError('HISTORICAL_BUCKET_ORDER_INCOMPLETE')
    sep['buckets']={key:sep['buckets'][key] for key in order}
    if value!=report:raise ValueError('HISTORICAL_VALUES_CHANGED')
    return value

def history(root,plan):
    for ref in plan['immutable_history']:checked(root,ref)

def historical_pair(root,plan,old,dimensions):
    history(root,plan);checked(root,plan['old_pointer'])
    folder=old.directory(root,old.stamp(END))
    report=json.loads((folder/'revisions/0002.json').read_bytes())
    body=(folder/'revisions/0002.md').read_bytes()
    if report.get('revision')!=2 or report.get('supersedes_revision')!=1:raise ValueError('HISTORICAL_REVISION_SCOPE')
    restored=historical_order(report,dimensions)
    if old.json_bytes(restored)!=old.json_bytes(report):raise ValueError('HISTORICAL_CANONICAL_BYTES_CHANGED')
    original_render=old.render_markdown
    if original_render(restored).encode()!=body:raise ValueError('HISTORICAL_EXACT_RENDER_FAILED')
    try:
        # This private old module exists only for this exact migration, not runtime.
        old.render_markdown=lambda r:original_render(historical_order(r,dimensions))
        ready=old.read_ready(folder,old.stamp(END))
    finally:old.render_markdown=original_render
    if ready is None or ready[0]!=report or ready[1]!=body:raise ValueError('HISTORICAL_FULL_READER_FAILED')
    return ready

def validate_new(mod,report,body):
    if (report.get('report_id')!=RID or report.get('revision')!=3 or report.get('supersedes_revision')!=2
        or report.get('window')!=mod.window_for(mod.stamp(END)) or report.get('revision_kind')!='LATE_CORRECTION'
        or report.get('separations',{}).get('status')!='READ'
        or report.get('source_watermarks',{}).get('canonical',{}).get('status')!='READ'):
        raise ValueError('SUCCESSOR_SCOPE_OR_SOURCE_NOT_READY')
    cold_report=json.loads(mod.json_bytes(report))
    if mod.render_markdown(cold_report).encode()!=body:raise ValueError('SUCCESSOR_ROUNDTRIP_RENDER_DRIFT')

def migrate(root,plan,mod,old,dimensions,sender,*,apply=False):
    end=mod.stamp(END);folder=mod.directory(root,end)
    originals=(mod.read_ready,mod.locked,mod.render_markdown)
    original_ready,original_locked,original_render=originals
    proof={'schema':'scoped_report_renderer_order_migration_v1','report_id':RID,'revision':3,
           'supersedes_revision':2,'sent':False,'canonical_mutation':False,'permanent_reader_fallback':False,
           'history_reconstruction':'pinned_groups_and_retained_item_order_no_values_changed',
           'runtime_sources':plan['runtime_sources'],'historical_renderer':plan['historical_renderer'],
           'history_subjects':plan['immutable_history'],'source_capture_sha256':plan['source_capture_sha256'],
           'plan_sha256':sha((json.dumps(plan,sort_keys=True,separators=(',',':'))).encode())}
    fallback_uses=0
    def guarded_render(report):
        body=original_render(report).encode()
        # Validation invokes original render to avoid recursion.
        if report.get('revision')==3:
            mod.render_markdown=original_render
            try:validate_new(mod,report,body)
            finally:mod.render_markdown=guarded_render
            proof['native_body_preflight']=sender.preflight(body)
        return body.decode()
    def scoped_ready(target,target_end):
        nonlocal fallback_uses
        ready=original_ready(target,target_end)
        if ready is not None:return ready
        if Path(target)!=folder or target_end!=end:return None
        fallback_uses+=1
        return historical_pair(root,plan,old,dimensions)
    @contextlib.contextmanager
    def owned_lock(path):
        if Path(path) in (folder/'generation.lock',folder/'delivery.lock'):yield
        else:
            with original_locked(path):yield
    try:
        if not apply:
            proof['send_state']=no_send_intent(folder)
            prior=historical_pair(root,plan,old,dimensions)
            now=datetime.now(timezone.utc)
            snapshot=mod.collect_snapshot(root,window_end=end,observed_at=now)
            report=mod.project_report(snapshot,as_of=now,generated_at=now,revision=3)
            report.update(seal=prior[0]['seal'],supersedes_revision=2,
                delivery_migration={'first_active_window_end':mod.iso(mod.FIRST_ACTIVE_END),
                 'mode':'ACTIVE_WINDOW','legacy_receipt_imported':False})
            body=original_render(report).encode();validate_new(mod,report,body)
            proof.update(status='PREVIEW_ONLY_NO_REPORT_WRITE',native_body_preflight=sender.preflight(body),
                         body_sha256=sha(body),characters=len(body.decode()))
            return proof
        # Existing producer locks remain held across validation, native collection,
        # publication and cold verification. Nested producer calls reuse these locks.
        with original_locked(folder/'generation.lock'),original_locked(folder/'delivery.lock'):
            proof['send_state']=no_send_intent(folder);history(root,plan)
            ready=original_ready(folder,end)
            if ready is not None and ready[0].get('revision')==3:
                validate_new(mod,ready[0],ready[1])
                proof.update(status='REVISION_THREE_ALREADY_READY_NO_REGEN',body_sha256=sha(ready[1]))
                return proof
            historical_pair(root,plan,old,dimensions)
            expected={'0001.json','0001.md','0002.json','0002.md'}
            if set(p.name for p in (folder/'revisions').iterdir())!=expected:raise ValueError('PARTIAL_OR_FOREIGN_REVISION')
            mod.read_ready,mod.locked,mod.render_markdown=scoped_ready,owned_lock,guarded_render
            report=mod.generate(root,end=end,revise=True,existing_only=True,if_changed=False,publish_compat=False)
            mod.read_ready,mod.locked,mod.render_markdown=originals
            history(root,plan)
            cold=load(root/'10_scripts/operating_report.py','_cold_report_'+uuid.uuid4().hex)
            ready=cold.read_ready(folder,end)
            if ready is None:raise ValueError('SUCCESSOR_COLD_READ_READY_FAILED')
            if ready[0]!=json.loads(mod.json_bytes(report)):raise ValueError('SUCCESSOR_SERIALIZED_IDENTITY')
            validate_new(cold,ready[0],ready[1])
            proof.update(status='APPENDED_REVISION_THREE_COLD_READY_NOT_SENT',fallback_uses=fallback_uses,
                cold_read_ready=True,json_sha256=ready[2]['json']['sha256'],body_sha256=ready[2]['md']['sha256'],
                characters=len(ready[1].decode()),pointer_sha256=sha((folder/'current.json').read_bytes()),
                original_history_preserved=True,successor_schema=ready[0]['schema_version'])
            return proof
    finally:mod.read_ready,mod.locked,mod.render_markdown=originals

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle',type=Path,required=True)
    parser.add_argument('--mode',choices=['preview','append'],required=True)
    args=parser.parse_args();bundle=args.bundle.resolve()
    bundle.relative_to(ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01/report-boundary-r2')
    if socket.gethostname()!='cloud-hub-01':raise ValueError('HOST_IDENTITY')
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for key,value in {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}.items():
        with opener.open('http://100.100.100.200/latest/meta-data/'+key,timeout=3) as r:
            if r.read(512).decode().strip()!=value:raise ValueError('TARGET_IDENTITY')
    plan=json.loads((bundle/'plan.json').read_bytes());checked(ROOT,plan['root_pointer'])
    for ref in plan['runtime_sources']:checked(ROOT,ref)
    checked(bundle,plan['historical_renderer'])
    sys.dont_write_bytecode=True;sys.path.insert(0,str(ROOT/'10_scripts'))
    import reporting_dimensions as dimensions
    mod=load(ROOT/'10_scripts/operating_report.py','_native_report_r2')
    old=load(bundle/plan['historical_renderer']['path'],'_old_report_r2')
    try:
        receipt=migrate(ROOT,plan,mod,old,dimensions,mod.native_sender(ROOT),apply=args.mode=='append')
    except Exception as exc:
        receipt={'status':'FAILED_RECONCILE_NO_AUTOMATIC_RETRY','mode':args.mode,'sent':False,
                 'error_type':type(exc).__name__,'partial_publication_possible':args.mode=='append'}
        if str(exc) and all(c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_' for c in str(exc)):
            receipt['error_code']=str(exc)
    out=bundle/'receipts';out.mkdir(exist_ok=True)
    path=out/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex[:8]+'.json')
    with path.open('xb') as stream:stream.write((json.dumps(receipt,indent=2)+'\n').encode())
    print(json.dumps({'receipt_path':str(path),**receipt}))

if __name__=='__main__':main()
