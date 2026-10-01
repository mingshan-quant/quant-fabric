"""One bounded existing-consumer SQL measurement; metadata only, no bodies."""
import json
from capture import context, save

CODE = r'''
import datetime,hashlib,json,sqlite3,time
from pathlib import Path
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'cache_condition':'UNCONTROLLED_ALREADY_OBSERVED_NOT_COLD',
 'scope':'command identity/time/status and task identity/type only; no economic JSON paths'}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=2)
c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
started=time.monotonic();c.set_progress_handler(lambda:int(time.monotonic()-started>50),1000)
start,end='2026-09-17T22:00:00+00:00','2026-09-18T22:00:00+00:00'
original="SELECT command_id,created_at,status FROM commands WHERE command_type='task_result_acceptance' AND created_at>=? AND created_at<? ORDER BY created_at"
alternative="SELECT m.command_id,c.created_at,m.status FROM commits c CROSS JOIN commands m INDEXED BY sqlite_autoindex_commands_1 ON m.command_id=c.command_id WHERE c.created_at>=? AND c.created_at<? AND m.command_type='task_result_acceptance' ORDER BY c.created_at"
def result_meta(rows,elapsed):
 return {'rows':len(rows),'selection_sha256':hashlib.sha256(json.dumps(rows,separators=(',',':')).encode()).hexdigest(),'elapsed_ms':round(elapsed*1000,3)}
try:
 t=time.monotonic();rows=c.execute(original,(start,end)).fetchall();out['commands_original']=result_meta(rows,time.monotonic()-t)
 t=time.monotonic();other=c.execute(alternative,(start,end)).fetchall();out['commit_join_experiment']=result_meta(other,time.monotonic()-t)
 out['same_metadata_for_this_window']=rows==other
 out['commit_join_plan']=c.execute('EXPLAIN QUERY PLAN '+alternative,(start,end)).fetchall()
 ids=set()
 for cid,created,status in rows:
  parts=str(cid).split(':');ids.add(':'.join(parts[2:-2]) if len(parts)>=5 else str(cid))
 if ids:
  marks=','.join('?' for _ in ids)
  sql="SELECT json_extract(payload_json,'$.task_id'),json_extract(payload_json,'$.task_type') FROM outbox WHERE ledger_path LIKE '%tasks.jsonl' AND json_extract(payload_json,'$.task_id') IN ("+marks+")"
  t=time.monotonic();meta=c.execute(sql,tuple(sorted(ids))).fetchall();out['outbox_original']=result_meta(meta,time.monotonic()-t)
 t=time.monotonic()
 invariant=c.execute("SELECT COUNT(*) FROM commands m LEFT JOIN commits c USING(command_id) WHERE c.command_id IS NULL OR c.created_at<>m.created_at").fetchone()[0]
 out['timestamp_or_commit_invariant_violations']={'count':invariant,'elapsed_ms':round((time.monotonic()-t)*1000,3)}
except sqlite3.Error as e:
 out['failure']={'class':type(e).__name__,'message':str(e),'elapsed_ms':round((time.monotonic()-started)*1000,3)}
finally:c.close()
print(json.dumps(out))
'''

if __name__ == '__main__':
    result = context.run(CODE, 75)
    save('metadata-performance.json', result)
    print(json.dumps(result, indent=2))
