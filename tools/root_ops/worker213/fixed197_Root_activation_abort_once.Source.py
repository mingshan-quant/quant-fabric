"""Fixed Root-local 197 disposition only; no Worker/HTTP/general command entry.

The future protected approval is not present in this Source candidate. A real
213 immutable identity/current manifest and Main's <=1800s decision are required.
preflight is read-only; execute uses the existing claim lock and original V8.
"""
from pathlib import Path
from datetime import datetime, timezone
import ast, fcntl, hashlib, json, os, re, sqlite3, stat, sys, urllib.request

ROOT = Path('/opt/quant-fabric')
API = ROOT/'06_services/cloud-hub-api/main.py'
API_SHA256 = 'f06595d25f3e1120297629bbae5d63cc1a992bfea1f3627f14aaeb8e210f2456'
API_BYTES = 277265
KERNEL = ROOT/'10_scripts/v8_canonical_kernel.py'
KERNEL_SHA256 = '20ae057b03146f5b00bf870acd3a7e87dd048faacb48ba5def4a84725c67fb97'
KERNEL_BYTES = 16604
TASK197 = 'worker-self-update-local-01-001-197'
TASK198 = 'worker-self-update-local-01-001-198'
RESULT197 = 'result:84be60c8202fd6514b85647d3bc3e41009e6b0ff73fcd705103dc5acb03e14b2'
PACKAGE_LEDGER = ROOT/'14_ledgers/root_package_events.jsonl'
DATABASE = ROOT/'14_ledgers/v8_canonical_core.sqlite3'
LOCK = ROOT/'14_ledgers/task_claim.lock'


def need(value, reason):
    if not value:
        raise ValueError('fixed197_operator:'+reason)


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def read_source(path, size, expected):
    need(path.resolve(strict=True) == path, 'SOURCE_ALIAS')
    fd = os.open(path, os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        before = os.fstat(fd)
        need(stat.S_ISREG(before.st_mode) and before.st_uid == 0 and before.st_nlink == 1
             and not before.st_mode & 0o022 and before.st_size == size, 'SOURCE_PROTECTION')
        raw = b''
        while len(raw) <= size:
            block = os.read(fd, min(65536,size+1-len(raw)))
            if not block:
                break
            raw += block
        after = os.fstat(fd)
        identity = lambda s:(s.st_dev,s.st_ino,s.st_mode,s.st_uid,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
        need(identity(before) == identity(after) == identity(path.lstat())
             and len(raw) == size and hashlib.sha256(raw).hexdigest() == expected, 'SOURCE_CHANGED_OR_WHOLE')
        return raw
    finally:
        os.close(fd)


def original_package_rows(path, limit=0):
    need(path == PACKAGE_LEDGER and limit == 0, 'FIXED_PACKAGE_LEDGER_ONLY')
    if not path.exists():
        return []
    need(path.resolve(strict=True) == path and stat.S_ISREG(path.lstat().st_mode),'PACKAGE_LEDGER_ALIAS')
    rows=[]
    with path.open('rb') as handle:
        for raw in handle:
            need(len(raw) <= 65536, 'PACKAGE_ROW_BOUND')
            if raw.strip():
                value=json.loads(raw)
                need(type(value) is dict,'PACKAGE_ROW_SHAPE')
                rows.append(value)
    return rows


def snapshot(connection):
    """Read the fixed original objects from one canonical acceptance snapshot."""
    def one(ledger, key, value):
        need((ledger,key,value) in {
            ('tasks.jsonl','task_id',TASK197),('tasks.jsonl','task_id',TASK198),
            ('results.jsonl','result_id',RESULT197)},'FIXED_CANONICAL_OBJECT')
        row=connection.execute('SELECT o.payload_json,o.payload_sha256,o.ordinal,c.status,c.command_id,'
            'c.payload_json AS command_json,c.payload_sha256 AS command_hash,k.commit_seq,k.commit_sha256 FROM outbox o '
            'JOIN commits k USING(commit_seq) JOIN commands c USING(command_id) '
            'WHERE o.ledger_path=? AND json_extract(o.payload_json,?)=? '
            'ORDER BY o.commit_seq DESC,o.ordinal DESC LIMIT 1',
            (str(ROOT/'14_ledgers'/ledger),'$.'+key,value)).fetchone()
        if row is None:
            return {}
        need(row['status'] in {'accepted','projected'},'OBJECT_NOT_ACCEPTED')
        result=json.loads(row['payload_json'])
        document=json.loads(row['command_json'])
        need(row['command_json']==encoded(document)
             and hashlib.sha256(row['command_json'].encode()).hexdigest()==row['command_hash'],'OBJECT_COMMAND_HASH')
        projection=document['projections'][row['ordinal']]
        original=projection['record']
        need(projection['ledger_path']==str(ROOT/'14_ledgers'/ledger)
             and hashlib.sha256(encoded(original).encode()).hexdigest()==row['payload_sha256']==projection['payload_sha256'],
             'OBJECT_HASH')
        expected=dict(original,_v8_command_id=row['command_id'],_v8_commit_seq=row['commit_seq'],
            _v8_commit_sha256=row['commit_sha256'],_v8_projection_ordinal=row['ordinal'],
            _v8_payload_sha256=row['payload_sha256'],_v8_writer_epoch=result.get('_v8_writer_epoch'))
        need(encoded(expected)==row['payload_json'],'OBJECT_PROJECTED_BINDING')
        need(type(result.get('_v8_writer_epoch'))is str and re.fullmatch(r'[0-9a-f]{32}',result['_v8_writer_epoch'])
             and hashlib.sha256(encoded({'command_id':row['command_id'],'payload_sha256':row['command_hash'],
                                        'writer_epoch':result['_v8_writer_epoch']}).encode()).hexdigest()==row['commit_sha256'],
             'OBJECT_COMMIT_HASH')
        return result
    result={name:one(*spec)for name,spec in {
        'task':('tasks.jsonl','task_id',TASK197),'duplicate':('tasks.jsonl','task_id',TASK198),
        'result':('results.jsonl','result_id',RESULT197)}.items()}
    has_result=connection.execute('SELECT 1 FROM outbox o JOIN commits k USING(commit_seq) '
        'JOIN commands c USING(command_id) WHERE o.ledger_path=? AND '
        "json_extract(o.payload_json,'$.task_id')=? AND c.status IN ('accepted','projected') LIMIT 1",
        (str(ROOT/'14_ledgers/results.jsonl'),TASK198)).fetchone()
    result['duplicate_has_result']=has_result is not None
    return result


def connect_readonly():
    need(DATABASE.resolve(strict=True) == DATABASE and stat.S_ISREG(DATABASE.lstat().st_mode),'CANONICAL_DB_ALIAS')
    connection=sqlite3.connect(DATABASE.as_uri()+'?mode=ro',uri=True,timeout=3)
    connection.row_factory=sqlite3.Row
    connection.execute('PRAGMA query_only=ON')
    connection.execute('BEGIN')
    return connection


def api_functions(source, state):
    names={'normalize_worker_version','self_update_task_target','result_details_hash',
        'self_update_activation_kind','self_update_activation_binding','worker_activation_forward_proof',
        'package_activation_canonical_record','fixed197_activation_read_json','fixed197_activation_abort_authority',
        'fixed197_activation_abort_plan','worker_activation_abort_disposition',
        'current_worker_manifest','current_worker_manifest_identity_hash'}
    nodes=[n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name in names]
    need({n.name for n in nodes} == names,'API_FUNCTION_CLOSURE')
    def parse_iso(value):
        if type(value) is not str:
            return None
        try:
            return datetime.fromisoformat(value.replace('Z','+00:00'))
        except ValueError:
            return None
    namespace=dict(Path=Path,datetime=datetime,timezone=timezone,hashlib=hashlib,json=json,os=os,
        re=re,sqlite3=sqlite3,stat=stat,PROJECT_ROOT=ROOT,PACKAGE_DIR=ROOT/'11_packages',
        TASKS_LEDGER=ROOT/'14_ledgers/tasks.jsonl',parse_iso=parse_iso,
        task_latest_result=lambda task_id,task=None:state['result'] if task_id==TASK197 else {},
        read_jsonl=original_package_rows,now_iso=lambda:datetime.now(timezone.utc).isoformat())
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(API)+':fixed197_actual_functions','exec',dont_inherit=True),namespace)
    return namespace


def current_fixed197_plan(functions, state):
    """Only canonical already-superseded198 is an explicit typed no-op."""
    duplicate=state['duplicate']
    if type(duplicate)is not dict or duplicate.get('status')!='superseded':
        return functions['fixed197_activation_abort_plan'](state['task'],duplicate,
            duplicate_has_result=state['duplicate_has_result'])
    task=state['task']
    authority,ref=functions['fixed197_activation_abort_authority'](task)
    binding=functions['self_update_activation_binding'](task)
    need(not functions['worker_activation_forward_proof'](task),'ALREADY_ACTIVATED212')
    need(state['duplicate_has_result']is False,'TERMINAL198_REAL_RESULT_OR_UNKNOWN')
    params=duplicate.get('params')
    complete_target=(type(params)is dict
        and functions['self_update_task_target'](duplicate)==(binding['target_worker_version'],binding['target_package_hash'])
        and params.get('source_hash')==binding['target_source_hash']
        and params.get('manifest_identity_hash')==binding['target_manifest_identity_hash'])
    # The actual latest canonical198 is a minimal tombstone, not a complete
    # old212 task. These are the observed original command/seq/payload identity;
    # snapshot() verifies its original raw command/commit/outbox before here.
    tombstone_hash='f6426c3716b92e627098316c26b668efb65f90c9d274edf6c70676df1b0233af'
    fixed_tombstone=(params is None
        and functions['self_update_task_target'](duplicate)==('','')
        and duplicate.get('task_type')=='worker_self_update'
        and duplicate.get('_v8_command_id')=='implicit:tasks.jsonl:'+tombstone_hash
        and type(duplicate.get('_v8_commit_seq'))is int and duplicate['_v8_commit_seq']==8634
        and duplicate.get('_v8_payload_sha256')==tombstone_hash)
    need(duplicate.get('task_id')==TASK198 and duplicate.get('target_node')=='local-01'
        and type(duplicate.get('task_type'))is str
        and duplicate['task_type'].lower().replace('-','_')=='worker_self_update'
        and (complete_target or fixed_tombstone),'TERMINAL198_EXACT_SAME212_OR_FIXED_TOMBSTONE_REQUIRED')
    absent=lambda key:key not in duplicate or duplicate[key]is None or(type(duplicate[key])is str and duplicate[key]=='')
    need(all(absent(k)for k in('claim_id','claimed_by','worker_generation','result_id',
        'claimed_at','running_at','running_by','lease_token_sha256','lease_expires_at')),
        'TERMINAL198_CLAIM_LEASE_OR_RESULT_ID')
    need(not fixed_tombstone or absent('lease_id'),'FIXED_TOMBSTONE_LEASE_ID')
    need(absent('result_status')or(type(duplicate['result_status'])is str and duplicate['result_status']=='superseded'),
        'TERMINAL198_RESULT_STATUS_MARKER_ONLY')
    need(type(duplicate.get('_v8_command_id'))is str and duplicate['_v8_command_id']
        and type(duplicate.get('_v8_commit_seq'))is int and duplicate['_v8_commit_seq']>0
        and type(duplicate.get('_v8_payload_sha256'))is str
        and re.fullmatch('[0-9a-f]{64}',duplicate['_v8_payload_sha256']),
        'TERMINAL198_CANONICAL_SNAPSHOT_REQUIRED')
    timestamp=functions['now_iso']()
    event={'event':'worker_package_activation_aborted_for_approved_forward_replacement',
        'schema':'fixed197_approved213_activation_abort_receipt_v1',
        'activation_state':'ABORTED_FOR_APPROVED_FORWARD_REPLACEMENT','timestamp':timestamp,
        **binding,'approval_ref':ref,'replacement':authority['replacement'],
        'canonical_manifest_ref':authority['canonical_manifest_ref'],
        'failure_review_ref':authority['failure_review_ref'],
        'replacement_review_ref':authority['replacement_review_ref'],
        'historical_task_status_preserved':'completed','historical_result_or_finance_write':False}
    return {'command_id':'fixed197_approved213_abort:'+ref['sha256'],
        'command_type':'fixed197_approved213_activation_abort','event':event,
        'duplicate_update':None,'approval_ref':ref,'duplicate_terminal_noop':{
            'schema':('canonical198_fixed_superseded_tombstone_explicit_noop_v1'if fixed_tombstone
                else 'canonical198_already_superseded_explicit_noop_v1'),'task_id':TASK198,
            'canonical_command_id':duplicate['_v8_command_id'],
            'canonical_commit_seq':duplicate['_v8_commit_seq'],
            'canonical_payload_sha256':duplicate['_v8_payload_sha256'],
            'observed_status':'superseded','task198_write':False,
            'historical_target_not_present':fixed_tombstone}}


def operate(action, kernel, source):
    need(action in {'preflight','execute'}, 'FIXED_ACTION')
    # No lock creation or projection occurs in preflight.
    need(LOCK.resolve(strict=True) == LOCK and stat.S_ISREG(LOCK.lstat().st_mode),'CLAIM_LOCK_ALIAS')
    with LOCK.open('rb') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX if action=='execute' else fcntl.LOCK_SH)
        if action=='execute':
            kernel['project_pending'](root=ROOT)
        connection=connect_readonly()
        try:
            state=snapshot(connection)
        finally:
            connection.close()
        functions=api_functions(source,state)
        if functions['worker_activation_abort_disposition'](state['task']):
            raise ValueError('fixed197_operator:REPLAY_REFUSED_ALREADY_CANONICAL')
        plan=current_fixed197_plan(functions,state)
        if action=='preflight':
            return {'status':'READ_ONLY_FIXED197_READY_NOT_COMMITTED','command_id':plan['command_id'],
                    'replacement_version':'1.1.23.213','projection_count':1+(plan['duplicate_update'] is not None),
                    'duplicate_terminal_noop':plan.get('duplicate_terminal_noop')}
        before=encoded(state)
        original_authority=plan['approval_ref']
        projections=[(PACKAGE_LEDGER,plan['event'])]
        if plan['duplicate_update'] is not None:
            projections.append((ROOT/'14_ledgers/tasks.jsonl',plan['duplicate_update']))
        def final_check(connection):
            current=snapshot(connection)
            need(encoded(current)==before,'CANONICAL_OBJECTS_CHANGED_BEFORE_COMMIT')
            fresh=api_functions(source,current)
            _,ref=fresh['fixed197_activation_abort_authority'](current['task'])
            need(ref==original_authority,'APPROVAL_CHANGED_BEFORE_COMMIT')
            need(not fresh['worker_activation_forward_proof'](current['task']), 'ACTIVATION212_CHANGED_BEFORE_COMMIT')
        # Original SQLite kernel's atomic accepted command/outbox and projector.
        commit=kernel['submit_command'](plan['command_id'],plan['command_type'],projections,root=ROOT,
            metadata={'node_id':'local-01','task_id':TASK197,'Root_local_admin':True,
                      'approval_sha256':original_authority['sha256'],'historical_status_write':False},
            precommit_check=final_check)
        need(commit['idempotent'] is False,'REPLAY_REFUSED_NO_NEW_SUBMISSION')
        need(bool(functions['worker_activation_abort_disposition'](state['task'])),'CANONICAL_CONSUMPTION_NOT_PROVEN')
        return {'status':'FIXED197_ABORT_ACCEPTED_NOT_ACTIVE_VERIFIED','command_id':commit['command_id'],
            'commit_seq':commit['commit_seq'],'commit_sha256':commit['commit_sha256'],
            'historical197_or_finance_write':False,'projection_count':len(projections),
            'duplicate_terminal_noop':plan.get('duplicate_terminal_noop')}


def main():
    need(os.geteuid()==0 and sys.flags.isolated and sys.flags.no_site and sys.flags.ignore_environment
         and sys.dont_write_bytecode,'ROOT_ISOLATED_REQUIRED')
    need(len(sys.argv)==2 and sys.argv[1] in {'preflight','execute'},'FIXED_ACTION')
    read_source(Path(__file__),Path(__file__).stat().st_size,hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    base='http://100.100.100.200/latest/meta-data/'
    host={k:opener.open(base+k,timeout=3).read(256).decode().strip()for k in ('instance-id','region-id','eipv4')}
    need(host=={'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'},'WRONG_ECS')
    source=read_source(API,API_BYTES,API_SHA256)
    raw=read_source(KERNEL,KERNEL_BYTES,KERNEL_SHA256)
    kernel={'__name__':'_fixed197_original_kernel','__file__':str(KERNEL)}
    exec(compile(raw,str(KERNEL),'exec',dont_inherit=True),kernel)
    result=operate(sys.argv[1],kernel,source)
    print(json.dumps(result,sort_keys=True,allow_nan=False))


if __name__=='__main__':
    main()
