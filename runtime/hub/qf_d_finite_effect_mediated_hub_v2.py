"""Actual current canonical execution source for the finite mediated realm.

Only the existing node-bound original Worker claim and registered effect
promises are joined. Historical storage/quarantine is not discharged; no
whole-volume writer absence or all-external-pending claim is exported.
"""
from copy import deepcopy
from datetime import datetime, timezone
import fcntl
from pathlib import Path
import sqlite3
import time
import hashlib
import sys
from types import CodeType,FunctionType

import qf_d_finite_effect_protocol_v2 as p
import qf_d_finite_effect_hub_v2 as hub

SCHEMA='original_D_current_mediated_commitments_v2'
MAX_SECONDS=12.0
CODES=frozenset(('MEDIATED_VIEW_BOUND','MEDIATED_STATE_BOUND','CURRENT_ACTIVE_ROW_UNPROVEN',
    'OTHER_CURRENT_CLAIM_UNPROVEN','REGISTERED_CURRENT_EFFECT_UNPROVEN',
    'CURRENT_CANONICAL_FENCE_CHANGED','CURRENT_MEDIATED_PROJECTION_PENDING','MEDIATED_LOADED_SOURCE_CHANGED'))


def need(ok,code):
    if not ok:raise ValueError('D_mediated:'+code)


def module_identity():
    values={}
    for module in (p,hub,sys.modules[__name__]):
        path=Path(module.__file__).absolute()
        need(path.resolve()==path and path.stat().st_nlink==1 and path.stat().st_size<=131072,
             'MEDIATED_LOADED_SOURCE_CHANGED')
        raw=path.read_bytes();compiled=compile(raw,str(path),'exec',dont_inherit=True)
        functions={c.co_name:c for c in compiled.co_consts if type(c) is CodeType}
        for name,fn in vars(module).items():
            if type(fn) is FunctionType and fn.__module__==module.__name__:
                need(fn.__globals__ is vars(module) and fn.__code__==functions.get(name),
                     'MEDIATED_LOADED_SOURCE_CHANGED')
        values[module.__name__]=hashlib.sha256(raw).hexdigest()
    return values


def current(states,request,node,at):
    """An expired/stale row is history, not a new numeric zero reservation."""
    need(type(states) is dict and len(states)<=p.MAX_STATES,'MEDIATED_STATE_BOUND')
    task=states.get(request['task_id'])
    p.fence(task,request,node,at)
    retained={};expired=0;foreign_generation=0;inactive=0
    for key,row in states.items():
        need(type(row) is dict,'CURRENT_ACTIVE_ROW_UNPROVEN')
        if row.get('status') not in ('claimed','running') or row.get('claimed_by')!=request['node_id']:
            # These rows are NOT assigned P=0 and no old reservation is released.
            # Physical storage obligations are an independent stock/day input.
            inactive+=1
            continue
        if row.get('worker_generation')!=request['worker_generation']:
            foreign_generation+=1
            continue
        # A same-generation active-looking row with no fence/expiry is unknown.
        need(row.get('lease_fencing_required') is True and p.sha(row.get('lease_token_sha256'))
            and type(row.get('lease_expires_at')) is str,'CURRENT_ACTIVE_ROW_UNPROVEN')
        if p.instant(row['lease_expires_at'])<=p.instant(at):
            expired+=1
            continue
        retained[key]=row
    need(set(retained)=={request['task_id']} and retained[request['task_id']]==task,
         'OTHER_CURRENT_CLAIM_UNPROVEN')
    return dict(current_claim_source_complete=True,current_executable_claim_count=1,
        current_claim_sha256=p.digest(task),same_generation_expired_claim_rows=expired,
        previous_generation_claim_rows=foreign_generation,other_lifecycle_rows=inactive,
        previous_generation_execution_authority=False,expired_claim_execution_authority=False,
        historical_storage_obligations='UNKNOWN_RETAINED',task_status_is_not_storage_release=True)


def handle(namespace,request):
    stage='SOURCE';started=time.monotonic()
    def bound():need(0<=time.monotonic()-started<=MAX_SECONDS,'MEDIATED_VIEW_BOUND')
    try:
        own=hub.source(namespace);sources=module_identity();p.binding(request);bound()
        root,ledger=namespace['PROJECT_ROOT'],namespace['TASKS_LEDGER']
        path=namespace['TASK_CLAIM_LOCK']
        p.need(path.resolve()==path and path.stat().st_nlink==1,'ORIGINAL_CLAIM_LOCK')
        with path.open('rb') as lock:
            # Only acquire the same original lock; never repeat the business read.
            while True:
                bound()
                try:
                    fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    remaining=MAX_SECONDS-(time.monotonic()-started)
                    need(0<remaining<=MAX_SECONDS,'MEDIATED_VIEW_BOUND')
                    time.sleep(min(0.02,remaining))
            bound()
            stage='CURRENT_ORIGINAL_VIEW'
            states=namespace['latest_task_states']()
            node=namespace['latest_node_state']().get(request['node_id'])
            at=datetime.now(timezone.utc).isoformat()
            view=current(states,request,node,at);bound()
            database=Path(root)/'14_ledgers/v8_canonical_core.sqlite3'
            p.need(database.resolve()==database and database.stat().st_nlink==1,'ORIGINAL_DATABASE_IDENTITY')
            stage='ACCEPTED_CANONICAL_CLAIM'
            connection=sqlite3.connect(database.as_uri()+'?mode=ro',uri=True,timeout=.05,isolation_level=None)
            try:
                connection.execute('PRAGMA query_only=ON');connection.execute('PRAGMA mmap_size=0')
                connection.execute('PRAGMA cache_size=-2048');connection.execute('BEGIN')
                need(not hub.pending(connection,ledger),'CURRENT_MEDIATED_PROJECTION_PENDING')
                accepted=hub.actual_claim(connection,ledger,request['task_id'])
                normalize=lambda v:{k:x for k,x in v.items() if not k.startswith('_v8_')}
                need(normalize(accepted)==normalize(states[request['task_id']]),'CURRENT_CANONICAL_FENCE_CHANGED')
                registered=hub.registered_from_connection(connection,ledger)
            finally:connection.close()
            bound()
            record=p.reconcile_fence(registered.get(request['task_id']),request)
            component=p.project(registered,volume_id=request['volume_id'],project_id=request['project_id'],
                                excluding_effect_id=record['effect_id'])
            need(record['effect_kind']==p.BOOTSTRAP_MODE,'REGISTERED_CURRENT_EFFECT_UNPROVEN')
            result=dict(schema=SCHEMA,status='CURRENT_MEDIATED_SOURCE_ONLY',binding=p.binding(request),
                current=view,registered_component=component,registered_effect=record,
                receiver_source_sha256=own,producer_sources_sha256=sources,observed_at=at,lease_expires_at=accepted['lease_expires_at'],
                full_external_pending_coverage=False,legacy_storage_obligations='UNKNOWN_RETAINED',
                historical_charge_released=False,execution_eligible=False,new_grant=False,
                canonical_write=False,automatic_retry=False)
            p.encoded(result)
            # All source/native/query/JSON/close work precedes this final clock.
            need(hub.source(namespace)==own and module_identity()==sources,'CURRENT_CANONICAL_FENCE_CHANGED')
            node=namespace['latest_node_state']().get(request['node_id'])
            p.fence(accepted,request,node,datetime.now(timezone.utc).isoformat())
            now=datetime.now(timezone.utc)
            p.need(now<p.instant(accepted['lease_expires_at']) and
                0<=(now-p.instant(node['timestamp'])).total_seconds()<=90,'LEASE_EXPIRED')
            result['observed_at']=now.isoformat()
            bound()
            return result
    except (ValueError,OSError,KeyError,TypeError,AttributeError,sqlite3.Error) as error:
        raw=error.args[0] if type(error) is ValueError and len(error.args)==1 else None
        code=raw[11:] if type(raw) is str and raw.startswith('D_mediated:') else None
        if code not in CODES:code=p.safe_code(raw)
        return dict(schema=SCHEMA,status='UNKNOWN_NO_WRITE_NO_RETRY',stage=stage,predicate=code,
            raw_error_exported=False,full_external_pending_coverage=False,
            legacy_storage_obligations='UNKNOWN_RETAINED',historical_charge_released=False,
            external_pending_growth_bytes=None,external_pending_peak_bytes=None,
            canonical_write=False,automatic_retry=False,execution_eligible=False,new_grant=False)
