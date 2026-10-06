"""Selected original native Kanban functions on disposable SQLite only.

This verifies persistence state/CAS, not installed CLI qualification, business
submission, model startup or Hermes decisions. No dispatcher is imported.
"""
import ast
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Optional, Iterable

ROOT=Path(__file__).resolve().parent

def selected(path,pin,names,ns):
    raw=path.read_bytes();assert hashlib.sha256(raw).hexdigest()==pin
    tree=ast.parse(raw);nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
    assert {n.name for n in nodes}==set(names)
    closure=ast.Module(body=nodes,type_ignores=[])
    exec(compile(closure,str(path),'exec'),ns)
    return dict(source_sha256=pin,function_ast_sha256=hashlib.sha256(ast.dump(closure,include_attributes=False).encode()).hexdigest(),functions=sorted(names))

def main():
    c=sqlite3.connect(':memory:');c.row_factory=sqlite3.Row
    c.executescript('''
    CREATE TABLE tasks(id TEXT PRIMARY KEY,status TEXT,tenant TEXT,consecutive_failures INTEGER DEFAULT 0,max_retries INTEGER,claim_lock TEXT,claim_expires INTEGER,started_at INTEGER,assignee TEXT,max_runtime_seconds INTEGER,current_step_key TEXT,current_run_id INTEGER);
    CREATE TABLE task_events(id INTEGER PRIMARY KEY,task_id TEXT,kind TEXT,payload TEXT,run_id INTEGER);
    CREATE TABLE task_links(parent_id TEXT,child_id TEXT);
    CREATE TABLE task_runs(id INTEGER PRIMARY KEY,task_id TEXT,profile TEXT,step_key TEXT,status TEXT,claim_lock TEXT,claim_expires INTEGER,max_runtime_seconds INTEGER,started_at INTEGER);
    ''')
    @contextmanager
    def transaction(conn):
        conn.commit();conn.execute('BEGIN IMMEDIATE')
        try:yield;conn.commit()
        except BaseException:conn.rollback();raise
    def append(conn,task_id,kind,payload=None,run_id=None):
        conn.execute('INSERT INTO task_events(task_id,kind,payload,run_id) VALUES (?,?,?,?)',(task_id,kind,json.dumps(payload or {}),run_id))
    env=dict(sqlite3=sqlite3,Optional=Optional,Iterable=Iterable,write_txn=transaction,DEFAULT_FAILURE_LIMIT=3,
        _append_event=append,_json_dict=lambda s:json.loads(s or '{}'))
    receipts=[]
    receipts.append(selected(ROOT/'native-source/hermes_cli/kanban_db_graph.py',
        'b3aada2c8ec77fa0b4bcdcd6be084e2e91b9c9d57c68f7200b872232b94360ed',{'initial_task_state'},env))
    receipts.append(selected(ROOT/'native-source/hermes_cli/kanban_db.py',
        'b51a4ea1d2fe614f9c69c79e8c9a5345e711b2f1171916840a4ada5edb106edf',
        {'_has_sticky_block','recompute_ready','_resume_status_from_events','_claim_and_open_run'},env))
    results=[]
    status,tenant=env['initial_task_state'](c,(),'blocked',False,None)
    assert status=='blocked';results.append(dict(case='original_initial_block',status='PASS'))
    # Same native create_task blocked event shape. No task create admission claimed.
    c.execute("INSERT INTO tasks(id,status,max_retries) VALUES ('fixture',?,1)",(status,))
    append(c,'fixture','blocked',dict(reason='initial_status',status='blocked',actor='SYNTHETIC_TEST'))
    for _ in range(3):assert env['recompute_ready'](c)==0
    assert c.execute("SELECT status FROM tasks WHERE id='fixture'").fetchone()[0]=='blocked'
    results.append(dict(case='recompute_preserves_sticky_block_three_replays',status='PASS'))
    with transaction(c):assert env['_claim_and_open_run'](c,'fixture','ready','test-owner',100,1) is None
    assert c.execute('SELECT COUNT(*) FROM task_runs').fetchone()[0]==0
    results.append(dict(case='blocked_not_claimable_no_run',status='PASS'))
    c.execute("INSERT INTO tasks(id,status,max_runtime_seconds) VALUES ('ready-fixture','ready',150)")
    with transaction(c):assert env['_claim_and_open_run'](c,'ready-fixture','ready','fixture-owner',100,1)==1
    with transaction(c):assert env['_claim_and_open_run'](c,'ready-fixture','ready','fixture-other',100,2) is None
    assert c.execute('SELECT COUNT(*) FROM task_runs').fetchone()[0]==1
    results.append(dict(case='original_claim_CAS_replay_no_second_run',status='PASS'))
    # No original CLI, dispatcher, AIAgent or Provider imports. All DB is synthetic.
    out=dict(schema='quant-fabric/native-task-boundary-verification/1',status='PASS_LIMITED',
        cases=results,source_functions=receipts,sqlite='SYNTHETIC_IN_MEMORY',
        dependency_stubs=['write_txn BEGIN IMMEDIATE fixture','event insertion fixture','JSON parser fixture'],
        installed_cli_executed=False,business_submitted=False,hermes_decision=False,provider_calls=0)
    (ROOT/'native-mechanism-verification.json').write_text(json.dumps(out,indent=2)+'\n')
    print(json.dumps(dict(status=out['status'],cases=len(results),business_submitted=False)))

if __name__=='__main__':main()
