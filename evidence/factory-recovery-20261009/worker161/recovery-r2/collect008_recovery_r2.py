"""Read only fixed008 canonical rows and hash-bound small evidence. No dispatch."""
import argparse
import json
import os
import stat
from pathlib import Path
import sys
sys.dont_write_bytecode=True
import recovery008_r2 as recovery
c, _original = recovery.dependencies()
HERE = Path(__file__).resolve().parent

def selected_rows(db, floor, end):
    c.need(type(floor) is int and type(end) is int and 0<floor<=end and end-floor<=20000,'bounded_commit_range_required')
    query="""SELECT outbox_id,commit_seq,ordinal,ledger_path,payload_sha256,payload_json,projected_at
             FROM outbox WHERE commit_seq BETWEEN ? AND ? AND payload_json LIKE ?
             ORDER BY commit_seq,ordinal"""
    rows=[]; total=0
    for r in db.execute(query,(floor,end,'%'+c.TASK+'%')):
        raw=r['payload_json']
        c.need(isinstance(raw,str) and len(raw.encode())<=2*1024*1024,'row_budget_exceeded')
        d=json.loads(raw)
        if d.get('task_id')!=c.TASK: continue
        total+=len(raw.encode())
        c.need(total<=8*1024*1024 and len(rows)<256,'fixed008_evidence_budget_exceeded')
        row=dict(r)
        row.update(payload=d,projection_sha256=c.sha(raw.encode()),declared_payload_sha256=r['payload_sha256'],
                   declared_digest_reconstruction='NOT_ATTEMPTED_OVERWRITTEN_V8_METADATA_NOT_REVERSIBLE')
        rows.append(row)
    return rows

def first_ingestion(db, rows):
    for row in rows:
        d=row['payload']
        if (row['ledger_path']==str(c.ROOT/'14_ledgers/tasks.jsonl') and d.get('status')=='pending'
            and d.get('task_type')=='worker_system_observability' and d.get('target_node')=='local-01'
            and d.get('require_worker_version')=='1.1.23.161' and d.get('params',{}).get('maintenance_contract')==c.CONTRACT):
            commit=db.execute('SELECT commit_seq,command_id,commit_sha256,created_at FROM commits WHERE commit_seq=?',(row['commit_seq'],)).fetchone()
            c.need(commit and commit['command_id'].startswith('task_ingestion:'),'not_ingestion_transaction')
            return dict(commit)
    return None

def read_small_report(path, digest, size):
    # Read at most the already reserved bytes; never use a limit+1 probe.
    before = path.lstat()
    c.need(stat.S_ISREG(before.st_mode) and not path.is_symlink() and before.st_nlink == 1,
           'plain_single_link_required')
    c.need(before.st_size == size, 'evidence_size_mismatch')
    fd = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb', buffering=0) as stream:
        opened = os.fstat(stream.fileno())
        c.need(stat.S_ISREG(opened.st_mode) and opened.st_nlink == 1 and
               (opened.st_dev, opened.st_ino, opened.st_size) ==
               (before.st_dev, before.st_ino, size), 'evidence_changed_before_read')
        raw = stream.read(size)
        after = os.fstat(stream.fileno())
        c.need((after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns, after.st_nlink) ==
               (opened.st_dev, opened.st_ino, size, opened.st_mtime_ns, opened.st_ctime_ns, 1),
               'evidence_changed_during_read')
    c.need(len(raw) == size, 'evidence_size_mismatch')
    c.need(c.sha(raw) == digest, 'identity_mismatch:' + path.name)
    return raw

def evidence(rows):
    items=[]; seen=set(); total=0
    for row in rows:
        d=row['payload']
        if row['ledger_path']!=str(c.ROOT/'14_ledgers/evidence_index.jsonl'): continue
        name=d.get('stored_as')
        if not name: continue
        c.need(isinstance(name,str) and Path(name).name==name and '/' not in name and '\\' not in name
               and name not in ('.','..') and name.endswith('.json'),'unsafe_evidence_name')
        digest=c.digest(d.get('content_sha256'))
        key=(name,digest)
        if key in seen: continue
        seen.add(key)
        item={'stored_as':name,'declared_sha256':digest,'index_commit':row['commit_seq']}
        try:
            c.need(len(items)<16, 'small_report_budget_exceeded')
            size=d.get('size_bytes')
            c.need(type(size) is int and 0<=size<=2*1024*1024, 'evidence_size_invalid')
            c.need(size<=4*1024*1024-total, 'small_report_budget_exceeded')
            directory=c.ROOT/'03_evidence/inbox'
            path=directory/name
            c.need(path.resolve().parent==directory.resolve(),'evidence_path_escape')
            # Failed hash/parse attempts also retain their reservation.
            total+=size
            raw=read_small_report(path,digest,size)
            c.need(len(raw)==d.get('size_bytes'),'evidence_size_mismatch')
            parsed=json.loads(raw)
            c.need(parsed.get('task_id')==c.TASK,'report_task_mismatch')
            item.update(readback='MATCHED',bytes=len(raw),raw_utf8=raw.decode('utf-8'),payload=parsed)
        except Exception as exc:
            item.update(readback='UNAVAILABLE_OR_MISMATCH',error_type=type(exc).__name__,error=str(exc)[:200])
        items.append(item)
    return items

def collect(intent_sha, reconcile=False):
    c.need(HERE == c.BASE.parent/'worker161-repo-delivery/dryrun008-recovery-r2','run_only_in_fixed_hub_candidate_directory')
    intent_raw=c.pinned(HERE/'ingest-008-r2.intent.json',intent_sha)
    intent=json.loads(intent_raw)
    c.need(intent.get('task_id')==c.TASK and intent.get('mode')=='ingest' and intent.get('contract')==c.CONTRACT,'fixed008_ingest_intent_required')
    bindings=intent.get('bindings',{})
    c.need(intent.get('schema')=='fixed008_pool_convergence_r2' and
           bindings.get('attempt')=='pool-convergence-r2','r2_intent_required')
    c.need(bindings.get('recovery_collector_sha256')==c.sha(c.read(Path(__file__))) and
           bindings.get('recovery_runner_sha256')==c.sha(c.read(HERE/'recovery008_r2.py')),
           'r2_code_identity_mismatch')
    review=json.loads(c.pinned(HERE/'recovery-review.json',c.digest(bindings.get('recovery_review_sha256'))))
    c.need(review.get('verdict')=='QUALIFIED_EXACT008_POOL_CONVERGENCE_R2' and
           review.get('blocking_findings')==[] and
           review.get('reviewer_thread_id') and review['reviewer_thread_id']!=c.BUILDER,
           'r2_independent_review_required')
    c.need(bindings.get('input_sha256')==c.INPUT_SHA and bindings.get('package_sha256')==c.PACKAGE_SHA
           and bindings.get('source_sha256')==c.SOURCE_SHA and bindings.get('manifest_sha256')==c.MANIFEST_SHA
           and bindings.get('pins')==c.PINS,'intent_identity_mismatch')
    result_path=HERE/'ingest-008-r2.result.json'
    result=None
    if result_path.exists():
        result=json.loads(c.read(result_path))
        c.need(result.get('intent_sha256')==intent_sha and result.get('bindings')==bindings,'result_intent_mismatch')
    confirmed=bool(result and result.get('qualified') is True and result.get('complete') is True)
    c.need(confirmed or reconcile,'unknown_requires_readonly_reconcile_flag')
    floor=result['canonical_commit'] if confirmed else intent['pre_call_canonical_ceiling']+1
    db=c.database()
    try:
        end=c.ceiling(db)
        rows=selected_rows(db,floor,end) if end>=floor else []
        commit=first_ingestion(db,rows)
        if confirmed:
            c.need(commit is not None and commit['commit_seq']==floor,'confirmed_commit_missing_fixed008')
            expected=result['manifest']['canonical_transaction']
            c.need(commit['commit_sha256']==expected['commit_sha256'] and commit['command_id']==expected['command_id'],'actual_commit_identity_mismatch')
        if commit:
            rows=[r for r in rows if r['commit_seq']>=commit['commit_seq']]
    finally: db.close()
    reports=evidence(rows)
    report={'schema':'fixed008_r2_native_capture_v1','observed_utc':c.utc(),'task_id':c.TASK,'contract':c.CONTRACT,
            'intent_sha256':intent_sha,'bindings':bindings,'requested_read_floor':floor,'maximum_commit':end,
            'actual_ingest_commit':commit,'rows':rows,'small_evidence_reports':reports,
            'reconciliation':('EXACT008_INGEST_FOUND' if commit else 'NOT_FOUND_IN_BOUNDED_RANGE_NOT_PROOF_OF_NO_EFFECT'),
            'no_redispatch_authorized':True,'job_terminal_is_not_internal_preflight_success':True,
            'long_diagnostics':'Raw UTF-8 reports and projection bytes preserved; no LONG/HRESULT reinterpretation',
            'production_writes':False,'new_tasks':0}
    node=json.loads(c.read(c.ROOT/'14_ledgers/latest_node_state.json')).get('workers',{}).get('local-01',{})
    report['worker_observation']={k:node.get(k) for k in ('timestamp','last_seen','worker_version','package_hash',
        'runtime_source_hash','runtime_instance_id','worker_generation','current_task','current_claim_id','startup_owner','runtime_pid')}
    start=commit['commit_seq'] if commit else floor
    target=HERE/('NATIVE008-R2-'+str(start)+'-'+str(end)+'.json')
    raw=c.encode(report)
    if target.exists():
        print(json.dumps({'state':'EXISTING_CAPTURE_PRESERVED','file':target.name,'sha256':c.sha(c.read(target,20*1024*1024)),
                          'no_redispatch':True}))
        return
    c.exclusive(target,raw)
    print(json.dumps({'state':report['reconciliation'],'file':target.name,'sha256':c.sha(raw),
                      'actual_ingest_commit':start if commit else None,'rows':len(rows),
                      'reports':len(reports),'no_redispatch':True}))
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--intent-sha256',required=True)
    p.add_argument('--reconcile-unknown',action='store_true')
    a=p.parse_args()
    collect(c.digest(a.intent_sha256),a.reconcile_unknown)
if __name__=='__main__': main()
