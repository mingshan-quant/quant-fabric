"""Bounded live metadata-only query-shape comparison. No economic paths selected."""
import json
from pathlib import Path
import sys

N = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(N))
from context import run

CODE = r'''
from pathlib import Path
import datetime, hashlib, json, resource, sqlite3, time
resource.setrlimit(resource.RLIMIT_CPU, (18, 18))
resource.setrlimit(resource.RLIMIT_AS, (256*1024*1024, 256*1024*1024))
R=Path('/opt/quant-fabric');p=R/'10_scripts/reporting_snapshot.py'
module={'__name__':'report_source_probe','__file__':str(p)}
exec(compile(p.read_bytes(),str(p),'exec'),module)
ids=module['DEVELOPMENT_TASKS'];n=len(module['FIELDS'])
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'host_guard':'PASS',
     'projection_scope':'TASK_ID_METADATA_ONLY_REPEATED_TO_MATCH_ACTUAL_FIELD_COUNT',
     'actual_field_count':n,'outcomes_selected':False,'cpu_limit_seconds':18,'address_space_limit_bytes':256*1024*1024,'cases':[],
     'sqlite_version':sqlite3.sqlite_version}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=1)
c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
out['head']=c.execute('SELECT MAX(commit_seq) FROM commits').fetchone()[0]
tail=" FROM outbox o JOIN commits c USING(commit_seq) WHERE o.ledger_path IN (?,?) AND json_extract(o.payload_json,'$.task_id') IN ("+','.join('?' for _ in ids)+") ORDER BY o.commit_seq DESC,o.ordinal DESC LIMIT ?"
args=(str(R/'14_ledgers/tasks.jsonl'),str(R/'14_ledgers/results.jsonl'),*ids,20001)
for mode in ('repeated_json_extract','single_json_extract'):
    projection=','.join("json_extract(o.payload_json,'$.task_id')" for _ in range(n)) if mode=='repeated_json_extract' else "json_extract(o.payload_json,"+','.join("'$.task_id'" for _ in range(n))+")"
    sql='SELECT '+projection+tail
    case={'mode':mode,'query_sha256':hashlib.sha256(sql.encode()).hexdigest(),'plan':c.execute('EXPLAIN QUERY PLAN '+sql,args).fetchall()}
    start=time.monotonic();deadline=start+7
    c.set_progress_handler(lambda:int(time.monotonic()>deadline),100)
    try:
        rows=c.execute(sql,args).fetchall()
        values=[list(r) if mode=='repeated_json_extract' else json.loads(r[0]) for r in rows]
        case.update(status='READ',row_count=len(rows),projection_sha256=hashlib.sha256(json.dumps(values,separators=(',',':')).encode()).hexdigest())
    except sqlite3.Error as exc:
        case.update(status='UNKNOWN',error_class=type(exc).__name__,sqlite_errorname=getattr(exc,'sqlite_errorname',None))
    case['elapsed_seconds']=round(time.monotonic()-start,6)
    c.set_progress_handler(None,0);out['cases'].append(case)
c.close();print(json.dumps(out))
'''
producer = '--producer' in sys.argv
result = run(("import subprocess\np=subprocess.run(['/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python','-B','-'],input="
    +repr(CODE)+",capture_output=True,text=True,timeout=25)\nassert p.returncode==0,p.stderr\nprint(p.stdout)\n") if producer else CODE, 35)
with (N/'report'/('fresh-producer-query-cost.json' if producer else 'fresh-query-cost.json')).open('x') as handle:
    json.dump(result, handle, indent=2)
print(json.dumps(result, indent=2))
