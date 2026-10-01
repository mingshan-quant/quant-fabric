"""Bounded metadata/query-plan inspection only; never select payload_json."""
import json
from capture import context, save

CODE = r'''
import datetime,importlib.util,json,sqlite3,time
from pathlib import Path
R=Path('/opt/quant-fabric');started=time.monotonic()
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=2)
c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
c.set_progress_handler(lambda:int(time.monotonic()-started>60),1000)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'queries':{},
 'ijson_available':importlib.util.find_spec('ijson') is not None,
 'related_sources':[p.name for p in (R/'10_scripts').glob('*canonical*.py')]}
queries={
 'command_id_sample':("SELECT command_id FROM commands ORDER BY command_id LIMIT 16",()),
 'command_type_counts':("SELECT command_type,COUNT(*) FROM commands GROUP BY command_type",()),
 'commit_count':("SELECT COUNT(*),MIN(commit_seq),MAX(commit_seq) FROM commits",()),
 'table_sizes':("SELECT name,COUNT(*),SUM(pgsize),SUM(payload) FROM dbstat WHERE name IN ('commands','outbox','commits','sqlite_autoindex_commands_1','sqlite_autoindex_outbox_2') GROUP BY name",()),
 'commands_original_plan':("EXPLAIN QUERY PLAN SELECT command_id,created_at,status FROM commands WHERE command_type='task_result_acceptance' AND created_at>=? AND created_at<? ORDER BY created_at",('2026-09-17T22:00:00+00:00','2026-09-18T22:00:00+00:00')),
 'task_metadata_plan':("EXPLAIN QUERY PLAN SELECT json_extract(payload_json,'$.task_id'),json_extract(payload_json,'$.task_type') FROM outbox WHERE ledger_path LIKE '%tasks.jsonl' AND json_extract(payload_json,'$.task_id') IN (?)",('metadata-plan-only',)),
}
for name,(sql,args) in queries.items():
 t=time.monotonic()
 try:out['queries'][name]={'rows':c.execute(sql,args).fetchall()}
 except sqlite3.Error as e:out['queries'][name]={'error_class':type(e).__name__,'error':str(e)}
 out['queries'][name]['elapsed_ms']=round((time.monotonic()-t)*1000,3)
c.close();print(json.dumps(out))
'''

if __name__ == '__main__':
    result = context.run(CODE, 90)
    save('metadata-probe.json', result)
    print(json.dumps(result, indent=2))
